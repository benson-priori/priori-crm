"""
Purchase Order business logic — service layer.

A purchase order is a commitment to a vendor, never a payable: it takes no
payments. What it bills becomes an expense, and that is what is owed.

    draft -> pending -> approved -> sent, or canceled
    partial and received are derived from the quantities received

Every change of state re-reads the order and its lines under a row lock
(``_locked``), so two people acting at once are handled one after the other.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload, selectinload

from app.common.analytics import (
    PurchaseOrderEvent,
    emit_event,
    sanitize_error_reason,
)
from app.common.audit import record_audit_event, status_value
from app.common.currencies import require_enabled
from app.common.database import assert_version
from app.common.exceptions import (
    AppException,
    BadRequestException,
    DatabaseException,
    NotFoundException,
)
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.purchase_document import (
    PurchaseDocumentService,
    require_day_between,
    require_not_future,
)
from app.common.reporting_time import reporting_date
from app.constants.enums import DocumentSource, PurchaseOrderStatus
from app.modules.expenses.models import Expense
from app.modules.expenses.service import ExpenseService
from app.modules.purchase_orders.billing import lock_order
from app.modules.purchase_orders.models import (
    PurchaseOrder,
    PurchaseOrderDocument,
    PurchaseOrderLineItem,
    PurchaseOrderReceipt,
    PurchaseOrderReceiptLine,
)
from app.modules.purchase_orders.queries import (
    PurchaseOrderExportQuery,
    PurchaseOrderStatisticsRepository,
    apply_purchase_order_filters,
)
from app.modules.purchase_orders.schemas import (
    PurchaseOrderBill,
    PurchaseOrderCalculationResponse,
    PurchaseOrderCreate,
    PurchaseOrderFilterParams,
    PurchaseOrderReceive,
    PurchaseOrderStatusCounts,
    PurchaseOrderSummary,
    PurchaseOrderUpdate,
)
from app.modules.vendors import billing as vendor_billing
from app.modules.vendors.models import Vendor

logger = logging.getLogger(__name__)

# The vendor is many-to-one, so it is joined; collections use selectinload so
# they do not multiply each other's rows.
PO_EAGER_LOAD_OPTIONS = (
    joinedload(PurchaseOrder.vendor),
    selectinload(PurchaseOrder.line_items),
    selectinload(PurchaseOrder.documents),
    selectinload(PurchaseOrder.receipts),
    selectinload(PurchaseOrder.expenses).lazyload("*"),
)

_DRAFT = PurchaseOrderStatus.DRAFT
_PENDING = PurchaseOrderStatus.PENDING
_APPROVED = PurchaseOrderStatus.APPROVED
_SENT = PurchaseOrderStatus.SENT
_CANCELED = PurchaseOrderStatus.CANCELED

#: How long after today a duplicate is expected.
_DUPLICATE_DELIVERY_DAYS = 7


class PurchaseOrderService(PurchaseDocumentService):
    """Service layer for purchase order operations."""

    _document_noun = "purchase_order"
    _reference_collision_markers = ("po_number", "po_reference")

    # The subject and body are built below: the shared template is written for
    # customers.
    _email_terms: ClassVar[dict[str, str]] = {
        "noun": "purchase_order",
        "date_label": "Delivery date",
        "closing": "Thank you.",
    }

    _send_model = PurchaseOrder
    _send_draft_status = _APPROVED
    _send_sent_status = _SENT

    _line_model = PurchaseOrderLineItem
    _line_parent = "po_id"
    _date_field = "order_date"
    _due_field = "delivery_date"
    _total_field = "total"
    _required_fields = ("vendor_id", "order_date", "line_items", "vat_enabled")
    _audited_fields = (
        "vendor_id",
        "order_date",
        "delivery_date",
        "currency",
        "subtotal",
        "tax_total",
        "total",
        "discount_percentage",
        "vat_enabled",
        "vat_rate",
    )
    _calculation_response_cls = PurchaseOrderCalculationResponse

    ALLOWED_TRANSITIONS: ClassVar[
        dict[PurchaseOrderStatus, list[PurchaseOrderStatus]]
    ] = {
        _DRAFT: [_PENDING],
        _PENDING: [_APPROVED, _DRAFT, _CANCELED],
        _APPROVED: [_SENT, _CANCELED],
        # Something received while approved can still be sent; never cancelled.
        PurchaseOrderStatus.PARTIAL: [_SENT],
        _SENT: [_CANCELED],
        PurchaseOrderStatus.RECEIVED: [],
        _CANCELED: [],
    }

    # REFERENCE GENERATION

    def _generate_po_number(self) -> str:
        """Generate a unique, date-scoped PO number (e.g. PO-20260616-001).

        Mirrors ExpenseService._generate_expense_number: advisory-lock +
        high-water-mark via the shared ReferenceGenerator. The number is
        sortable and scoped per day.
        """
        return self._ref_gen().generate(
            model=PurchaseOrder,
            column=PurchaseOrder.po_number,
            prefix=self._prefix(),
            lock_key="po_number",
            width=3,
            use_date_scope=True,
        )

    def _generate_po_reference(self) -> str:
        """Generate a unique, monotonic PO reference (e.g. PO-000042).

        Uses the MAX strategy so the numeric suffix is NEVER reused even
        after the most recent PO is hard-deleted. Mirrors
        ExpenseService._generate_expense_reference.
        """
        return self._ref_gen().generate(
            model=PurchaseOrder,
            column=PurchaseOrder.po_reference,
            prefix=self._prefix(),
            lock_key="po_reference_gen",
            width=6,
            use_date_scope=False,
            use_max_strategy=True,
        )

    def _prefix(self) -> str:
        """The organisation's purchase order prefix (Settings > Documents)."""
        from app.common.document_service import document_settings

        return document_settings(self._db).reference_prefix("purchase_order")

    def _owner_defaults(self):
        """Resolve the org-scoped PO Settings defaults.

        Thin wrapper over OwnerService so create() reads the org default T&C /
        send message / jurisdiction from the single authoritative source.
        Imported lazily to avoid a module-level import cycle
        (owner.service already imports purchase_orders indirectly via the PDF
        renderer path).
        """
        from app.modules.owner.service import OwnerService

        return OwnerService(self._db).purchase_order_defaults()

    def _owner_vat_compliance_ref(self) -> str | None:
        """Default VAT compliance reference from the owner profile's tax_pin.

        Option A: the PO's ``vat_compliance_ref`` defaults from the
        organisation's own tax PIN, editable per PO. Resolved via OwnerService
        (lazy import to avoid the module-level cycle) and tolerant of a
        missing profile / tax_pin (returns None).
        """
        from app.modules.owner.service import OwnerService

        owner = OwnerService(self._db).current_profile()
        return getattr(owner, "tax_pin", None)

    # RULES

    def _is_issued(self, order: PurchaseOrder) -> bool:
        """Edits are audited from the moment it is up for approval."""
        return bool(order.stored_status != _DRAFT)

    def _prepare_edit(self, order: PurchaseOrder, changes: dict[str, Any]) -> None:
        super()._prepare_edit(order, changes)
        if "vendor_id" in changes:
            # The vendor was locked and checked above.
            vendor = self._db.get_one(Vendor, changes["vendor_id"])
            changes["compliance_ref"] = vendor.tax_id_pin

    def _locked(
        self, po_id: uuid.UUID, expected_version: int | None = None
    ) -> PurchaseOrder:
        """The order and its lines, read afresh under a row lock, or 404."""
        order = lock_order(self._db, po_id)
        if order is None:
            raise NotFoundException(
                detail=f"Purchase order with ID '{po_id}' not found",
                resource="purchase_order",
            )
        assert_version(self._db, PurchaseOrder, po_id, expected_version)
        return order

    def _require_status(
        self, order: PurchaseOrder, *allowed: PurchaseOrderStatus, action: str
    ) -> None:
        if order.status not in allowed:
            raise BadRequestException(
                detail=(
                    f"This purchase order is {order.status.label.lower()}, so it "
                    f"cannot be {action}."
                ),
                field="status",
            )

    def _audit(
        self,
        order: PurchaseOrder,
        action: str,
        *,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
    ) -> None:
        record_audit_event(
            self._db,
            actor_id=self._actor_id,
            entity_type="purchase_order",
            entity_id=order.id,
            action=action,
            before=before,
            after=after,
        )
        logger.info(
            "Purchase order %s: %s",
            order.po_reference,
            action,
            extra={"po_id": str(order.id), "action": action},
        )

    def _move(
        self, order: PurchaseOrder, status: PurchaseOrderStatus, action: str
    ) -> None:
        """Change the stored status and record who did it."""
        previous = order.status
        self._transition(order, status)
        self._db.flush()
        self._audit(
            order,
            action,
            before={"status": status_value(previous)},
            after={"status": status_value(status)},
        )

    # CREATE

    def create(
        self,
        data: PurchaseOrderCreate,
        user_id: uuid.UUID | None = None,
    ) -> PurchaseOrder:
        """Create a draft.

        Currency and compliance reference come from the vendor, who is locked
        so neither can change before the order is saved.
        """
        vendor = vendor_billing.lock_billable_vendor(
            self._db, data.vendor_id, "purchase order"
        )
        require_enabled(self._db, vendor.currency)
        sent = data.model_fields_set
        # Sent neither VAT field, an order follows the organisation's VAT.
        vat_enabled, vat_rate = self._resolve_vat(
            data.vat_enabled,
            data.vat_rate,
            fields_sent={"vat_enabled", "vat_rate"} & sent,
        )
        pricing = {
            "discount_percentage": data.discount_percentage,
            "vat_enabled": vat_enabled,
            "vat_rate": vat_rate,
        }
        lines, totals = self._price_lines(data.line_items, data.order_date, pricing)
        self._require_positive_total(totals.total_due)

        terms = data.terms_and_conditions
        if "terms_and_conditions" not in sent:
            terms = self._owner_defaults().terms_and_conditions

        def _build() -> PurchaseOrder:
            order = PurchaseOrder(
                po_number=self._generate_po_number(),
                po_reference=self._generate_po_reference(),
                vendor_id=vendor.id,
                order_date=data.order_date,
                delivery_date=data.delivery_date,
                vendor_reference=data.vendor_reference,
                currency=vendor.currency,
                status=_DRAFT,
                is_recurring=False,
                subtotal=totals.subtotal,
                tax_total=totals.tax_total,
                total=totals.total_due,
                vat_compliance_ref=data.vat_compliance_ref
                or self._owner_vat_compliance_ref(),
                compliance_ref=vendor.tax_id_pin,
                notes=data.notes,
                terms_and_conditions=terms,
                created_by=user_id,
                **pricing,
            )
            self._db.add(order)
            self._db.flush()
            self._add_lines(order, lines)
            return order

        order = self._with_reference_retry(_build, "purchase order")
        logger.info(
            "Created purchase order: %s",
            order.po_number,
            extra={"po_id": str(order.id), "vendor_id": str(vendor.id)},
        )
        # Last, so a failing emitter cannot affect the new order.
        emit_event(
            PurchaseOrderEvent.PO_CREATED,
            {
                "po_id": str(order.id),
                "vendor_id": str(vendor.id),
                "currency": str(order.currency),
                "item_count": len(lines),
                "recurring": False,
            },
        )
        return order

    # READ

    def get_by_id(self, po_id: uuid.UUID) -> PurchaseOrder:
        """Retrieve a purchase order by UUID with vendor + line items eager."""
        try:
            purchase_order = (
                self._db.query(PurchaseOrder)
                .options(*PO_EAGER_LOAD_OPTIONS)
                .filter(PurchaseOrder.id == po_id)
                .first()
            )
            if not purchase_order:
                raise NotFoundException(
                    detail=f"Purchase order with ID '{po_id}' not found",
                    resource="purchase_order",
                )
            return purchase_order

        except NotFoundException:
            raise
        except SQLAlchemyError as exc:
            logger.exception("Database error retrieving purchase order %s", po_id)
            raise DatabaseException("Failed to retrieve purchase order") from exc

    def get_by_number(self, po_number: str) -> PurchaseOrder:
        """Retrieve a purchase order by system-generated number."""
        try:
            purchase_order = (
                self._db.query(PurchaseOrder)
                .options(*PO_EAGER_LOAD_OPTIONS)
                .filter(PurchaseOrder.po_number == po_number)
                .first()
            )
            if not purchase_order:
                raise NotFoundException(
                    detail=f"Purchase order '{po_number}' not found",
                    resource="purchase_order",
                )
            return purchase_order

        except NotFoundException:
            raise
        except SQLAlchemyError as exc:
            logger.exception("Database error retrieving purchase order %s", po_number)
            raise DatabaseException("Failed to retrieve purchase order") from exc

    # LIST / AGGREGATES

    # Single source of truth for purchase-order filtering — module-level in
    # queries.py so the export query shares the identical function.
    _apply_filters = staticmethod(apply_purchase_order_filters)

    def list_purchase_orders(
        self,
        params: PaginationParams,
        filters: PurchaseOrderFilterParams | None = None,
    ) -> PaginatedResponse[PurchaseOrderSummary]:
        """Paginated purchase-order list with filtering and full-text search.

        Selects only the summary columns plus a single vendor join — line
        items are never loaded here, so the list cost is constant in the
        number of line items (no N+1). Ordered by created_at DESC (index
        backed). COUNT(*) runs only when ``with_total`` is requested;
        otherwise an over-fetched window of ``per_page + 1`` rows yields an
        exact has_next without a count.
        """
        try:
            query = self._db.query(
                PurchaseOrder.id,
                PurchaseOrder.po_number,
                PurchaseOrder.po_reference,
                PurchaseOrder.vendor_id,
                PurchaseOrder.order_date,
                PurchaseOrder.delivery_date,
                PurchaseOrder.vendor_reference,
                PurchaseOrder.status.label("status"),
                PurchaseOrder.currency,
                PurchaseOrder.total,
                PurchaseOrder.billed_total.label("billed_total"),
                PurchaseOrder.line_sum(PurchaseOrderLineItem.quantity).label(
                    "quantity_ordered"
                ),
                PurchaseOrder.line_sum(PurchaseOrderLineItem.quantity_received).label(
                    "quantity_received"
                ),
                PurchaseOrder.is_recurring,
                PurchaseOrder.created_at,
                Vendor.vendor_name.label("vendor_name"),
            ).join(Vendor, PurchaseOrder.vendor_id == Vendor.id)

            query = self._apply_filters(query, filters)

            total = query.count() if params.with_total else None

            rows = (
                query.order_by(PurchaseOrder.created_at.desc())
                .offset(params.offset)
                .limit(params.fetch_limit)
                .all()
            )
            return PaginatedResponse.create_from_window(
                rows=[PurchaseOrderSummary.model_validate(row) for row in rows],
                params=params,
                total=total,
            )

        except SQLAlchemyError as exc:
            logger.exception("Database error listing purchase orders")
            raise DatabaseException("Failed to list purchase orders") from exc

    def list_for_export(
        self,
        filters: PurchaseOrderFilterParams | None = None,
        limit: int | None = None,
    ) -> list[PurchaseOrder]:
        """Return full PurchaseOrder ORM rows for Excel export, batch-loaded.

        Delegates to PurchaseOrderExportQuery so the export shares the
        identical filter function as the list view.
        """
        return PurchaseOrderExportQuery(self._db).list(filters, limit=limit)

    def get_status_counts(
        self, currency: str | None = None
    ) -> PurchaseOrderStatusCounts:
        """Per-status counts for the filter-tab badges.

        Delegates to PurchaseOrderStatisticsRepository (single grouped query).
        """
        return PurchaseOrderStatisticsRepository(self._db).status_counts(currency)

    # APPROVAL

    def submit(
        self, po_id: uuid.UUID, expected_version: int | None = None
    ) -> PurchaseOrder:
        """Draft to pending: ask for approval."""
        order = self._locked(po_id, expected_version)
        self._require_status(order, _DRAFT, action="submitted for approval")
        # A draft from before totals had to be positive is caught here.
        self._require_positive_total(order.total)
        order.submitted_at = datetime.now(UTC)
        order.submitted_by = self._actor_id
        self._move(order, _PENDING, "submitted")
        return order

    def approve(self, po_id: uuid.UUID, expected_version: int) -> PurchaseOrder:
        """Pending to approved. Approving one's own is allowed, and recorded.

        ``expected_version`` is what the approver saw: an order edited since
        is refused rather than approved unseen.
        """
        self.require_privileged_actor("approve purchase orders")
        order = self._locked(po_id, expected_version)
        self._require_status(order, _PENDING, action="approved")
        order.approved_at = datetime.now(UTC)
        order.approved_by = self._actor_id
        self._move(order, _APPROVED, "approved")
        return order

    def reject(
        self, po_id: uuid.UUID, expected_version: int | None = None
    ) -> PurchaseOrder:
        """Pending back to draft, to be changed and submitted again."""
        self.require_privileged_actor("reject purchase orders")
        order = self._locked(po_id, expected_version)
        self._require_status(order, _PENDING, action="rejected")
        order.submitted_at = None
        order.submitted_by = None
        self._move(order, _DRAFT, "rejected")
        return order

    # RECEIVE AND BILL

    def receive(
        self, po_id: uuid.UUID, data: PurchaseOrderReceive, expected_version: int
    ) -> PurchaseOrder:
        """Record a delivery: how much of each line arrived, and when.

        ``expected_version`` makes one form sent twice count once.
        """
        order = self._locked(po_id, expected_version)
        self._require_status(
            order, _APPROVED, _SENT, PurchaseOrderStatus.PARTIAL, action="received"
        )
        require_day_between(
            data.received_on,
            order.order_date,
            what="receipt",
            start="purchase order",
            field="received_on",
        )
        lines = {line.id: line for line in order.line_items}
        receipt = PurchaseOrderReceipt(
            po_id=order.id, received_on=data.received_on, recorded_by=self._actor_id
        )
        for arrived in data.lines:
            line = lines.get(arrived.line_id)
            if line is None:
                raise NotFoundException(
                    detail=f"Item '{arrived.line_id}' is not on this purchase order",
                    resource="purchase_order_line_item",
                )
            due = line.quantity - line.quantity_received
            if arrived.quantity > due:
                raise BadRequestException(
                    detail=f"Only {due} of {line.item_name} is still to be received.",
                    field="lines",
                )
            if arrived.quantity > 0:
                line.quantity_received += arrived.quantity
                receipt.lines.append(
                    PurchaseOrderReceiptLine(
                        po_line_id=line.id, quantity=arrived.quantity
                    )
                )
        if not receipt.lines:
            raise BadRequestException(
                detail="Enter a quantity received for at least one item.",
                field="lines",
            )
        self._db.add(receipt)
        order.version += 1
        self._db.flush()
        self._db.expire(order, ["receipts"])
        self._audit(
            order,
            "received",
            after={
                "receipt_id": str(receipt.id),
                "received_on": data.received_on.isoformat(),
                "status": status_value(order.status),
                "lines": {
                    str(line.po_line_id): str(line.quantity) for line in receipt.lines
                },
            },
        )
        return order

    def bill(
        self, po_id: uuid.UUID, data: PurchaseOrderBill, expected_version: int
    ) -> Expense:
        """Turn everything that can be billed now into an expense.

        The row lock and ``expected_version`` keep a quantity from being
        billed twice.
        """
        self.require_privileged_actor("bill purchase orders")
        order = self._locked(po_id, expected_version)
        self._require_status(
            order,
            _APPROVED,
            _SENT,
            PurchaseOrderStatus.PARTIAL,
            PurchaseOrderStatus.RECEIVED,
            action="billed",
        )
        if not order.can_bill:
            raise BadRequestException(
                detail="There is nothing left to bill on this purchase order.",
                field="status",
            )
        require_not_future(data.bill_date, what="bill", field="bill_date")
        expense = ExpenseService(self._db, self._current_user).create_from_order(
            order, data, user_id=self._actor_id
        )
        order.version += 1
        self._db.flush()
        self._db.expire(order, ["expenses"])
        self._audit(
            order,
            "billed",
            after={
                "expense_id": str(expense.id),
                "expense_reference": expense.expense_reference,
                "total": str(expense.total_due),
            },
        )
        emit_event(
            PurchaseOrderEvent.PO_CONVERTED_TO_BILL,
            {"po_id": str(order.id), "bill_id": str(expense.id)},
        )
        return expense

    def cancel(
        self, po_id: uuid.UUID, expected_version: int | None = None
    ) -> PurchaseOrder:
        """Cancel an order nothing has been received or billed on."""
        self.require_privileged_actor("cancel purchase orders")
        order = self._locked(po_id, expected_version)
        if not order.is_untouched:
            raise BadRequestException(
                detail=(
                    "A purchase order with items received or billed cannot be "
                    "cancelled."
                ),
                field="status",
            )
        if order.status == _DRAFT:
            raise BadRequestException(
                detail="A draft is deleted rather than cancelled.", field="status"
            )
        self._require_status(order, _PENDING, _APPROVED, _SENT, action="cancelled")
        order.canceled_at = datetime.now(UTC)
        self._move(order, _CANCELED, "canceled")
        emit_event(PurchaseOrderEvent.PO_CANCELLED, {"po_id": str(order.id)})
        return order

    # SEND, by email or by hand

    def _capture_owner_snapshot(self, purchase_order: PurchaseOrder) -> None:
        """Stamp an immutable owner-header snapshot the first time the PO is
        sent, so editing the live owner profile cannot re-brand a sent PO.

        Mirrors QuoteService._capture_owner_snapshot.
        """
        if purchase_order.owner_snapshot_id is not None:
            return
        from app.modules.owner.service import OwnerService

        snapshot = OwnerService(self._db).snapshot_current()
        purchase_order.owner_snapshot_id = snapshot.id

    def _validate_sendable(self, order: PurchaseOrder) -> None:
        """Approved orders are sent; sent ones can be sent again."""
        self._require_status(
            order, _APPROVED, _SENT, PurchaseOrderStatus.PARTIAL, action="sent"
        )

    def _resolve_recipient(
        self, purchase_order: PurchaseOrder, to_email: str | None
    ) -> str:
        """Resolve the send recipient from the VENDOR (POs are vendor-facing).

        Overrides the customer-based default in DocumentSendMixin. An
        explicit ``to_email`` (the editable modal field) wins; otherwise the
        vendor's email is used. A vendor with no email on record blocks Send
        with a typed 400 (defence in depth behind the disabled UI button).
        """
        recipient = to_email or getattr(purchase_order.vendor, "email", None)
        if not recipient:
            raise BadRequestException(
                detail=(
                    "This vendor has no email address on record, so this "
                    "purchase order cannot be sent."
                ),
                field="to_email",
            )
        return recipient

    def _generate_email_subject(self, purchase_order: PurchaseOrder) -> str:
        """Subject: 'Purchase Order {ref} from {Business Name}'."""
        from app.common.document_service import sender_name

        return (
            f"Purchase Order {purchase_order.po_reference} from {sender_name(self._db)}"
        )

    def _generate_email_body(
        self, purchase_order: PurchaseOrder, attached: bool = False
    ) -> str:
        """Vendor-facing plain-text body.

        Overrides the customer-facing DocumentEmailMixin template, which
        references customer.display_name / due_date / total_due — none of
        which apply to a vendor-facing PO. The organisation's purchase order
        email text replaces the closing line.
        """
        from app.common.document_service import sender_name

        vendor_name = getattr(purchase_order.vendor, "vendor_name", "")
        if attached:
            intro = (
                f"Please find attached purchase order "
                f"{purchase_order.po_reference} for "
                f"{purchase_order.currency} {purchase_order.total}."
            )
        else:
            intro = (
                f"Please find the details of purchase order "
                f"{purchase_order.po_reference} for "
                f"{purchase_order.currency} {purchase_order.total} below."
            )
        delivery_line = ""
        if purchase_order.delivery_date is not None:
            delivery_line = (
                f"Delivery date: {purchase_order.delivery_date.strftime('%d %B %Y')}\n"
            )
        return f"""\
Dear {vendor_name},

{intro}
{delivery_line}
{self._organisation_message() or "Thank you."}

Best regards,
{sender_name(self._db)}
"""

    def mark_as_sent(self, po_id: uuid.UUID) -> PurchaseOrder:
        """Approved to sent without an email, for an order handed over directly.

        Already sent, it does nothing, so a repeated click is harmless.
        """
        order = self._locked(po_id)
        if order.stored_status == _SENT:
            return order
        self._validate_sendable(order)
        previous = order.status
        self._issue(order, datetime.now(UTC))
        self._audit(
            order,
            "marked_sent",
            before={"status": status_value(previous)},
            after={"status": status_value(order.status)},
        )
        emit_event(PurchaseOrderEvent.PO_MARKED_SENT, {"po_id": str(order.id)})
        return order

    def send_purchase_order(
        self,
        po_id: uuid.UUID,
        to_email: str | None = None,
        subject: str | None = None,
        body: str | None = None,
        attach_pdf: bool = True,
    ) -> dict[str, Any]:
        """Email an order to its vendor, marking an approved one as sent.

        The status and the queued email are committed together; delivery is
        tried once here, and the outbox retries it if that fails.
        """
        recipient, _subject, _body, sent_at, outbox_id = self._prepare_and_mark_sent(
            po_id, to_email, subject, body, attach_pdf=attach_pdf
        )

        from app.common.email_outbox import EmailOutbox, EmailOutboxService

        delivered = EmailOutboxService(self._db).deliver_now(outbox_id)

        logger.info(
            "Sent purchase order: %s",
            po_id,
            extra={
                "po_id": str(po_id),
                "recipient_email_present": bool(recipient),
                "attached_pdf": attach_pdf,
                "delivered": delivered,
            },
        )

        # Fire-and-forget analytics. The PO is already SENT and the
        # email durably queued regardless of the first-attempt outcome, so
        # these emits never affect delivery. recipient_email_present is a
        # boolean — the raw address is never sent.
        if delivered:
            # Single scalar read for the vendor id (no joins / full load).
            vendor_id = (
                self._db.query(PurchaseOrder.vendor_id)
                .filter(PurchaseOrder.id == po_id)
                .scalar()
            )
            emit_event(
                PurchaseOrderEvent.PO_SENT,
                {
                    "po_id": str(po_id),
                    "vendor_id": str(vendor_id) if vendor_id else None,
                    "recipient_email_present": bool(recipient),
                },
            )
        else:
            # First attempt failed (row stays queued for retry). Classify the
            # durable last_error into a stable, PII-free category.
            failed_row = (
                self._db.query(EmailOutbox).filter(EmailOutbox.id == outbox_id).first()
            )
            last_error = getattr(failed_row, "last_error", None)
            emit_event(
                PurchaseOrderEvent.PO_SEND_FAILED,
                {
                    "po_id": str(po_id),
                    "error_reason": sanitize_error_reason(last_error),
                },
            )

        return {
            "purchase_order_id": po_id,
            "sent_to": recipient,
            "sent_at": sent_at,
            "message": (
                "Purchase order sent successfully"
                if delivered
                else "Purchase order queued for delivery; the first attempt "
                "failed and will be retried automatically"
            ),
        }

    # UPDATE

    def update(
        self,
        po_id: uuid.UUID,
        data: PurchaseOrderUpdate,
        expected_version: int,
    ) -> PurchaseOrder:
        """Edit a draft or pending order, with optimistic locking."""
        order = self._locked(po_id, expected_version)
        self._require_status(order, _DRAFT, _PENDING, action="edited")
        changes = data.model_dump(exclude_unset=True)
        if changes:
            self._apply_edit(order, changes)
            logger.info(
                "Updated purchase order: %s",
                order.po_number,
                extra={"po_id": str(order.id), "updated_fields": list(changes)},
            )
        return order

    # DOCUMENT MANAGEMENT

    def attach_document(
        self,
        po_id: uuid.UUID,
        filename: str,
        file_size_bytes: int,
        mime_type: str,
        storage_key: str,
        source: DocumentSource = DocumentSource.FORM,
        user_id: uuid.UUID | None = None,
        document_type: str = "other",
        storage: Any | None = None,
    ) -> PurchaseOrderDocument:
        """Persist document metadata after the file has been written to storage.

        Mirrors ExpenseService.attach_document. The router is responsible for
        the storage write and must call this only after it succeeds, so a DB
        row never references an object that never landed.

        Attachments are addable at any status: an attachment is evidence, not
        an edit, so there is no editable-status gate here — the PO existing is
        the only precondition (the router confirms it before the storage
        write). Persisting metadata does not touch the PO row or its version,
        so it never re-opens edit mode.

        The freshly written object is registered for delete-on-rollback (shared
        ``storage_tx`` helper): if this insert — or the outer request commit —
        fails, the object is removed from storage instead of being orphaned.
        ``storage`` is injectable for tests and defaults to the process
        storage facade.
        """
        from app.common.storage_tx import schedule_delete_on_rollback
        from app.lib.storage import storage_service

        schedule_delete_on_rollback(self._db, storage or storage_service, storage_key)

        # Confirm the PO exists — raises NotFoundException if not.
        self.get_by_id(po_id)

        document = PurchaseOrderDocument(
            po_id=po_id,
            filename=filename,
            file_size_bytes=file_size_bytes,
            mime_type=mime_type,
            storage_key=storage_key,
            source=source.value,
            document_type=document_type,
            uploaded_by=user_id,
        )
        self._db.add(document)
        self._db.flush()

        logger.info(
            "Attached document to purchase order %s: %s",
            po_id,
            filename,
            extra={
                "po_id": str(po_id),
                "document_id": str(document.id),
                "source": source.value,
                "size_bytes": file_size_bytes,
            },
        )

        # file_size_kb (rounded) only — no filename / storage_key in analytics.
        emit_event(
            PurchaseOrderEvent.PO_DOCUMENT_ATTACHED,
            {
                "po_id": str(po_id),
                "file_size_kb": round(file_size_bytes / 1024),
            },
        )
        return document

    def get_document(
        self,
        po_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> PurchaseOrderDocument:
        """Fetch a single document record, scoped to its owning PO.

        Scoping the lookup to ``(po_id, document_id)`` means a download/delete
        authorised for one PO can never reach another PO's attachment by
        UUID guessing (security gate F).
        """
        document = (
            self._db.query(PurchaseOrderDocument)
            .filter(
                PurchaseOrderDocument.id == document_id,
                PurchaseOrderDocument.po_id == po_id,
            )
            .first()
        )
        if not document:
            raise NotFoundException(
                detail=(
                    f"Document '{document_id}' not found on purchase order '{po_id}'"
                ),
                resource="purchase_order_document",
            )
        return document

    def delete_document(
        self,
        po_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> str:
        """Remove document metadata and return its storage_key.

        Two-step by design (mirrors ExpenseService.delete_document): the
        router deletes the object from storage using the returned key only
        after the DB row is gone, so the key is never lost before deletion.
        """
        document = self.get_document(po_id, document_id)

        storage_key = document.storage_key

        self._db.delete(document)
        self._db.flush()

        logger.info(
            "Deleted document %s from purchase order %s",
            document_id,
            po_id,
            extra={
                "po_id": str(po_id),
                "document_id": str(document_id),
            },
        )

        emit_event(
            PurchaseOrderEvent.PO_DOCUMENT_DELETED,
            {
                "po_id": str(po_id),
                "document_id": str(document_id),
            },
        )
        return storage_key  # caller deletes from object storage

    @staticmethod
    def _purge_storage_objects(storage_keys: list[str]) -> None:
        """Best-effort delete of stored objects after a hard delete.

        Mirrors ExpenseService._purge_storage_objects. Storage failures are
        logged, not raised: the DB record is already gone, so a missed file is
        a reconciliation concern, not a request failure.
        """
        from app.lib.storage import storage_service

        for key in storage_keys:
            if storage_service.delete_file(key):
                logger.info(
                    "Purged orphaned storage object",
                    extra={"storage_key": key},
                )
            else:
                logger.warning(
                    "Failed to purge storage object — orphan may remain",
                    extra={"storage_key": key},
                )

    # DELETE

    def delete(self, po_id: uuid.UUID) -> None:
        """Delete a draft for good. Anything later is cancelled instead."""
        order = self._locked(po_id)
        self._require_status(order, _DRAFT, action="deleted")
        # Read before the cascade, to clear the files afterwards.
        storage_keys = [document.storage_key for document in order.documents]
        self._audit(
            order,
            "hard_deleted",
            before={
                "status": status_value(order.status),
                "po_number": order.po_number,
                "po_reference": order.po_reference,
                "total": str(order.total),
            },
        )
        self._db.delete(order)
        self._db.flush()
        self._purge_storage_objects(storage_keys)
        emit_event(PurchaseOrderEvent.PO_DELETED, {"po_id": str(po_id)})

    # DUPLICATE

    def duplicate(
        self,
        po_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
    ) -> PurchaseOrder:
        """Copy an order into a new draft dated today, expected in a week.

        Goes through create(), so the vendor must be active and the totals are
        worked out anew. The vendor's quote number and the documents belong to
        the original and are left off.
        """
        original = self.get_by_id(po_id)
        today = reporting_date()
        duplicate = self.create(
            PurchaseOrderCreate(
                vendor_id=original.vendor_id,
                order_date=today,
                delivery_date=today + timedelta(days=_DUPLICATE_DELIVERY_DAYS),
                notes=original.notes,
                terms_and_conditions=original.terms_and_conditions,
                line_items=self._copied_lines(original),
                **{name: getattr(original, name) for name in self._pricing_fields},
            ),
            user_id=user_id,
        )
        emit_event(
            PurchaseOrderEvent.PO_DUPLICATED,
            {"source_po_id": str(original.id), "new_po_id": str(duplicate.id)},
        )
        return duplicate

    # PDF GENERATION

    def _render_pdf(self, order: PurchaseOrder) -> bytes:
        """The order's PDF; a failure surfaces as a 500 the UI can explain."""
        from app.common.pdf_renderer import DocumentPdfRenderer

        try:
            return DocumentPdfRenderer(self._db).render_purchase_order(order)
        except Exception as exc:
            logger.exception(
                "Failed to render purchase-order PDF %s",
                order.po_reference,
                extra={"po_id": str(order.id)},
            )
            raise AppException(
                status_code=500,
                detail="PDF could not be generated. Please try again.",
                error_code="PDF_GENERATION_FAILED",
            ) from exc

    def generate_pdf(self, po_id: uuid.UUID) -> bytes:
        """The PDF of a purchase order by id."""
        return self._render_pdf(self.get_by_id(po_id))

    def generate_pdf_for_download(
        self, po_id: uuid.UUID
    ) -> tuple[bytes, PurchaseOrder]:
        """The PDF with its order, so the download is not queried twice."""
        order = self.get_by_id(po_id)
        return self._render_pdf(order), order
