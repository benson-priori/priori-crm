import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    ColumnElement,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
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

from app.common.currencies import currency_check
from app.common.database import Base
from app.common.email_outbox import EmailedDocument, email_status_of
from app.common.exchange_rate import HasExchangeRate, exchange_rate_check
from app.common.financial import calculate_discount, get_tax_rate
from app.common.payment_status import payment_status, payment_status_case
from app.common.reporting_time import reporting_date
from app.common.tenancy import TenantScoped
from app.constants.enums import (
    Currency,
    DiscountType,
    InvoiceStatus,
    TaxType,
)


class Invoice(HasExchangeRate, TenantScoped, Base):
    """
    Invoice entity with financial calculations and state machine.

    Stored lifecycle (``stored_status``): DRAFT → SENT → CANCELED.
    ``status`` is what the invoice shows as: a SENT invoice is PAID, OVERDUE,
    PARTIAL or SENT depending on its balance and due date (handoff §4). It is
    derived on every read, in Python and in SQL alike, so no job has to keep
    it up to date.

    Financial Formula:
        subtotal = SUM(line_items.line_total)
        discount_value = discount_amount OR (subtotal * discount_percentage / 100)
        tax_total = SUM(line_items.tax_amount)
        total_due = subtotal - discount_value + tax_total
        balance_due = total_due - amount_paid
    """

    __tablename__ = "invoices"

    __table_args__ = (
        # Check constraints for data integrity
        CheckConstraint(
            "status IN ('draft', 'sent', 'canceled')",
            name="ck_invoices_valid_status",
        ),
        CheckConstraint(
            "due_date >= transaction_date",
            name="ck_invoices_due_after_transaction",
        ),
        CheckConstraint(
            "subtotal >= 0",
            name="ck_invoices_subtotal_non_negative",
        ),
        CheckConstraint(
            "total_due >= 0",
            name="ck_invoices_total_non_negative",
        ),
        CheckConstraint(
            "amount_paid >= 0",
            name="ck_invoices_amount_paid_non_negative",
        ),
        # NOTE: there is deliberately no ``balance_due >= 0`` CHECK. This app
        # records payments rather than taking them, so an overpayment is a
        # legitimate recordable event and balance_due (= total_due -
        # amount_paid) is allowed to go negative to represent a credit owed
        # back. See migration a6b7c8d9e0f1.
        CheckConstraint(
            currency_check(),
            name="ck_invoices_valid_currency",
        ),
        CheckConstraint(
            "(discount_type = 'amount' AND discount_percentage IS NULL) OR "
            "(discount_type = 'percentage' AND discount_amount IS NULL) OR "
            "(discount_type IS NULL AND discount_amount IS NULL AND discount_percentage IS NULL)",
            name="ck_invoices_discount_type_consistency",
        ),
        CheckConstraint(
            "vat_rate IS NULL OR (vat_rate >= 0 AND vat_rate <= 1)",
            name="ck_invoices_vat_rate_range",
        ),
        CheckConstraint(
            "vat_enabled = false OR vat_rate IS NOT NULL",
            name="ck_invoices_vat_rate_present_when_enabled",
        ),
        exchange_rate_check("invoices"),
        # Indexes for common queries
        Index("ix_invoices_customer_status", "customer_id", "status"),
        Index("ix_invoices_status_due_date", "status", "due_date"),
        Index("ix_invoices_transaction_date", "transaction_date"),
        Index("ix_invoices_created_at", "created_at"),
        # Numbers and references are unique within an organisation
        UniqueConstraint(
            "owner_profile_id", "invoice_number", name="uq_invoices_invoice_number"
        ),
        UniqueConstraint(
            "owner_profile_id",
            "invoice_reference",
            name="uq_invoices_invoice_reference",
        ),
    )

    # Primary Key
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    email_status: Mapped[str | None] = email_status_of(EmailedDocument.INVOICE, id)

    # Invoice Identification
    invoice_number: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="System-generated invoice number (e.g., INV-20240707)",
    )

    invoice_reference: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="User-facing invoice reference (e.g., IN-0101)",
    )

    # Foreign Keys
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Customer receiving this invoice",
    )

    # Dates
    transaction_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Invoice issue date",
    )

    due_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
        comment="Payment due date",
    )

    # Status & Currency
    stored_status: Mapped[str] = mapped_column(
        "status",
        String(20),
        nullable=False,
        default=InvoiceStatus.DRAFT,
        server_default=text("'draft'"),
        index=True,
        comment="draft | sent | canceled; paid, partial and overdue are derived",
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default=Currency.KES,
        server_default=text("'KES'"),
        comment="Invoice currency (ISO 4217)",
    )

    # Financial Amounts
    subtotal: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Sum of all line items before discount/tax",
    )

    # Discount
    discount_type: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        comment="Type of discount: 'amount' or 'percentage'",
    )

    discount_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2),
        nullable=True,
        comment="Fixed discount amount (if discount_type = 'amount')",
    )

    discount_percentage: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 2),
        nullable=True,
        comment="Discount percentage 0-100 (if discount_type = 'percentage')",
    )

    # Document-level VAT (sales VAT toggle — mirrors PO-level VAT). When
    # enabled, tax_total is computed once on the discounted subtotal at
    # vat_rate and line items persist tax_type=no_tax / tax_amount=0.
    vat_enabled: Mapped[bool] = mapped_column(
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="Enable document-level VAT computed on the discounted subtotal",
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
        comment="Sum of all tax amounts",
    )

    total_due: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Final invoice amount: subtotal - discount + tax",
    )

    amount_paid: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Total amount paid against this invoice",
    )

    balance_due: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Remaining balance: total_due - amount_paid",
    )

    # Optional Fields
    rfq_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Purchase order or RFQ reference number",
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Customer-facing notes (appears on invoice)",
    )

    terms_and_conditions: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Terms & conditions (max 2000 chars enforced in schema layer)",
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
        comment="Record creation timestamp",
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=lambda: datetime.now(UTC),
        comment="Last update timestamp",
    )

    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When invoice was sent to customer",
    )

    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When invoice was fully paid",
    )

    canceled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When invoice was cancelled (NULL if before this was recorded)",
    )

    overdue_notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When the nightly overdue email covered this invoice",
    )

    # Audit Fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="User who created this invoice",
    )

    # Immutable owner-header snapshot captured at issue time. NULL
    # for never-issued (DRAFT) invoices, which render from the live profile.
    owner_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("owner_profile_snapshots.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Owner profile as it was when this invoice was issued",
    )

    # Optimistic Locking
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
        comment="Version number for optimistic locking",
    )

    # Relationships
    customer = relationship(
        "Customer",
        back_populates="invoices",
        lazy="joined",
    )

    line_items = relationship(
        "InvoiceLineItem",
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="InvoiceLineItem.line_number",
        lazy="selectin",
    )

    #: Every payment, the voided ones included: see payments, voided_payments.
    payment_records = relationship(
        "Payment",
        back_populates="invoice",
        cascade="all, delete-orphan",
        order_by="Payment.payment_date.desc()",
        lazy="selectin",
    )

    # The quote this invoice was converted from, if any (the link is stored
    # on the quote).
    source_quote = relationship(
        "Quote",
        foreign_keys="Quote.related_invoice_id",
        uselist=False,
        viewonly=True,
        lazy="selectin",
    )

    # Derived status

    @hybrid_property
    def status(self) -> InvoiceStatus:
        """Status today; usable in queries, filters and constructors."""
        return self._derive_status(
            self.amount_paid or Decimal("0"), self.balance_due, reporting_date()
        )

    @status.inplace.setter
    def _set_status(self, value: InvoiceStatus | str) -> None:
        """Store the lifecycle status behind ``value`` (see InvoiceStatus)."""
        self.stored_status = InvoiceStatus(value).stored

    @status.inplace.expression
    @classmethod
    def _status_expression(cls) -> ColumnElement[str]:
        return cls._status_case(cls.amount_paid, cls.balance_due, reporting_date())

    @hybrid_property
    def is_posted(self) -> bool:
        """Issued and not cancelled: counts in balances and reports."""
        return self.stored_status == InvoiceStatus.SENT

    def _derive_status(
        self, paid: Decimal, balance: Decimal | None, as_of: date
    ) -> InvoiceStatus:
        """First rule that matches, handoff §4. Keep in step with _status_case."""
        stored = InvoiceStatus(self.stored_status or InvoiceStatus.DRAFT)
        if stored != InvoiceStatus.SENT:
            return stored
        return payment_status(
            InvoiceStatus.SENT,
            paid=paid,
            balance=balance,
            due_date=self.due_date,
            as_of=as_of,
        )

    @classmethod
    def _status_case(cls, paid: Any, balance: Any, as_of: date) -> ColumnElement[str]:
        """SQL twin of _derive_status."""
        return payment_status_case(
            cls.stored_status,
            InvoiceStatus.SENT,
            paid=paid,
            balance=balance,
            due_date=cls.due_date,
            as_of=as_of,
        )

    @classmethod
    def as_of_columns(cls, as_of: date | None) -> tuple[Any, Any]:
        """``(status, balance)`` SQL expressions on a past date.

        The balance counts only payments dated on or before ``as_of``, so a
        period-end view stays the same whatever is paid later. ``None`` means
        today, answered from the running totals on the invoice.
        """
        if as_of is None:
            return cls.status, cls.balance_due
        paid = (
            select(func.coalesce(func.sum(Payment.amount), 0))
            .where(
                Payment.invoice_id == cls.id,
                Payment.counts,
                Payment.payment_date <= as_of,
            )
            .correlate(cls)
            .scalar_subquery()
        )
        balance = cls.total_due - paid
        return cls._status_case(paid, balance, as_of), balance

    # Properties
    @property
    def is_editable(self) -> bool:
        """Editable until it is cancelled or has a payment (handoff §4)."""
        return self.stored_status != InvoiceStatus.CANCELED and not self.has_payments

    @property
    def payments(self) -> "list[Payment]":
        """The payments that count, newest first."""
        return [payment for payment in self.payment_records if payment.counts]

    @property
    def voided_payments(self) -> "list[Payment]":
        """Payments recorded by mistake. They are only shown, never counted."""
        return [payment for payment in self.payment_records if not payment.counts]

    @property
    def has_payments(self) -> bool:
        """Whether any payment is recorded (a payment is always positive)."""
        return (self.amount_paid or Decimal("0")) > 0

    @property
    def quote_id(self) -> uuid.UUID | None:
        """The quote this invoice was converted from."""
        return self.source_quote.id if self.source_quote else None

    @property
    def is_paid(self) -> bool:
        """Check if invoice is fully paid."""
        return self.status == InvoiceStatus.PAID

    @property
    def is_overdue(self) -> bool:
        """Check if invoice is past due date with a balance."""
        return self.status == InvoiceStatus.OVERDUE

    @property
    def days_overdue(self) -> int:
        """Calculate days overdue (0 if not overdue)."""
        return (reporting_date() - self.due_date).days if self.is_overdue else 0

    @property
    def discount_value(self) -> Decimal:
        """Calculate actual discount value."""
        return calculate_discount(
            self.subtotal,
            DiscountType(self.discount_type) if self.discount_type else None,
            self.discount_amount,
            self.discount_percentage,
        )

    def __repr__(self) -> str:
        """String representation for debugging."""
        return (
            f"<Invoice(id={self.id}, number={self.invoice_number}, "
            f"status={self.status}, total={self.total_due})>"
        )


