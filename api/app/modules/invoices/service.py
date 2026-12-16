"""Invoice business logic with complex financial calculations and state machine."""

import logging
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, ClassVar

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app.common.audit import record_audit_event, status_value
from app.common.database import assert_version
from app.common.document_email import amount
from app.common.document_service import document_settings
from app.common.exceptions import (
    BadRequestException,
    DatabaseException,
    NotFoundException,
)
from app.common.exchange_rate import checked_exchange_rate
from app.common.financial import DocumentTotals
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reporting_time import reporting_date
from app.common.sales_document import AUDITED_FIELDS, SalesDocumentService
from app.constants.enums import InvoiceStatus, PaymentMethod, UserRole
from app.modules.customers import billing
from app.modules.invoices.models import Invoice, InvoiceLineItem, Payment
from app.modules.invoices.queries import (
    InvoiceExportQuery,
    InvoiceStatisticsRepository,
    PaymentQuery,
    apply_invoice_filters,
)
from app.modules.invoices.schemas import (
    CustomerPayment,
    InvoiceCalculationResponse,
    InvoiceCreate,
    InvoiceDuplicateResponse,
    InvoiceFilterParams,
    InvoiceStatusCounts,
    InvoiceSummary,
    InvoiceTotals,
    InvoiceUpdate,
    PaymentCreate,
    PaymentFilterParams,
    PaymentTotal,
)

logger = logging.getLogger(__name__)


