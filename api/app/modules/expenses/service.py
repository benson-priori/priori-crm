"""
Expense business logic — service layer.
"""

import logging
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, ClassVar

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app.common.audit import record_audit_event, status_value
from app.common.currencies import require_enabled
from app.common.database import assert_version
from app.common.document_service import document_settings
from app.common.exceptions import (
    BadRequestException,
    ConflictException,
    DatabaseException,
    NotFoundException,
)
from app.common.exchange_rate import checked_exchange_rate
from app.common.financial import DocumentTotals
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.priced_document import items_summary
from app.common.purchase_document import (
    PurchaseDocumentService,
    require_day_between,
    require_not_future,
)
from app.common.reporting_time import reporting_date
from app.common.voiding import audit_void, mark_voided
from app.constants.enums import (
    DocumentSource,
    DocumentType,
    ExpenseStatus,
    PaymentMethod,
)
from app.modules.expenses.models import (
    Expense,
    ExpenseDocument,
    ExpenseLineItem,
    ExpensePayment,
)
from app.modules.expenses.queries import (
    ExpenseExportQuery,
    ExpenseStatisticsRepository,
    VendorPaymentQuery,
    apply_expense_filters,
)
from app.modules.expenses.schemas import (
    ExpenseCalculationResponse,
    ExpenseCreate,
    ExpenseFilterParams,
    ExpenseLineItemCreate,
    ExpensePaymentCreate,
    ExpenseSpending,
    ExpenseStatusCounts,
    ExpenseSummary,
    ExpenseTotals,
    ExpenseUpdate,
    VendorPayment,
    VendorPaymentFilterParams,
)
from app.modules.invoices.schemas import PaymentTotal
from app.modules.purchase_orders import billing as order_billing
from app.modules.purchase_orders.models import PurchaseOrder
from app.modules.purchase_orders.schemas import PurchaseOrderBill
from app.modules.vendors import billing as vendor_billing

EXPENSE_EAGER_LOAD_OPTIONS = (
    joinedload(Expense.vendor),
    joinedload(Expense.line_items),
    joinedload(Expense.payment_records),
    joinedload(Expense.documents),
    joinedload(Expense.purchase_order).lazyload("*"),
)

logger = logging.getLogger(__name__)