class InvoiceLineItem(TenantScoped, Base):
    """
    Individual line item within an invoice.

    """

    __tablename__ = "invoice_line_items"

    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_line_items_quantity_positive",
        ),
        CheckConstraint(
            "unit_price >= 0",
            name="ck_line_items_price_non_negative",
        ),
        CheckConstraint(
            "line_total >= 0",
            name="ck_line_items_total_non_negative",
        ),
        CheckConstraint(
            "tax_amount >= 0",
            name="ck_line_items_tax_non_negative",
        ),
        CheckConstraint(
            "taxable_value IS NULL OR taxable_value >= 0",
            name="ck_line_items_taxable_value_non_negative",
        ),
        Index("ix_line_items_invoice_id", "invoice_id"),
        UniqueConstraint(
            "invoice_id", "line_number", name="uq_line_items_invoice_line_number"
        ),
        # A line can only point at a product of its own organisation, and a
        # product some line points at cannot be deleted (RESTRICT). The line
        # keeps its own name and price, so a product change never alters an
        # invoice. No relationship(): nothing navigates from a line to a product.
        ForeignKeyConstraint(
            ["owner_profile_id", "product_id"],
            ["products.owner_profile_id", "products.id"],
            name="fk_invoice_line_items_product",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_invoice_line_items_product_id",
            "product_id",
            postgresql_where=text("product_id IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
    )

    product_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment=("Catalogue product the line was priced from (NULL = free-text line)"),
    )

    line_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Order of line items (1-based)",
    )

    item_name: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        comment="Product/service name (preserved from quote on conversion)",
    )

    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Line item description",
    )

    quantity: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        comment="Quantity of items",
    )

    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        comment="Price per unit",
    )

    line_total: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        comment="Total before tax: quantity x unit_price",
    )

    tax_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=TaxType.VAT_16,
        comment="Tax type for this line",
    )

    taxable_value: Mapped[Decimal | None] = mapped_column(
        Numeric(15, 2),
        nullable=True,
        comment="Post-discount taxable base; NULL marks an unreconciled legacy line",
    )

    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Tax amount for this line",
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
    invoice = relationship("Invoice", back_populates="line_items")

    @validates("quantity")
    def validate_quantity_positive(self, key: str, value: Decimal) -> Decimal:
        """Ensure quantity is strictly positive."""
        if value <= 0:
            raise ValueError(f"{key} must be greater than 0")
        return value

    @property
    def tax_rate(self) -> Decimal:
        """Get tax rate as decimal (e.g., 0.16 for 16% VAT)."""
        return get_tax_rate(TaxType(self.tax_type))

    def __repr__(self) -> str:
        return (
            f"<InvoiceLineItem(id={self.id}, invoice={self.invoice_id}, "
            f"line={self.line_number}, total={self.line_total})>"
        )