class InvoiceService(SalesDocumentService):
    """
    Service layer for invoice operations.

    Follows the same atomicity and race-condition contracts as QuoteService.
    Shared state-machine, reference-retry and email mechanics come from
    BaseDocumentService, and what quotes do the same way (pricing, editing,
    issuing) from SalesDocumentService; the transition table and reference
    formats below stay invoice-specific.
    """

    MAX_INVOICE_NUMBER_RETRIES = 3

    _document_noun = "invoice"
    _audited_fields = (*AUDITED_FIELDS, "exchange_rate")
    _reference_collision_markers = ("invoice_number", "invoice_reference")
    _email_terms: ClassVar[dict[str, str]] = {
        "noun": "invoice",
        "date_label": "Due date",
        "closing": "Thank you for your business.",
    }

    # Two-phase send wiring (DocumentSendMixin)
    _send_model = Invoice
    _send_draft_status = InvoiceStatus.DRAFT
    _send_sent_status = InvoiceStatus.SENT

    # Line items (SalesDocumentService)
    _line_model = InvoiceLineItem
    _line_parent = "invoice_id"

    # Shared preview-totals + reference-retry wiring
    _calculation_response_cls = InvoiceCalculationResponse
    MAX_REFERENCE_RETRIES = MAX_INVOICE_NUMBER_RETRIES

    # Statuses from which an invoice may be deleted. Only DRAFT is deletable:
    # once an invoice is SENT it is a durable financial record and cannot be deleted.
    _DELETABLE_STATUSES = frozenset({InvoiceStatus.DRAFT})

    # Paid, partial and overdue are derived (see Invoice.status), so the only
    # moves are to send a draft and to cancel. Cancelling also requires that
    # no payment is recorded, which is why PARTIAL is not listed; a PAID
    # invoice without payments is one for a zero total.
    ALLOWED_TRANSITIONS: ClassVar[dict[InvoiceStatus, list[InvoiceStatus]]] = {
        InvoiceStatus.DRAFT: [InvoiceStatus.SENT, InvoiceStatus.CANCELED],
        InvoiceStatus.SENT: [InvoiceStatus.CANCELED],
        InvoiceStatus.OVERDUE: [InvoiceStatus.CANCELED],
        InvoiceStatus.PAID: [InvoiceStatus.CANCELED],
        InvoiceStatus.PARTIAL: [],
        InvoiceStatus.CANCELED: [],
    }

    def _set_totals(self, invoice: Invoice, totals: DocumentTotals) -> None:
        super()._set_totals(invoice, totals)
        invoice.balance_due = totals.total_due - (invoice.amount_paid or Decimal("0"))

    # CREATE

    def create(self, data: InvoiceCreate, user_id: uuid.UUID | None = None) -> Invoice:
        """
        Create a new invoice with line items and calculations.
        Uses bounded retry for invoice number collisions.
        """
        values, lines = self._new_document(data, user_id)

        def _build() -> Invoice:
            invoice = Invoice(
                invoice_number=self._generate_invoice_number(),
                invoice_reference=self._generate_invoice_reference(),
                amount_paid=Decimal("0.00"),
                balance_due=values["total_due"],
                rfq_number=data.rfq_number,
                exchange_rate=checked_exchange_rate(
                    values["currency"], data.exchange_rate
                ),
                **values,
            )
            self._db.add(invoice)
            self._db.flush()
            self._add_lines(invoice, lines)
            return invoice

        invoice = self._with_reference_retry(_build, "invoice")

        logger.info(
            "Created invoice: %s",
            invoice.invoice_number,
            extra={
                "invoice_id": str(invoice.id),
                "customer_id": str(data.customer_id),
                "total_due": float(invoice.total_due),
                "created_by": str(user_id) if user_id else None,
            },
        )
        return invoice

    # READ

    # Single source of truth for invoice filtering — module-level
    # in queries.py so InvoiceExportQuery shares the identical function.
    _apply_filters = staticmethod(apply_invoice_filters)

    def get_by_id(self, invoice_id: uuid.UUID) -> Invoice:
        """
        Retrieve invoice by ID with all relationships loaded.
        Returns:
            Invoice: Invoice with line_items, payments, and customer
        """
        try:
            invoice = (
                self._db.query(Invoice)
                .options(
                    joinedload(Invoice.line_items),
                    joinedload(Invoice.payment_records),
                    joinedload(Invoice.customer),
                )
                .filter(Invoice.id == invoice_id)
                .first()
            )

            if not invoice:
                raise NotFoundException(
                    detail=f"Invoice with ID '{invoice_id}' not found",
                    resource="invoice",
                )

            return invoice

        except NotFoundException:
            raise
        except SQLAlchemyError as e:
            logger.exception(f"Database error retrieving invoice {invoice_id}")
            raise DatabaseException("Failed to retrieve invoice") from e

    def get_by_number(self, invoice_number: str) -> Invoice:
        """
        Retrieve invoice by invoice number.
        """
        try:
            invoice = (
                self._db.query(Invoice)
                .options(
                    joinedload(Invoice.line_items),
                    joinedload(Invoice.payment_records),
                    joinedload(Invoice.customer),
                )
                .filter(Invoice.invoice_number == invoice_number)
                .first()
            )

            if not invoice:
                raise NotFoundException(
                    detail=f"Invoice '{invoice_number}' not found", resource="invoice"
                )

            return invoice

        except NotFoundException:
            raise
        except SQLAlchemyError as e:
            logger.exception(f"Database error retrieving invoice {invoice_number}")
            raise DatabaseException("Failed to retrieve invoice") from e

    def list_invoices(
        self,
        params: PaginationParams,
        filters: InvoiceFilterParams | None = None,
    ) -> PaginatedResponse[InvoiceSummary]:
        """
        List invoices with pagination and filtering.
        """
        try:
            from app.modules.customers.models import Customer

            as_of = filters.as_of if filters else None
            status, balance = Invoice.as_of_columns(as_of)

            # Base query with customer join for display name
            query = self._db.query(
                Invoice.id,
                Invoice.invoice_number,
                Invoice.invoice_reference,
                Invoice.customer_id,
                Invoice.transaction_date,
                Invoice.due_date,
                status.label("shown_status"),
                Invoice.email_status,
                Invoice.currency,
                Invoice.total_due,
                balance.label("shown_balance"),
                Invoice.created_at,
                Customer.company_name,
                Customer.first_name,
                Customer.last_name,
            ).join(Customer, Invoice.customer_id == Customer.id)

            query = self._apply_filters(query, filters)

            # Count only when requested; over-fetch otherwise.
            total = query.count() if params.with_total else None

            results = (
                query.order_by(Invoice.created_at.desc())
                .offset(params.offset)
                .limit(params.fetch_limit)
                .all()
            )

            items = []
            for row in results:
                if row.company_name:
                    customer_name = row.company_name
                else:
                    customer_name = (
                        f"{row.first_name or ''} {row.last_name or ''}".strip()
                    )

                summary = InvoiceSummary(
                    id=row.id,
                    invoice_number=row.invoice_number,
                    invoice_reference=row.invoice_reference,
                    customer_id=row.customer_id,
                    customer_name=customer_name,
                    transaction_date=row.transaction_date,
                    due_date=row.due_date,
                    status=row.shown_status,
                    email_status=row.email_status,
                    currency=row.currency,
                    total_due=row.total_due,
                    balance_due=row.shown_balance,
                    created_at=row.created_at,
                )
                if as_of is not None:
                    summary.set_as_of(as_of)
                items.append(summary)

            logger.debug(
                f"Listed invoices (page {params.page}, total {total})",
                extra={
                    "page": params.page,
                    "per_page": params.per_page,
                    "total": total,
                    "filters": filters.model_dump() if filters else None,
                },
            )

            return PaginatedResponse.create_from_window(
                rows=items, params=params, total=total
            )

        except SQLAlchemyError as e:
            logger.exception("Database error listing invoices")
            raise DatabaseException("Failed to list invoices") from e

    def list_for_export(
        self,
        filters: InvoiceFilterParams | None = None,
        include_line_items: bool = False,
        limit: int | None = None,
    ) -> list[Invoice]:
        """Return full Invoice ORM rows for Excel export, batch-loaded.

        Delegates to InvoiceExportQuery.
        """
        return InvoiceExportQuery(self._db).list(
            filters, include_line_items=include_line_items, limit=limit
        )

    def get_status_counts(
        self,
        customer_id: uuid.UUID | None = None,
        as_of: date | None = None,
        currency: str | None = None,
    ) -> InvoiceStatusCounts:
        """Get counts of invoices by status.

        Delegates to InvoiceStatisticsRepository.
        """
        return InvoiceStatisticsRepository(self._db).status_counts(
            customer_id, as_of, currency
        )

    def get_totals(
        self, customer_id: uuid.UUID | None = None, currency: str | None = None
    ) -> list[InvoiceTotals]:
        """What is owed, overdue, in credit and still a draft, per currency."""
        return InvoiceStatisticsRepository(self._db).totals(customer_id, currency)

    def get_invoice_statistics(
        self,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict[str, Any]:
        """Get invoice statistics for dashboard.

        Delegates to InvoiceStatisticsRepository.
        """
        return InvoiceStatisticsRepository(self._db).statistics(date_from, date_to)

    # UPDATE

    def update(
        self,
        invoice_id: uuid.UUID,
        data: InvoiceUpdate,
        expected_version: int,
    ) -> Invoice:
        """
        Update an existing invoice with optimistic locking.

        Everything can be changed, the customer included, until the invoice
        is cancelled or has a payment. Changes to an issued invoice are
        audited; the branding frozen when it was sent stays as it was.

        The version precondition is mandatory: omitting it would allow a
        concurrent status transition (e.g. mark-as-sent) to race past the
        editability check.
        """
        # SELECT ... FOR UPDATE before status check to serialize with
        # concurrent send/payment/cancel transitions.
        assert_version(self._db, Invoice, invoice_id, expected_version)

        invoice = self.get_by_id(invoice_id)

        if not invoice.is_editable:
            reason = (
                "it is cancelled"
                if invoice.status == InvoiceStatus.CANCELED
                else "it has payments"
            )
            raise BadRequestException(
                detail=f"This invoice cannot be edited because {reason}.",
                field="status",
            )

        changes = data.model_dump(exclude_unset=True)
        if not changes:
            return invoice  # No updates

        previous_customer_id = invoice.customer_id
        previous_due_date = invoice.due_date
        self._apply_edit(invoice, changes)

        if invoice.due_date != previous_due_date:
            # A new due date that passes unpaid is news again.
            invoice.overdue_notified_at = None
            self._db.flush()
        if invoice.is_posted:
            billing.sync_balances(self._db, previous_customer_id, invoice.customer_id)

        logger.info(
            f"Updated invoice: {invoice.invoice_number}",
            extra={
                "invoice_id": str(invoice.id),
                "updated_fields": list(changes.keys()),
                "new_version": invoice.version,
            },
        )

        return invoice

    # STATUS TRANSITIONS & ACTIONS

    def _capture_owner_snapshot(self, invoice: Invoice) -> None:
        """Stamp an immutable owner-header snapshot the first time issued.

        Idempotent: once set, the snapshot is never replaced, so editing the
        live owner profile can never re-brand an already-issued invoice
        """
        if invoice.owner_snapshot_id is not None:
            return
        from app.modules.owner.service import OwnerService

        snapshot = OwnerService(self._db).snapshot_current()
        invoice.owner_snapshot_id = snapshot.id

    def _issue(self, invoice: Invoice, sent_at: datetime) -> None:
        """Once sent, the invoice counts in what the customer owes."""
        super()._issue(invoice, sent_at)
        self._update_customer_balance(invoice.customer_id)

    def mark_as_sent(
        self,
        invoice_id: uuid.UUID,
        sent_at: datetime | None = None,
    ) -> Invoice:
        """Mark invoice as sent. Transitions: DRAFT → SENT.

        Locked load: serializes with send_invoice and
        record_payment so a concurrent transition cannot race this one.
        """
        invoice = self._get_locked(invoice_id)
        self._issue(invoice, sent_at or datetime.now(UTC))
        logger.info(
            "Marked invoice as sent: %s",
            invoice.invoice_number,
            extra={"invoice_id": str(invoice.id), "sent_at": invoice.sent_at},
        )
        return invoice

    def send_invoice(
        self,
        invoice_id: uuid.UUID,
        to_email: str | None = None,
        subject: str | None = None,
        body: str | None = None,
        attach_pdf: bool = True,
    ) -> dict[str, Any]:
        """Email an invoice, marking a draft as sent."""
        sent = self._send_by_email(invoice_id, to_email, subject, body, attach_pdf)
        return {"invoice_id": invoice_id, **sent.result("Invoice")}

    def _email_payment_note(self, invoice: Invoice) -> str:
        """What is still owed, when part is paid, and what to quote."""
        if invoice.balance_due <= 0:
            return ""
        lines = [f"Please quote {invoice.invoice_reference} with your payment."]
        if invoice.amount_paid:
            owed = amount(invoice.currency, invoice.balance_due)
            lines.insert(0, f"Still outstanding: {owed}\n")
        return "\n".join(lines) + "\n"

    def _validate_sendable(self, invoice: Invoice) -> None:
        """Reject sends for canceled invoices (DocumentSendMixin hook)."""
        if invoice.status == InvoiceStatus.CANCELED:
            raise BadRequestException(
                detail="Cannot send a canceled invoice",
                field="status",
            )

    @staticmethod
    def _validate_payment(invoice: Invoice, data: PaymentCreate) -> None:
        """Date between the invoice date and today; reference unless cash."""
        if data.payment_date < invoice.transaction_date:
            raise BadRequestException(
                detail=(
                    "The payment date cannot be before the invoice date "
                    f"({invoice.transaction_date.strftime('%d %B %Y')})."
                ),
                field="payment_date",
            )
        if data.payment_date > reporting_date():
            raise BadRequestException(
                detail="The payment date cannot be in the future.",
                field="payment_date",
            )
        if data.payment_method != PaymentMethod.CASH and not data.reference:
            raise BadRequestException(
                detail="A reference is required unless the payment is in cash.",
                field="reference",
            )

    def record_payment(
        self,
        invoice_id: uuid.UUID,
        data: PaymentCreate,
        user_id: uuid.UUID | None = None,
    ) -> Payment:
        """
        Record a payment against an invoice.

        The invoice then shows as partial or paid by itself, because those
        are derived from its balance. An amount above the balance is accepted
        on purpose: the app records money that has already arrived, mistakes
        included, and the balance then shows the credit.

        The row lock makes two payments at once count one after the other.
        """
        invoice = self._get_locked(invoice_id)

        # Validate invoice status
        if invoice.status == InvoiceStatus.DRAFT:
            raise BadRequestException(
                detail="Cannot record payment for draft invoice. Send it first.",
                field="status",
            )

        if invoice.status == InvoiceStatus.CANCELED:
            raise BadRequestException(
                detail="Cannot record payment for canceled invoice", field="status"
            )

        self._validate_payment(invoice, data)

        payment = Payment(
            invoice_id=invoice.id,
            payment_number=self._ref_gen().next_number("PMT", "payment_number"),
            amount=data.amount,
            payment_date=data.payment_date,
            payment_method=data.payment_method,
            reference=data.reference,
            notes=data.notes,
            recorded_by=user_id,
        )

        self._db.add(payment)

        self._add_to_paid(invoice, data.amount)

        # Durable audit trail: commits atomically with the payment.
        record_audit_event(
            self._db,
            actor_id=user_id,
            entity_type="invoice",
            entity_id=invoice.id,
            action="payment_recorded",
            after={
                "payment_id": str(payment.id),
                "payment_number": payment.payment_number,
                "amount": str(data.amount),
                "new_balance": str(invoice.balance_due),
                "new_status": status_value(invoice.status),
            },
        )

        logger.info(
            "Recorded payment for invoice %s",
            invoice.invoice_number,
            extra={
                "invoice_id": str(invoice.id),
                "payment_id": str(payment.id),
                "amount": float(data.amount),
                "new_balance": float(invoice.balance_due),
                "new_status": invoice.status,
            },
        )

        return payment

    def _add_to_paid(self, invoice: Invoice, change: Decimal) -> None:
        """Move what is paid on a locked invoice, and all that follows from it."""
        invoice.amount_paid += change
        invoice.balance_due = invoice.total_due - invoice.amount_paid
        if invoice.balance_due > 0:
            invoice.paid_at = None
        elif invoice.paid_at is None:
            invoice.paid_at = datetime.now(UTC)
        invoice.version += 1
        self._db.flush()
        self._update_customer_balance(invoice.customer_id)

    def void_payment(
        self, invoice_id: uuid.UUID, payment_id: uuid.UUID, reason: str
    ) -> Invoice:
        """Take back a payment that was recorded by mistake.

        It stays in the history with the reason, and the invoice owes the
        amount again. Without other payments it can be edited or cancelled.
        """
        invoice = self._get_locked(invoice_id)
        # Read after the lock, so a payment is never voided twice.
        payment = (
            self._db.query(Payment)
            .filter(Payment.id == payment_id, Payment.invoice_id == invoice.id)
            .populate_existing()
            .first()
        )
        if payment is None:
            raise NotFoundException(
                detail=f"Payment '{payment_id}' not found on this invoice",
                resource="payment",
            )
        if not payment.counts:
            raise BadRequestException(
                detail="This payment is already voided.", field="payment_id"
            )

        payment.voided_at = datetime.now(UTC)
        payment.voided_by = self._actor_id
        payment.void_reason = reason
        if invoice.is_paid:
            # If it is now overdue again, that is news again.
            invoice.overdue_notified_at = None
        self._add_to_paid(invoice, -payment.amount)

        record_audit_event(
            self._db,
            actor_id=self._actor_id,
            entity_type="invoice",
            entity_id=invoice.id,
            action="payment_voided",
            before={
                "payment_id": str(payment.id),
                "payment_number": payment.payment_number,
                "amount": str(payment.amount),
            },
            after={
                "reason": reason,
                "new_balance": str(invoice.balance_due),
                "new_status": status_value(invoice.status),
            },
        )
        logger.warning(
            "Voided a payment on invoice %s",
            invoice.invoice_number,
            extra={"invoice_id": str(invoice.id), "payment_id": str(payment.id)},
        )
        return invoice

    def list_payments(
        self, params: PaginationParams, filters: PaymentFilterParams
    ) -> PaginatedResponse[CustomerPayment]:
        """Payments on every invoice, newest first."""
        return PaymentQuery(self._db).page(params, filters)

    def payment_totals(self, filters: PaymentFilterParams) -> list[PaymentTotal]:
        """What those payments add up to, for each currency on its own."""
        return PaymentQuery(self._db).totals(filters)

    def duplicate_invoice(
        self,
        invoice_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
    ) -> InvoiceDuplicateResponse:
        """Copy an invoice into a new draft dated today.

        Goes through create(), so tax rules and totals are worked out anew.
        The due date follows the customer's terms. The customer's own
        reference belongs to the original order and is left off.
        """
        original = self.get_by_id(invoice_id)
        if not original.line_items:
            raise BadRequestException(
                detail="Cannot duplicate an invoice without line items.",
                field="line_items",
            )

        today = reporting_date()
        duplicate = self.create(
            InvoiceCreate(
                transaction_date=today,
                due_date=self._terms_due_date(
                    original.customer_id, original.currency, today
                ),
                **self._copied_values(original),
            ),
            user_id=user_id,
        )
        logger.info(
            "Duplicated invoice %s -> %s",
            original.invoice_number,
            duplicate.invoice_number,
        )
        return InvoiceDuplicateResponse(
            original_invoice_id=original.id,
            new_invoice_id=duplicate.id,
            new_invoice_number=duplicate.invoice_number,
        )

    def cancel_invoice(self, invoice_id: uuid.UUID) -> Invoice:
        """
        Cancel an invoice (terminal state - irreversible).

        Only while the invoice has no payments.

        Locked load: serializes with record_payment / mark_as_sent /
        send_invoice so the status check and the customer-balance resync
        below cannot interleave with a concurrent payment (race-condition
        contract: all status transitions load FOR UPDATE). The audit event
        and _update_customer_balance stay inside the same locked
        transaction, so the resyncs of two racing operations apply in lock
        order.
        """
        invoice = self._get_locked(invoice_id)

        if invoice.status == InvoiceStatus.CANCELED:
            raise BadRequestException(
                detail="Invoice is already canceled", field="status"
            )

        if invoice.has_payments:
            raise BadRequestException(
                detail="An invoice with payments cannot be cancelled.",
                field="status",
            )

        previous_status = invoice.status
        # Route through the state machine so ALLOWED_TRANSITIONS is enforced
        # and the version bump is owned in one place.
        self._transition(invoice, InvoiceStatus.CANCELED)
        invoice.canceled_at = datetime.now(UTC)

        self._db.flush()

        # Canceling removes this invoice from the customer's outstanding
        # balance; resync in the same unit of work so it cannot drift.
        self._update_customer_balance(invoice.customer_id)

        # Durable audit trail.
        record_audit_event(
            self._db,
            actor_id=self._actor_id,
            entity_type="invoice",
            entity_id=invoice.id,
            action="canceled",
            before={"status": status_value(previous_status)},
            after={"status": status_value(InvoiceStatus.CANCELED)},
        )

        logger.warning(
            f"Canceled invoice: {invoice.invoice_number}",
            extra={"invoice_id": str(invoice.id)},
        )

        return invoice

    def delete_invoice(self, invoice_id: uuid.UUID) -> None:
        """
        Delete an invoice (hard delete - only DRAFT invoices can be deleted).

        A DRAFT invoice can be deleted because it was never finalized or sent.
        Once an invoice is SENT, it becomes a permanent financial record and
        cannot be deleted (only canceled if needed).
        Args:
            invoice_id: UUID of the invoice to delete

        Returns:
            False (always hard delete, no soft-delete support)

        Raises:
            NotFoundException: Invoice not found
            BadRequestException: Invoice is not in DRAFT status
            DatabaseException: Database operation failed
        """
        try:
            # 1. Acquire row lock to prevent race conditions
            invoice = self._get_locked(invoice_id)

            # 2. Validate status
            if invoice.status not in self._DELETABLE_STATUSES:
                raise BadRequestException(
                    f"Cannot delete an invoice in '{status_value(invoice.status)}' status. "
                    f"Only DRAFT invoices can be deleted; a sent invoice is a permanent record."
                )

            # 3. Capture storage keys BEFORE deletion (for document cleanup)
            storage_keys = (
                [doc.storage_key for doc in invoice.documents]
                if hasattr(invoice, "documents")
                else []
            )

            # 4. Write audit trail BEFORE deletion
            before_image = {
                "invoice_number": invoice.invoice_number,
                "invoice_reference": invoice.invoice_reference
                if hasattr(invoice, "invoice_reference")
                else None,
                "status": status_value(invoice.status),
                "customer_id": str(invoice.customer_id),
                "total_due": str(invoice.total_due),
            }
            record_audit_event(
                self._db,
                actor_id=self._actor_id,
                entity_type="invoice",
                entity_id=invoice.id,
                action="hard_deleted",
                before=before_image,
            )

            # 5. A quote this draft was made from is open for conversion again
            from app.modules.quotes.service import QuoteService

            QuoteService(self._db, self._current_user).release_invoice(invoice.id)

            # 6. Hard delete from database (line items cascade via ORM)
            self._db.delete(invoice)
            self._db.commit()

            # 7. Purge document storage (best-effort, after commit)
            if storage_keys:
                try:
                    self._purge_storage_objects(storage_keys)
                    logger.warning(
                        f"Deleted invoice {invoice.invoice_number} (id={invoice_id}), "
                        f"purged {len(storage_keys)} storage object(s)"
                    )
                except Exception as e:
                    # Don't fail the operation if storage cleanup fails
                    logger.error(
                        f"Failed to purge storage for invoice {invoice_id}: {e}"
                    )
            else:
                logger.warning(
                    f"Deleted invoice {invoice.invoice_number} (id={invoice_id})"
                )

            # 8. Emit analytics event
            from app.common.analytics import emit_event

            emit_event("invoice_deleted", {"invoice_id": str(invoice_id)})

            return False  # Hard delete (no soft-delete support)

        except (NotFoundException, BadRequestException):
            raise
        except SQLAlchemyError as err:
            self._db.rollback()
            logger.exception(f"Database error deleting invoice {invoice_id}: {err}")
            raise DatabaseException(f"Failed to delete invoice: {err!s}") from err

    @staticmethod
    def _purge_storage_objects(storage_keys: list[str]) -> None:
        """Best-effort delete of stored objects after a hard delete.

        Mirrors PurchaseOrderService._purge_storage_objects. Storage failures are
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

    # CALCULATIONS & UTILITIES
    # calculate_totals is inherited from BaseDocumentService;
    # only the response class is invoice-specific.

    # Customer balance synchronisation

    def _update_customer_balance(self, customer_id: uuid.UUID) -> None:
        """Bring Customer.balance in line with what their invoices owe."""
        billing.sync_balances(self._db, customer_id)

    # NIGHTLY SCHEDULER

    #: Invoices named in the overdue email; the rest are counted.
    OVERDUE_DIGEST_LIMIT = 20

    def notify_overdue(self) -> int:
        """Nightly: email the invoices that became overdue since the last run.

        Admins and managers who turned on "Invoice overdue" in their
        preferences get one email. Overdue itself is derived; each invoice is
        only stamped so that it is announced once. Returns how many were.
        """
        from app.modules.customers.models import Customer

        newly_overdue = (
            self._db.query(Invoice.id)
            .filter(
                Invoice.status == InvoiceStatus.OVERDUE,
                Invoice.overdue_notified_at.is_(None),
            )
            .with_for_update(skip_locked=True)
            .all()
        )
        ids = [row.id for row in newly_overdue]
        if not ids:
            return 0
        self._db.query(Invoice).filter(Invoice.id.in_(ids)).update(
            {Invoice.overdue_notified_at: datetime.now(UTC)},
            synchronize_session=False,
        )
        rows = (
            self._db.query(
                Invoice.invoice_reference,
                Invoice.currency,
                Invoice.balance_due,
                Invoice.due_date,
                Customer.company_name,
                Customer.first_name,
                Customer.last_name,
            )
            .join(Customer, Customer.id == Invoice.customer_id)
            .filter(Invoice.id.in_(ids))
            .order_by(Invoice.due_date, Invoice.invoice_reference)
            .all()
        )
        self._send_overdue_digest(rows)
        logger.info("Announced %d newly overdue invoices", len(ids))
        return len(ids)

    def _send_overdue_digest(self, rows) -> None:
        from app.common.notifications import notify, recipients

        people = recipients(
            self._db,
            "notify_invoice_overdue",
            (UserRole.ADMIN.value, UserRole.MANAGER.value),
        )
        if not people:
            return
        lines = []
        for row in rows[: self.OVERDUE_DIGEST_LIMIT]:
            customer = (
                row.company_name
                or f"{row.first_name or ''} {row.last_name or ''}".strip()
            )
            lines.append(
                f"{row.invoice_reference} - {customer}: {row.currency} "
                f"{row.balance_due:,.2f} due {row.due_date.strftime('%d %B %Y')}"
            )
        if len(rows) > self.OVERDUE_DIGEST_LIMIT:
            lines.append(f"and {len(rows) - self.OVERDUE_DIGEST_LIMIT} more.")
        count = len(rows)
        subject = f"{count} invoice{'s' if count != 1 else ''} became overdue"
        for person in people:
            notify(
                self._db,
                person,
                subject=subject,
                lines=[f"{subject} today:", "\n".join(lines)],
                path="/invoices",
                link_label="Open invoices",
            )

    def _generate_invoice_number(self) -> str:
        """Generate a unique invoice number via ReferenceGenerator."""
        return self._ref_gen().generate(
            model=Invoice,
            column=Invoice.invoice_number,
            prefix="INV",
            lock_key="invoice_number",
            width=3,
            use_date_scope=True,
        )

    def _generate_invoice_reference(self) -> str:
        """Generate a unique invoice reference via ReferenceGenerator."""
        return self._ref_gen().generate(
            model=Invoice,
            column=Invoice.invoice_reference,
            prefix=document_settings(self._db).reference_prefix("invoice"),
            lock_key="invoice_reference_gen",
            width=4,
            use_date_scope=False,
        )

    # Public aliases for cross-module use (e.g., QuoteService.convert_to_invoice)
    def generate_invoice_number(self) -> str:
        """Public wrapper for invoice number generation."""
        return self._generate_invoice_number()

    def generate_invoice_reference(self) -> str:
        """Public wrapper for invoice reference generation."""
        return self._generate_invoice_reference()

    # PDF GENERATION

    def _render_pdf(self, invoice: Invoice) -> bytes:
        """Render a PDF for an already-loaded invoice.

        Orchestration (owner branding + ReportLab generator) is shared with
        quotes via DocumentPdfRenderer.
        """
        from app.common.pdf_renderer import DocumentPdfRenderer

        return DocumentPdfRenderer(self._db).render_invoice(invoice)

    def generate_pdf(self, invoice_id: uuid.UUID) -> bytes:
        """Generate PDF for an invoice by id."""
        return self._render_pdf(self.get_by_id(invoice_id))

    def generate_pdf_for_download(self, invoice_id: uuid.UUID) -> tuple[bytes, Invoice]:
        """Generate the invoice PDF and return it with the loaded invoice.

        The PDF download endpoint needs both the rendered bytes and the
        invoice (for the attachment filename). Loading the invoice once here
        and rendering from it avoids the second get_by_id the router used to
        do just for the filename.
        """
        invoice = self.get_by_id(invoice_id)
        return self._render_pdf(invoice), invoice