class ExpenseService(PurchaseDocumentService):
    """Service layer for all expense operations.

    An expense is a vendor's bill: entered by hand or made by billing a
    purchase order. Paid, partial and overdue are derived (``Expense.status``),
    so the only status change is to cancel, and only without payments.
    """

    _document_noun = "expense"
    _reference_collision_markers = (
        "expense_number",
        "expense_reference",
    )

    # Locked-load wiring (DocumentSendMixin._get_locked). Expenses are not sent.
    _send_model = Expense
    _line_model = ExpenseLineItem
    _line_parent = "expense_id"
    _date_field = "expense_date"
    _due_field = "due_date"
    _required_fields = (
        "vendor_id",
        "expense_date",
        "due_date",
        "line_items",
        "vat_enabled",
        "category",
        "description",
        "is_recurring",
    )
    _audited_fields = (
        "vendor_id",
        "expense_date",
        "due_date",
        "category",
        "description",
        "vendor_reference",
        "currency",
        "subtotal",
        "tax_total",
        "total_due",
        "discount_percentage",
        "vat_enabled",
        "vat_rate",
        "exchange_rate",
    )
    _calculation_response_cls = ExpenseCalculationResponse

    ALLOWED_TRANSITIONS: ClassVar[dict[ExpenseStatus, list[ExpenseStatus]]] = {
        ExpenseStatus.PENDING: [ExpenseStatus.CANCELED],
        ExpenseStatus.OVERDUE: [ExpenseStatus.CANCELED],
        ExpenseStatus.PAID: [ExpenseStatus.CANCELED],
        ExpenseStatus.PARTIAL: [],
        ExpenseStatus.CANCELED: [],
    }

    def _generate_expense_number(self) -> str:
        """Generate a unique expense number via ReferenceGenerator."""
        return self._ref_gen().generate(
            model=Expense,
            column=Expense.expense_number,
            prefix="EXP",
            lock_key="expense_number",
            width=3,
            use_date_scope=True,
        )

    def _generate_expense_reference(self) -> str:
        """Generate a unique expense reference via ReferenceGenerator."""
        return self._ref_gen().generate(
            model=Expense,
            column=Expense.expense_reference,
            prefix=document_settings(self._db).reference_prefix("expense"),
            lock_key="expense_reference_gen",
            width=4,
            use_date_scope=False,
            use_max_strategy=True,
        )

    # RULES

    def _is_issued(self, expense: Expense) -> bool:
        """An expense counts from the moment it is entered: audit every edit."""
        return True

    def _set_totals(self, expense: Expense, totals: DocumentTotals) -> None:
        paid = expense.amount_paid or Decimal("0")
        if totals.total_due < paid:
            raise BadRequestException(
                detail=(
                    "Cannot reduce total below the amount already paid "
                    f"({expense.currency} {paid})."
                ),
                field="line_items",
            )
        super()._set_totals(expense, totals)
        self._settle(expense)

    @staticmethod
    def _settle(expense: Expense, paid_at: datetime | None = None) -> None:
        """Work out the balance, and stamp the first time nothing is owed."""
        expense.balance_due = expense.total_due - expense.amount_paid
        if expense.balance_due > 0:
            expense.paid_at = None
        elif expense.paid_at is None:
            expense.paid_at = paid_at or datetime.now(UTC)

    def _prepare_edit(self, expense: Expense, changes: dict[str, Any]) -> None:
        if expense.purchase_order_id is not None:
            self._refuse_order_changes(expense, changes)
        super()._prepare_edit(expense, changes)
        if "currency" in changes and expense.has_payments:
            raise BadRequestException(
                detail=(
                    "This expense has payments, so it can only move to a vendor "
                    f"that is also billed in {expense.currency}."
                ),
                field="vendor_id",
            )
        new_date = changes.get("expense_date", expense.expense_date)
        if new_date != expense.expense_date:
            require_not_future(new_date, what="expense", field="expense_date")
            first_paid = min((p.payment_date for p in expense.payments), default=None)
            if first_paid is not None and new_date > first_paid:
                raise BadRequestException(
                    detail=(
                        "The expense date cannot be after its first payment "
                        f"({first_paid.strftime('%d %B %Y')})."
                    ),
                    field="expense_date",
                )

    @staticmethod
    def _refuse_order_changes(expense: Expense, changes: dict[str, Any]) -> None:
        """What bills a purchase order keeps its vendor and lines.

        The same values sent again are no change: older screens always send
        the whole form.
        """
        fields = ("item_name", "description", "quantity", "unit_price", "tax_type")
        same_lines = [
            tuple(line[name] for name in fields)
            for line in changes.get("line_items") or []
        ] == [
            tuple(getattr(line, name) for name in fields) for line in expense.line_items
        ]
        if same_lines:
            changes.pop("line_items")
        for name in ("vendor_id", "line_items"):
            if name in changes and changes[name] != getattr(expense, name):
                raise BadRequestException(
                    detail=(
                        f"This expense bills purchase order {expense.po_reference}, "
                        "so its vendor and items cannot be changed. Cancel it and "
                        "bill the order again instead."
                    ),
                    field=name,
                )

    # CREATE

    def create(
        self,
        data: ExpenseCreate,
        user_id: uuid.UUID | None = None,
    ) -> Expense:
        """Create an expense, with a payment for all of it if already paid.

        Locks the vendor, so their currency cannot change before the expense,
        which pins it, is saved.
        """
        if data.payment is not None:
            self.require_privileged_actor("record payments")
        require_not_future(data.expense_date, what="expense", field="expense_date")
        vendor = vendor_billing.lock_billable_vendor(
            self._db, data.vendor_id, self._document_noun
        )
        sent = data.model_fields_set
        pricing = self._pricing(data)
        currency = self._document_currency(
            vendor, data.currency if "currency" in sent else None
        )
        require_enabled(self._db, currency)
        lines, totals = self._price_lines(data.line_items, data.expense_date, pricing)
        expense = self._save(
            lines,
            totals,
            vendor_id=vendor.id,
            currency=currency,
            exchange_rate=checked_exchange_rate(currency, data.exchange_rate),
            expense_date=data.expense_date,
            due_date=data.due_date
            or vendor_billing.terms_due_date(self._db, vendor, data.expense_date),
            category=data.category or vendor.category,
            description=data.description,
            vendor_reference=data.vendor_reference,
            is_recurring=data.is_recurring,
            notes=data.notes,
            created_by=user_id,
            **pricing,
        )
        if not expense.description:
            # Older screens have no description field.
            expense.description = items_summary(expense)
            self._db.flush()
        if data.payment is not None:
            self._apply_payment(
                expense,
                ExpensePaymentCreate(
                    amount=expense.total_due,
                    payment_date=expense.expense_date,
                    **data.payment.model_dump(),
                ),
                user_id=user_id,
            )
        return expense

    def create_from_order(
        self,
        order: PurchaseOrder,
        data: PurchaseOrderBill,
        user_id: uuid.UUID | None = None,
    ) -> Expense:
        """Bill everything on a locked order that can be billed now."""
        vendor = vendor_billing.lock_billable_vendor(
            self._db, order.vendor_id, self._document_noun
        )
        require_enabled(self._db, order.currency)
        billable = order.billable_lines
        pricing = {name: getattr(order, name) for name in self._pricing_fields}
        lines, totals = self._price_lines(
            [
                ExpenseLineItemCreate(
                    item_name=line.item_name,
                    description=line.description,
                    quantity=quantity,
                    unit_price=line.unit_price,
                    tax_type=line.tax_type,
                )
                for line, quantity in billable
            ],
            data.bill_date,
            pricing,
        )
        for priced, (line, quantity) in zip(lines, billable, strict=True):
            priced["po_line_id"] = line.id
            line.quantity_billed += quantity
        expense = self._save(
            lines,
            totals,
            vendor_id=order.vendor_id,
            purchase_order_id=order.id,
            currency=order.currency,
            expense_date=data.bill_date,
            due_date=data.due_date
            or vendor_billing.terms_due_date(self._db, vendor, data.bill_date),
            category=data.category or vendor.category,
            vendor_reference=data.vendor_reference,
            is_recurring=False,
            created_by=user_id,
            **pricing,
        )
        expense.description = f"{order.po_reference} · {items_summary(expense)}"
        self._db.flush()
        return expense

    def _pricing(self, data: Any) -> dict[str, Any]:
        """The pricing fields of a request, with the VAT pair checked."""
        vat_enabled, vat_rate = self._resolve_vat(
            data.vat_enabled, data.vat_rate, fields_sent={"vat_enabled"}
        )
        return {
            "discount_percentage": data.discount_percentage,
            "vat_enabled": vat_enabled,
            "vat_rate": vat_rate,
        }

    def _save(
        self, lines: list[dict], totals: DocumentTotals, **values: Any
    ) -> Expense:
        """Store a priced expense under a fresh number."""
        self._require_positive_total(totals.total_due)

        def _build() -> Expense:
            expense = Expense(
                expense_number=self._generate_expense_number(),
                expense_reference=self._generate_expense_reference(),
                status=ExpenseStatus.PENDING,
                subtotal=totals.subtotal,
                tax_total=totals.tax_total,
                total_due=totals.total_due,
                amount_paid=Decimal("0.00"),
                balance_due=totals.total_due,
                **values,
            )
            self._db.add(expense)
            self._db.flush()
            self._add_lines(expense, lines)
            return expense

        expense = self._with_reference_retry(_build, "expense")
        logger.info(
            "Created expense: %s",
            expense.expense_number,
            extra={
                "expense_id": str(expense.id),
                "vendor_id": str(expense.vendor_id),
                "total_due": float(expense.total_due),
            },
        )
        return expense

    # READ

    # Single source of truth for expense filtering, including
    # the CANCELED-visibility rule — module-level in queries.py so
    # ExpenseExportQuery shares the identical function.
    _apply_filters = staticmethod(apply_expense_filters)

    def get_by_id(self, expense_id: uuid.UUID) -> Expense:
        """Retrieve expense by UUID with all relationships eagerly loaded."""
        try:
            expense = (
                self._db.query(Expense)
                .options(*EXPENSE_EAGER_LOAD_OPTIONS)
                .filter(Expense.id == expense_id)
                .first()
            )
            if not expense:
                raise NotFoundException(
                    detail=f"Expense with ID '{expense_id}' not found",
                    resource="expense",
                )
            return expense

        except NotFoundException:
            raise
        except SQLAlchemyError as exc:
            logger.exception("Database error retrieving expense %s", expense_id)
            raise DatabaseException("Failed to retrieve expense") from exc

    def generate_pdf_for_download(self, expense_id: uuid.UUID) -> tuple[bytes, Expense]:
        """The expense as a PDF, with the expense for the file name."""
        from app.common.pdf_renderer import DocumentPdfRenderer

        expense = self.get_by_id(expense_id)
        return DocumentPdfRenderer(self._db).render_expense(expense), expense

    def get_by_number(self, expense_number: str) -> Expense:
        """Retrieve expense by system-generated number."""
        try:
            expense = (
                self._db.query(Expense)
                .options(*EXPENSE_EAGER_LOAD_OPTIONS)
                .filter(Expense.expense_number == expense_number)
                .first()
            )
            if not expense:
                raise NotFoundException(
                    detail=f"Expense '{expense_number}' not found",
                    resource="expense",
                )
            return expense

        except NotFoundException:
            raise
        except SQLAlchemyError as exc:
            logger.exception("Database error retrieving expense %s", expense_number)
            raise DatabaseException("Failed to retrieve expense") from exc

    def list_expenses(
        self,
        params: PaginationParams,
        filters: ExpenseFilterParams | None = None,
    ) -> PaginatedResponse[ExpenseSummary]:
        """Paginated expense list with optional filtering and full-text search."""
        try:
            from app.modules.vendors.models import Vendor

            as_of = filters.as_of if filters else None
            status, balance = Expense.as_of_columns(as_of)
            query = (
                self._db.query(
                    Expense.id,
                    Expense.expense_number,
                    Expense.expense_reference,
                    Expense.vendor_id,
                    Expense.expense_date,
                    Expense.due_date,
                    Expense.category,
                    Expense.description,
                    Expense.vendor_reference,
                    Expense.purchase_order_id,
                    PurchaseOrder.po_reference,
                    status.label("status"),
                    Expense.currency,
                    Expense.total_due,
                    balance.label("balance_due"),
                    Expense.is_recurring,
                    Expense.created_at,
                    Vendor.vendor_name.label("vendor_name"),
                )
                .join(Vendor, Expense.vendor_id == Vendor.id)
                .outerjoin(PurchaseOrder, Expense.purchase_order_id == PurchaseOrder.id)
            )

            query = self._apply_filters(query, filters)

            # Count only when requested; over-fetch otherwise.
            total = query.count() if params.with_total else None

            rows = (
                query.order_by(Expense.created_at.desc())
                .offset(params.offset)
                .limit(params.fetch_limit)
                .all()
            )

            items = []
            for row in rows:
                summary = ExpenseSummary.model_validate(row)
                summary.set_as_of(as_of)
                items.append(summary)

            logger.debug(
                "Listed expenses (page %d, total %s)",
                params.page,
                total,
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

        except SQLAlchemyError as exc:
            logger.exception("Database error listing expenses")
            raise DatabaseException("Failed to list expenses") from exc

    def list_for_export(
        self,
        filters: ExpenseFilterParams | None = None,
        include_line_items: bool = False,
        limit: int | None = None,
    ) -> list[Expense]:
        """Return full Expense ORM rows for Excel export, batch-loaded.

        Delegates to ExpenseExportQuery.
        """
        return ExpenseExportQuery(self._db).list(
            filters, include_line_items=include_line_items, limit=limit
        )

    def get_totals(
        self, filters: ExpenseFilterParams | None = None
    ) -> list[ExpenseTotals]:
        """What is unpaid, overdue and in credit, per currency."""
        return ExpenseStatisticsRepository(self._db).totals(filters)

    def get_spending(
        self, filters: ExpenseFilterParams | None = None
    ) -> list[ExpenseSpending]:
        """What the expenses come to and what is paid of it, per currency."""
        return ExpenseStatisticsRepository(self._db).spending(filters)

    def list_payments(
        self, params: PaginationParams, filters: VendorPaymentFilterParams
    ) -> PaginatedResponse[VendorPayment]:
        """Payments on every expense, newest first."""
        return VendorPaymentQuery(self._db).page(params, filters)

    def payment_totals(self, filters: VendorPaymentFilterParams) -> list[PaymentTotal]:
        """What those payments add up to, for each currency on its own."""
        return VendorPaymentQuery(self._db).totals(filters)

    def get_status_counts(
        self, filters: ExpenseFilterParams | None = None
    ) -> ExpenseStatusCounts:
        """Status counts for the filter-tab bar.

        Delegates to ExpenseStatisticsRepository.
        """
        return ExpenseStatisticsRepository(self._db).status_counts(filters)

    def get_statistics(
        self,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict[str, Any]:
        """Aggregated expense statistics for the dashboard.

        Delegates to ExpenseStatisticsRepository.
        """
        return ExpenseStatisticsRepository(self._db).statistics(date_from, date_to)

    # UPDATE

    def update(
        self,
        expense_id: uuid.UUID,
        data: ExpenseUpdate,
        expected_version: int,
    ) -> Expense:
        """
        Update an existing expense with optimistic locking.

        Editable while something is owed, part-paid included: the balance is
        worked out again, and the total cannot drop below what is paid. A paid
        or cancelled expense is read-only. Every edit is audited.
        """
        # Lock row before status check to serialize with concurrent transitions.
        assert_version(self._db, Expense, expense_id, expected_version)

        expense = self.get_by_id(expense_id)

        if not expense.is_editable:
            reason = "cancelled" if expense.status == ExpenseStatus.CANCELED else "paid"
            raise BadRequestException(
                detail=f"This expense cannot be edited because it is {reason}.",
                field="status",
            )

        changes = data.model_dump(exclude_unset=True)
        if not changes:
            return expense
        self._apply_edit(expense, changes)

        logger.info(
            "Updated expense: %s",
            expense.expense_number,
            extra={
                "expense_id": str(expense.id),
                "updated_fields": list(changes.keys()),
                "new_version": expense.version,
            },
        )
        return expense

    # STATUS TRANSITIONS

    def _apply_payment(
        self,
        expense: Expense,
        data: ExpensePaymentCreate,
        *,
        document_id: uuid.UUID | None = None,
        user_id: uuid.UUID | None = None,
        paid_at: datetime | None = None,
    ) -> ExpensePayment:
        """Add a vendor payment to a locked expense and work out its balance."""
        require_day_between(
            data.payment_date,
            expense.expense_date,
            what="payment",
            start="expense",
            field="payment_date",
        )
        # Screens older than payment methods send none, and need no reference.
        if (
            "payment_method" in data.model_fields_set
            and data.payment_method != PaymentMethod.CASH
            and not data.reference
        ):
            raise BadRequestException(
                detail="A reference is required unless the payment is in cash.",
                field="reference",
            )
        payment = ExpensePayment(
            expense_id=expense.id,
            payment_number=self._ref_gen().next_number("VP", "vendor_payment_number"),
            amount=data.amount,
            payment_date=data.payment_date,
            payment_method=data.payment_method,
            reference=data.reference,
            notes=data.notes,
            document_id=document_id,
            recorded_by=user_id,
        )
        self._db.add(payment)
        expense.amount_paid += data.amount
        self._settle(expense, paid_at)
        expense.version += 1
        self._db.flush()
        self._db.expire(expense, ["payment_records"])

        # Durable audit trail: commits atomically with the payment.
        record_audit_event(
            self._db,
            actor_id=user_id,
            entity_type="expense",
            entity_id=expense.id,
            action="payment_recorded",
            after={
                "payment_id": str(payment.id),
                "payment_number": payment.payment_number,
                "amount": str(data.amount),
                "new_balance": str(expense.balance_due),
                "new_status": status_value(expense.status),
            },
        )
        logger.info(
            "Recorded payment %s for expense %s",
            payment.payment_number,
            expense.expense_reference,
            extra={
                "expense_id": str(expense.id),
                "payment_id": str(payment.id),
                "amount": float(data.amount),
                "new_balance": float(expense.balance_due),
            },
        )
        return payment

    def mark_as_paid(
        self,
        expense_id: uuid.UUID,
        paid_at: datetime | None = None,
    ) -> Expense:
        """Record one payment for everything still owed.

        Already settled, it does nothing, so a repeated click is harmless.
        The row lock makes it wait for a payment being recorded elsewhere.
        """
        expense: Expense = self._get_locked(expense_id)
        self._refuse_canceled(expense)
        if expense.balance_due <= 0:
            return expense
        self._apply_payment(
            expense,
            ExpensePaymentCreate(
                amount=expense.balance_due,
                payment_date=reporting_date(paid_at) if paid_at else reporting_date(),
                reference=f"AUTO-SETTLE-{expense.expense_reference}",
                notes="Full settlement via mark_as_paid quick action",
            ),
            user_id=self._actor_id,
            paid_at=paid_at,
        )
        return expense

    @staticmethod
    def _refuse_canceled(expense: Expense) -> None:
        if expense.status == ExpenseStatus.CANCELED:
            raise BadRequestException(
                detail="Cannot record payment for a canceled expense",
                field="status",
            )

    def record_payment(
        self,
        expense_id: uuid.UUID,
        data: ExpensePaymentCreate,
        user_id: uuid.UUID | None = None,
        document_id: uuid.UUID | None = None,
        expected_version: int | None = None,
    ) -> ExpensePayment:
        """Record a vendor payment (VP-0001) against an expense.

        An amount above the balance is accepted on purpose: the app records
        money that has already left, mistakes included, and the vendor
        statement then shows the credit.

        The row lock makes two payments at once count one after the other.
        ``expected_version`` then refuses the second submission of one form;
        without it, a payment identical to one already there is refused.
        """
        expense: Expense = self._get_locked(expense_id)
        assert_version(self._db, Expense, expense_id, expected_version)
        self._refuse_canceled(expense)
        if expected_version is None:
            self._refuse_repeat(expense, data)
        return self._apply_payment(
            expense, data, document_id=document_id, user_id=user_id
        )

    def void_payment(
        self, expense_id: uuid.UUID, payment_id: uuid.UUID, reason: str
    ) -> Expense:
        """Take back a vendor payment that was recorded by mistake.

        It stays in the history with the reason, and the amount is owed again.
        Without other payments the expense can be cancelled.
        """
        expense: Expense = self._get_locked(expense_id)
        payment = mark_voided(
            self._db,
            payment_id,
            ExpensePayment.expense_id == expense.id,
            model=ExpensePayment,
            noun="expense",
            reason=reason,
            actor_id=self._actor_id,
        )
        expense.amount_paid -= payment.amount
        self._settle(expense)
        expense.version += 1
        self._db.flush()
        audit_void(self._db, payment, expense, "expense")
        logger.warning(
            "Voided payment %s on expense %s",
            payment.payment_number,
            expense.expense_reference,
            extra={"expense_id": str(expense.id), "payment_id": str(payment.id)},
        )
        return expense

    @staticmethod
    def _refuse_repeat(expense: Expense, data: ExpensePaymentCreate) -> None:
        for paid in expense.payments:
            if (
                paid.amount == data.amount
                and paid.payment_date == data.payment_date
                and paid.payment_method == data.payment_method
                and (paid.reference or None) == data.reference
            ):
                raise ConflictException(
                    detail=(
                        f"{paid.payment_number} already records this payment. If "
                        "this is another one, give it its own reference."
                    ),
                )

    # DOCUMENT MANAGEMENT

    def attach_document(
        self,
        expense_id: uuid.UUID,
        filename: str,
        file_size_bytes: int,
        mime_type: str,
        storage_key: str,
        source: DocumentSource = DocumentSource.FORM,
        user_id: uuid.UUID | None = None,
        storage: Any | None = None,
        payment_id: uuid.UUID | None = None,
    ) -> ExpenseDocument:
        """
        Persist document metadata after the file has been written to storage.

        The router is responsible for the storage write and must call this
        method only after the storage write succeeds, preventing orphaned
        DB records for files that never landed in storage.

        IThe freshly written object is registered for
        delete-on-rollback (shared ``storage_tx`` utility), so if this
        insert — or the outer request commit — fails, the object is removed
        from storage instead of being orphaned. ``storage`` is injectable
        for tests and defaults to the process storage facade.
        """
        from app.common.storage_tx import schedule_delete_on_rollback
        from app.lib.storage import storage_service

        schedule_delete_on_rollback(self._db, storage or storage_service, storage_key)

        # Confirm expense exists — raises NotFoundException if not
        expense = self.get_by_id(expense_id)
        if payment_id is not None and payment_id not in {
            payment.id for payment in expense.payments
        }:
            raise NotFoundException(
                detail=f"Payment '{payment_id}' not found on this expense",
                resource="payment",
            )

        document = ExpenseDocument(
            expense_id=expense_id,
            payment_id=payment_id,
            document_type=(
                DocumentType.POP
                if payment_id or source == DocumentSource.PAYMENT_MODAL
                else DocumentType.OTHER
            ),
            filename=filename,
            file_size_bytes=file_size_bytes,
            mime_type=mime_type,
            storage_key=storage_key,
            source=source.value,
            uploaded_by=user_id,
        )
        self._db.add(document)
        self._db.flush()

        logger.info(
            "Attached document to expense %s: %s",
            expense_id,
            filename,
            extra={
                "expense_id": str(expense_id),
                "document_id": str(document.id),
                "source": source.value,
                "size_bytes": file_size_bytes,
            },
        )
        return document

    def get_document(
        self,
        expense_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> ExpenseDocument:
        """Fetch a single document record for download URL generation."""
        document = (
            self._db.query(ExpenseDocument)
            .filter(
                ExpenseDocument.id == document_id,
                ExpenseDocument.expense_id == expense_id,
            )
            .first()
        )
        if not document:
            raise NotFoundException(
                detail=(
                    f"Document '{document_id}' not found on expense '{expense_id}'"
                ),
                resource="expense_document",
            )
        return document

    def delete_document(
        self,
        expense_id: uuid.UUID,
        document_id: uuid.UUID,
    ) -> str:
        """
        Remove document metadata and return the storage_key.

        Return type is str — the router uses the returned storage_key
        to delete the object from storage after the DB record is removed.
        The two-step design ensures we don't lose the key before deletion.
        """
        document = self.get_document(expense_id, document_id)

        storage_key = document.storage_key

        self._db.delete(document)
        self._db.flush()

        logger.info(
            "Deleted document %s from expense %s",
            document_id,
            expense_id,
            extra={
                "expense_id": str(expense_id),
                "document_id": str(document_id),
                "storage_key": storage_key,
            },
        )
        return storage_key  # caller deletes from object storage

    # CANCEL

    def cancel(self, expense_id: uuid.UUID) -> Expense:
        """Cancel an expense for good. Only while it has no payments.

        One made from a purchase order gives its quantities back, so the
        order can be billed again.

        Locked load: serializes with payments, so the check cannot act on a
        stale row.
        """
        expense: Expense = self._get_locked(expense_id)

        if expense.status == ExpenseStatus.CANCELED:
            raise BadRequestException(
                detail="Expense is already canceled", field="status"
            )
        if expense.has_payments:
            raise BadRequestException(
                detail="An expense with payments cannot be cancelled.",
                field="status",
            )

        previous_status = expense.status
        self._transition(expense, ExpenseStatus.CANCELED)
        expense.canceled_at = datetime.now(UTC)
        self._db.flush()
        order_billing.release_billed(self._db, expense, self._actor_id)

        # Durable audit trail .
        record_audit_event(
            self._db,
            actor_id=self._actor_id,
            entity_type="expense",
            entity_id=expense.id,
            action="canceled",
            before={"status": status_value(previous_status)},
            after={"status": status_value(ExpenseStatus.CANCELED)},
        )

        logger.warning(
            "Canceled expense: %s",
            expense.expense_reference,
            extra={"expense_id": str(expense.id)},
        )
        return expense

    # DUPLICATE

    def duplicate(
        self,
        expense_id: uuid.UUID,
        user_id: uuid.UUID | None = None,
    ) -> Expense:
        """Copy an expense into a new unpaid one dated today.

        Goes through create(), so tax rules and totals are worked out anew.
        The due date follows the vendor's terms. The vendor's invoice number
        and the purchase order belong to the original and are left off.
        """
        original = self.get_by_id(expense_id)
        return self.create(
            ExpenseCreate(
                vendor_id=original.vendor_id,
                expense_date=reporting_date(),
                currency=original.currency,
                category=original.category,
                description=original.description,
                is_recurring=original.is_recurring,
                notes=original.notes,
                line_items=self._copied_lines(original),
                **{name: getattr(original, name) for name in self._pricing_fields},
            ),
            user_id=user_id,
        )