class Payment(TenantScoped, Base):
    """
    Payment record against an invoice.

    Multiple payments can be applied to a single invoice (partial payments).

    A payment recorded by mistake is voided, not deleted. It stays in the
    history with the reason and counts nowhere, in any period: whatever adds
    payments up filters on ``counts``.
    """

    __tablename__ = "payments"

    __table_args__ = (
        CheckConstraint(
            "amount > 0",
            name="ck_payments_amount_positive",
        ),
        CheckConstraint(
            "(voided_at IS NULL) = (void_reason IS NULL)",
            name="ck_payments_void_has_reason",
        ),
        Index("ix_payments_invoice_id", "invoice_id"),
        Index("ix_payments_payment_date", "payment_date"),
        # Receipt numbers are unique within an organisation
        UniqueConstraint(
            "owner_profile_id", "payment_number", name="uq_payments_payment_number"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="CASCADE"),
        nullable=False,
    )

    payment_number: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="System-generated payment number (e.g. PMT-0001)",
    )

    amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        comment="Payment amount",
    )

    payment_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Date payment was received",
    )

    payment_method: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        comment="Payment method used",
    )

    reference: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
        comment="Payment reference (check number, transaction ID, etc.)",
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Internal notes about this payment",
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

    voided_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When it was voided. A voided payment counts nowhere",
    )

    voided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="User who voided this payment",
    )

    void_reason: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        comment="Why it was voided",
    )

    # Relationships
    invoice = relationship("Invoice", back_populates="payment_records")

    @hybrid_property
    def counts(self) -> bool:
        """Whether it counts towards the invoice: it has not been voided."""
        return self.voided_at is None

    @counts.inplace.expression
    @classmethod
    def _counts_expression(cls) -> ColumnElement[bool]:
        return cls.voided_at.is_(None)

    def __repr__(self) -> str:
        return (
            f"<Payment(id={self.id}, invoice={self.invoice_id}, "
            f"amount={self.amount}, method={self.payment_method})>"
        )
