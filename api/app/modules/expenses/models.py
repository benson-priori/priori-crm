"""
Expense ORM models — Purchases module.

An expense is a vendor's bill. Only PENDING or CANCELED is stored; partial,
paid and overdue are derived from its payments and due date on every read
(see ``Expense.status``). Totals come from ``apply_document_totals``.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates
from sqlalchemy.sql.elements import ColumnElement

from app.common.currencies import currency_check
from app.common.database import Base
from app.common.exchange_rate import HasExchangeRate, exchange_rate_check
from app.common.financial import calculate_discount, get_tax_rate
from app.common.payment_status import payment_status, payment_status_case
from app.common.reporting_time import reporting_date
from app.common.tenancy import TenantScoped
from app.common.voiding import Voidable, void_check
from app.constants.enums import (
    Currency,
    DiscountType,
    DocumentSource,
    DocumentType,
    ExpenseStatus,
    PaymentMethod,
    PurchaseCategory,
    TaxType,
)


class Expense(HasExchangeRate, TenantScoped, Base):
    """
    Expense record payable to a vendor.
    """

    __tablename__ = "expenses"

    __table_args__ = (
        # Status integrity
        CheckConstraint(
            "status IN ('pending', 'canceled')",
            name="ck_expenses_valid_status",
        ),
        # Date ordering
        CheckConstraint(
            "due_date >= expense_date",
            name="ck_expenses_due_after_expense_date",
        ),
        # Financial non-negativity
        CheckConstraint(
            "subtotal >= 0",
            name="ck_expenses_subtotal_non_negative",
        ),
        CheckConstraint(
            "tax_total >= 0",
            name="ck_expenses_tax_total_non_negative",
        ),
        CheckConstraint(
            "total_due >= 0",
            name="ck_expenses_total_due_non_negative",
        ),
        CheckConstraint(
            "amount_paid >= 0",
            name="ck_expenses_amount_paid_non_negative",
        ),
        # NOTE: no ``balance_due >= 0`` CHECK on purpose. Overpayment is
        # recordable and balance_due (= total_due - amount_paid) may go
        # negative to represent a credit owed back. See migration a6b7c8d9e0f1.
        CheckConstraint(
            currency_check(),
            name="ck_expenses_valid_currency",
        ),
        CheckConstraint(
            PurchaseCategory.db_check("category"),
            name="ck_expenses_valid_category",
        ),
        CheckConstraint(
            "discount_percentage IS NULL OR "
            "(discount_percentage >= 0 AND discount_percentage <= 100)",
            name="ck_expenses_discount_range",
        ),
        CheckConstraint(
            "vat_rate IS NULL OR (vat_rate >= 0 AND vat_rate <= 1)",
            name="ck_expenses_vat_rate_range",
        ),
        CheckConstraint(
            "vat_enabled = false OR vat_rate IS NOT NULL",
            name="ck_expenses_vat_rate_present_when_enabled",
        ),
        exchange_rate_check("expenses"),
        # Query-path indexes
        Index("ix_expenses_purchase_order_id", "purchase_order_id"),
        Index("ix_expenses_vendor_status", "vendor_id", "status"),
        Index("ix_expenses_status_due_date", "status", "due_date"),
        Index("ix_expenses_expense_date", "expense_date"),
        Index("ix_expenses_created_at", "created_at"),
        # Numbers and references are unique within an organisation
        UniqueConstraint(
            "owner_profile_id", "expense_number", name="uq_expenses_expense_number"
        ),
        UniqueConstraint(
            "owner_profile_id",
            "expense_reference",
            name="uq_expenses_expense_reference",
        ),
    )

    # Primary key
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    # Identification
    expense_number: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Sortable system number e.g. EXP-20260519-001",
    )

    expense_reference: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Short human-facing reference e.g. EXP-0042",
    )

    # Foreign keys
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vendors.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Vendor this expense is payable to",
    )

    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("purchase_orders.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Purchase order this expense bills, if any",
    )

    vendor_reference: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
        comment="The vendor's own invoice number",
    )

    category: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default=PurchaseCategory.OTHER,
        server_default=text("'Other'"),
        comment="What the purchase is for",
    )

    description: Mapped[str] = mapped_column(
        String(600),
        nullable=False,
        default="",
        server_default=text("''"),
        comment="Short description, e.g. Internet, December",
    )

    # Dates
    expense_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Date the expense was incurred",
    )

    due_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
        comment="Payment due date — must be >= expense_date (DB enforced)",
    )

    # Status & currency
    stored_status: Mapped[str] = mapped_column(
        "status",
        String(20),
        nullable=False,
        default=ExpenseStatus.PENDING,
        server_default=text("'pending'"),
        index=True,
        comment="pending | canceled; partial, paid and overdue are derived",
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default=Currency.KES,
        server_default=text("'KES'"),
        comment="ISO 4217 currency — locked after first save",
    )

    # Recurring flag
    is_recurring: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment=("Recurring-bill flag. Informational only in v1 — no auto-generation."),
    )

    # Financial amounts
    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Σ line_total across all line items",
    )

    discount_percentage: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
        comment="Discount percentage 0-100 on the subtotal",
    )

    vat_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="VAT charged once on the discounted subtotal, not per line",
    )

    vat_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
        comment="Document-level VAT rate as a fraction (e.g. 0.1600)",
    )

    tax_total: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Σ tax_amount across all line items",
    )

    total_due: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="subtotal - discount + tax_total",
    )

    amount_paid: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Cumulative amount recorded via ExpensePayment records",
    )

    balance_due: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="total_due - amount_paid",
    )

    # Optional metadata
    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Vendor-facing or internal notes",
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=lambda: datetime.now(UTC),
    )

    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the balance first reached zero",
    )

    canceled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When it was cancelled (NULL if before this was recorded)",
    )

    # Audit
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="User who created this expense record",
    )

    # Optimistic locking
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
        comment="Incremented on every mutating operation — optimistic lock",
    )

    # Relationships
    vendor = relationship(
        "Vendor",
        back_populates="expenses",
        lazy="joined",
    )

    line_items = relationship(
        "ExpenseLineItem",
        back_populates="expense",
        cascade="all, delete-orphan",
        order_by="ExpenseLineItem.line_number",
        lazy="selectin",
    )

    #: Every payment, the voided ones included: see payments, voided_payments.
    payment_records = relationship(
        "ExpensePayment",
        back_populates="expense",
        cascade="all, delete-orphan",
        order_by="ExpensePayment.payment_date",
        lazy="selectin",
    )

    documents = relationship(
        "ExpenseDocument",
        back_populates="expense",
        cascade="all, delete-orphan",
        order_by="ExpenseDocument.uploaded_at",
        lazy="selectin",
        foreign_keys="ExpenseDocument.expense_id",
    )

    purchase_order = relationship(
        "PurchaseOrder", back_populates="expenses", lazy="select"
    )

    # Derived status

    @hybrid_property
    def status(self) -> ExpenseStatus:
        """Status today; usable in queries, filters and constructors."""
        stored = ExpenseStatus(self.stored_status or ExpenseStatus.PENDING)
        if stored == ExpenseStatus.CANCELED:
            return stored
        return payment_status(
            ExpenseStatus.PENDING,
            paid=self.amount_paid or Decimal("0"),
            balance=self.balance_due,
            due_date=self.due_date,
            as_of=reporting_date(),
        )

    @status.inplace.setter
    def _set_status(self, value: ExpenseStatus | str) -> None:
        """Store the lifecycle status behind ``value`` (see ExpenseStatus)."""
        self.stored_status = ExpenseStatus(value).stored

    @status.inplace.expression
    @classmethod
    def _status_expression(cls) -> ColumnElement[str]:
        return cls._status_case(cls.amount_paid, cls.balance_due, reporting_date())

    @hybrid_property
    def is_posted(self) -> bool:
        """Not cancelled: counts in payables, statements and reports."""
        return self.stored_status == ExpenseStatus.PENDING

    @classmethod
    def _status_case(cls, paid: Any, balance: Any, as_of: date) -> ColumnElement[str]:
        return payment_status_case(
            cls.stored_status,
            ExpenseStatus.PENDING,
            paid=paid,
            balance=balance,
            due_date=cls.due_date,
            as_of=as_of,
        )

    @classmethod
    def as_of_columns(cls, as_of: date | None) -> tuple[Any, Any]:
        """``(status, balance)`` SQL expressions on a past date.

        Counts only payments dated on or before ``as_of``; ``None`` is today,
        from the running totals. Same contract as ``Invoice.as_of_columns``.
        """
        if as_of is None:
            return cls.status, cls.balance_due
        paid = (
            select(func.coalesce(func.sum(ExpensePayment.amount), 0))
            .where(
                ExpensePayment.expense_id == cls.id,
                ExpensePayment.counts,
                ExpensePayment.payment_date <= as_of,
            )
            .correlate(cls)
            .scalar_subquery()
        )
        balance = cls.total_due - paid
        return cls._status_case(paid, balance, as_of), balance

    def position(self, as_of: date | None) -> tuple[ExpenseStatus, Decimal, Decimal]:
        """``(status, paid, balance)`` of a loaded expense on ``as_of``."""
        if as_of is None:
            return self.status, self.amount_paid, self.balance_due
        paid = sum(
            (p.amount for p in self.payments if p.payment_date <= as_of),
            Decimal("0.00"),
        )
        balance = self.total_due - paid
        if not self.is_posted:
            return ExpenseStatus.CANCELED, paid, balance
        status = payment_status(
            ExpenseStatus.PENDING,
            paid=paid,
            balance=balance,
            due_date=self.due_date,
            as_of=as_of,
        )
        return status, paid, balance

    # Computed properties

    @property
    def is_editable(self) -> bool:
        """Editable while something is still owed on it.

        A part-paid expense stays editable on purpose: bills get corrected
        after a first payment. Once settled or cancelled it is read-only.
        """
        return self.status not in (ExpenseStatus.PAID, ExpenseStatus.CANCELED)

    @property
    def payments(self) -> "list[ExpensePayment]":
        """The payments that count, oldest first."""
        return [payment for payment in self.payment_records if payment.counts]

    @property
    def voided_payments(self) -> "list[ExpensePayment]":
        """Payments recorded by mistake. They are only shown, never counted."""
        return [payment for payment in self.payment_records if not payment.counts]

    @property
    def has_payments(self) -> bool:
        """Whether any payment counts (a payment is always positive)."""
        return (self.amount_paid or Decimal("0")) > 0

    @property
    def is_paid(self) -> bool:
        return self.status == ExpenseStatus.PAID

    @property
    def is_overdue(self) -> bool:
        return self.status == ExpenseStatus.OVERDUE

    @property
    def days_overdue(self) -> int:
        return (reporting_date() - self.due_date).days if self.is_overdue else 0

    @property
    def discount_value(self) -> Decimal:
        """The discount in money."""
        return calculate_discount(
            self.subtotal, DiscountType.PERCENTAGE, None, self.discount_percentage
        )

    @property
    def po_reference(self) -> str | None:
        """Reference of the purchase order it bills."""
        return self.purchase_order.po_reference if self.purchase_order else None

    def __repr__(self) -> str:
        return (
            f"<Expense(id={self.id}, ref={self.expense_reference}, "
            f"status={self.status}, total={self.total_due})>"
        )


class ExpenseLineItem(TenantScoped, Base):
    """Individual line item within an expense."""

    __tablename__ = "expense_line_items"

    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_expense_line_items_quantity_positive",
        ),
        CheckConstraint(
            "unit_price >= 0",
            name="ck_expense_line_items_price_non_negative",
        ),
        CheckConstraint(
            "line_total >= 0",
            name="ck_expense_line_items_total_non_negative",
        ),
        CheckConstraint(
            "tax_amount >= 0",
            name="ck_expense_line_items_tax_non_negative",
        ),
        CheckConstraint(
            "taxable_value IS NULL OR taxable_value >= 0",
            name="ck_expense_line_items_taxable_value_non_negative",
        ),
        Index("ix_expense_line_items_po_line_id", "po_line_id"),
        UniqueConstraint(
            "expense_id",
            "line_number",
            name="uq_expense_line_items_expense_line_number",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    expense_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("expenses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    po_line_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("purchase_order_line_items.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Purchase order line this line bills",
    )

    line_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Display order (1-based)",
    )

    item_name: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        comment="Product or service name",
    )

    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Detailed line item description",
    )

    quantity: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
    )

    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
    )

    line_total: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        comment="quantity x unit_price",
    )

    tax_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=TaxType.VAT_16,
        comment="Tax type applied to this line (e.g. vat_16)",
    )

    taxable_value: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2),
        nullable=True,
        comment="Post-discount taxable base of this line",
    )

    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="taxable_value x tax_rate",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=lambda: datetime.now(UTC),
    )

    # Relationships
    expense = relationship("Expense", back_populates="line_items")

    # Validators
    @validates("quantity")
    def validate_quantity(self, key: str, value: Decimal) -> Decimal:
        """Mirror of InvoiceLineItem.validate_quantity_positive."""
        if value <= 0:
            raise ValueError(f"{key} must be greater than 0")
        return value

    @property
    def tax_rate(self) -> Decimal:
        """Convenience accessor — consistent with InvoiceLineItem."""
        return get_tax_rate(TaxType(self.tax_type))

    def __repr__(self) -> str:
        return (
            f"<ExpenseLineItem(id={self.id}, expense={self.expense_id}, "
            f"line={self.line_number}, total={self.line_total})>"
        )


class ExpenseDocument(TenantScoped, Base):
    """
    Supporting document attached to an expense.

    Defined BEFORE ExpensePayment so the FK from ExpensePayment.document_id
    resolves without forward-reference issues at mapper configuration time.

    source tracks upload context for audit:
        form          → Create / Edit form
        view          → View screen attach button
        payment_modal → Record Payment modal (proof-of-payment)
    """

    __tablename__ = "expense_documents"

    __table_args__ = (
        CheckConstraint(
            "source IN ('form', 'view', 'payment_modal')",
            name="ck_expense_documents_valid_source",
        ),
        CheckConstraint(
            f"document_type IN {DocumentType.db_check_values()}",
            name="ck_expense_documents_valid_document_type",
        ),
        CheckConstraint(
            "file_size_bytes > 0",
            name="ck_expense_documents_size_positive",
        ),
        Index("ix_expense_documents_expense_id", "expense_id"),
        Index("ix_expense_documents_payment_id", "payment_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    expense_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("expenses.id", ondelete="CASCADE"),
        nullable=False,
    )

    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        # expense_payments.document_id points back here; use_alter breaks the
        # cycle so create_all can order the two tables.
        ForeignKey(
            "expense_payments.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_expense_documents_payment_id",
        ),
        nullable=True,
        comment="Vendor payment this document is proof of, if any",
    )

    document_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=DocumentType.OTHER,
        server_default=text("'other'"),
        comment="invoice (the bill), pop (proof of payment) or other",
    )

    filename: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        comment="Original filename as uploaded by user",
    )

    file_size_bytes: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
        comment="File size in bytes — displayed as KB in UI",
    )

    mime_type: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="MIME type for correct Content-Type header on download",
    )

    storage_key: Mapped[str] = mapped_column(
        String(1000),
        nullable=False,
        comment="Object storage path / key — never exposed in API responses",
    )

    source: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=DocumentSource.FORM,
        server_default=text("'form'"),
        comment="Upload context: form | view | payment_modal",
    )

    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
    )

    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="User who attached the document",
    )

    # Relationships
    expense = relationship(
        "Expense",
        back_populates="documents",
        foreign_keys=[expense_id],
    )

    # Computed helpers
    @property
    def file_size_kb(self) -> float:
        """Kilobytes rounded to one decimal — used by ExpenseDocumentResponse."""
        return round(self.file_size_bytes / 1024, 1)

    def __repr__(self) -> str:
        return (
            f"<ExpenseDocument(id={self.id}, filename={self.filename}, "
            f"source={self.source})>"
        )


class ExpensePayment(Voidable, TenantScoped, Base):
    """
    A vendor payment (VP-0001) against an expense.

    ``amount`` is in the expense's currency and is what counts. Payments
    carried over from purchase orders may have been made in another currency;
    ``original_*`` and ``exchange_rate`` keep them exactly as recorded.

    One recorded by mistake is voided, not deleted: see ``Voidable``.
    """

    __tablename__ = "expense_payments"

    __table_args__ = (
        CheckConstraint(
            "amount > 0",
            name="ck_expense_payments_amount_positive",
        ),
        CheckConstraint(
            PaymentMethod.db_check("payment_method"),
            name="ck_expense_payments_valid_method",
        ),
        CheckConstraint(
            "num_nonnulls(original_amount, original_currency, exchange_rate) IN (0, 3)",
            name="ck_expense_payments_original_complete",
        ),
        void_check("expense_payments"),
        UniqueConstraint(
            "owner_profile_id",
            "payment_number",
            name="uq_expense_payments_payment_number",
        ),
        Index("ix_expense_payments_expense_id", "expense_id"),
        Index("ix_expense_payments_payment_date", "payment_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    expense_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("expenses.id", ondelete="CASCADE"),
        nullable=False,
    )

    payment_number: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="System-generated vendor payment number (e.g. VP-0001)",
    )

    payment_method: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=PaymentMethod.OTHER,
        server_default=text("'other'"),
        comment="How it was paid; 'other' for payments older than this column",
    )

    amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        comment="Amount settled in this payment transaction",
    )

    payment_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Date payment was made — required",
    )

    reference: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
        comment="Transaction ID, cheque number, or remittance reference",
    )

    invoice_number: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
        comment="Vendor invoice number(s) noted on a former purchase order payment",
    )

    original_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2),
        nullable=True,
        comment="Amount as paid, when that was in another currency",
    )

    original_currency: Mapped[str | None] = mapped_column(
        String(3),
        nullable=True,
        comment="Currency it was paid in, when not the expense's",
    )

    exchange_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(18, 8),
        nullable=True,
        comment="Rate from the original currency to the expense's",
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Internal notes for this payment entry",
    )

    # Proof-of-payment document uploaded in Record Payment modal
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        # References expense_documents — table defined above this class
        ForeignKey("expense_documents.id", ondelete="SET NULL"),
        nullable=True,
        comment="Optional proof-of-payment document",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
    )

    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="User who recorded this payment",
    )

    # Relationships
    expense = relationship("Expense", back_populates="payment_records")

    proof_document = relationship(
        "ExpenseDocument",
        foreign_keys=[document_id],
    )

    def __repr__(self) -> str:
        return (
            f"<ExpensePayment(id={self.id}, expense={self.expense_id}, "
            f"amount={self.amount}, date={self.payment_date})>"
        )
