"""SQLAlchemy models for quotes module."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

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
    and_,
    case,
    literal,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.common.currencies import currency_check
from app.common.database import Base
from app.common.email_outbox import EmailedDocument, email_status_of
from app.common.financial import calculate_discount, get_tax_rate
from app.common.reporting_time import reporting_date
from app.common.tenancy import TenantScoped
from app.constants.enums import (
    Currency,
    DiscountType,
    QuoteStatus,
    TaxType,
)


class Quote(TenantScoped, Base):
    """
    Quote entity for sales quotations with financial calculations.

    Stored lifecycle (``stored_status``): DRAFT → SENT → APPROVED → INVOICED.
    ``status`` shows a DRAFT or SENT quote as EXPIRED once its valid-until
    date (``due_date``) has passed; that is derived on every read, in Python
    and in SQL alike (handoff §4). An approved quote does not expire.

    Converting a SENT quote approves it on the way.

    Financial Formula:
        subtotal = SUM(line_items.line_total)
        discount_value = discount_amount OR (subtotal * discount_percentage / 100)
        tax_total = SUM(line_items.tax_amount)
        total_due = subtotal - discount_value + tax_total
    """

    __tablename__ = "quotes"

    __table_args__ = (
        # Check constraints for data integrity
        CheckConstraint(
            "status IN ('draft', 'sent', 'approved', 'invoiced')",
            name="ck_quotes_valid_status",
        ),
        CheckConstraint(
            "due_date >= transaction_date",
            name="ck_quotes_due_after_transaction",
        ),
        CheckConstraint(
            "subtotal >= 0",
            name="ck_quotes_subtotal_non_negative",
        ),
        CheckConstraint(
            "total_due >= 0",
            name="ck_quotes_total_non_negative",
        ),
        CheckConstraint(
            currency_check(),
            name="ck_quotes_valid_currency",
        ),
        CheckConstraint(
            "(discount_type = 'amount' AND discount_percentage IS NULL) OR "
            "(discount_type = 'percentage' AND discount_amount IS NULL) OR "
            "(discount_type IS NULL AND discount_amount IS NULL AND discount_percentage IS NULL)",
            name="ck_quotes_discount_type_consistency",
        ),
        CheckConstraint(
            "vat_rate IS NULL OR (vat_rate >= 0 AND vat_rate <= 1)",
            name="ck_quotes_vat_rate_range",
        ),
        CheckConstraint(
            "vat_enabled = false OR vat_rate IS NOT NULL",
            name="ck_quotes_vat_rate_present_when_enabled",
        ),
        # Indexes for common queries
        Index("ix_quotes_customer_status", "customer_id", "status"),
        Index("ix_quotes_status_due_date", "status", "due_date"),
        Index("ix_quotes_transaction_date", "transaction_date"),
        Index("ix_quotes_created_at", "created_at"),
        # Lets a Sales Desk quote reference (organisation, quote).
        UniqueConstraint("owner_profile_id", "id", name="uq_quotes_owner_id"),
        # Numbers and references are unique within an organisation
        UniqueConstraint(
            "owner_profile_id", "quote_number", name="uq_quotes_quote_number"
        ),
        UniqueConstraint(
            "owner_profile_id", "quote_reference", name="uq_quotes_quote_reference"
        ),
    )

    # Primary Key
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    email_status: Mapped[str | None] = email_status_of(EmailedDocument.QUOTE, id)

    # Quote Identification
    quote_number: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="System-generated quote number (e.g., QTE-20260315)",
    )

    quote_reference: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="User-facing quote reference (e.g., QT-0101)",
    )

    # Foreign Keys
    customer_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Customer receiving this quote",
    )

    # Sales Desk linkage (issue #44): a quote may originate from a pipeline
    # deal. Nullable — standalone quotes stay untouched — and SET NULL on
    # deal deletion so quotes always survive their deal (deal *closure*
    # doesn't touch this row at all; won/lost deals keep their quotes).
    deal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("deals.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Deal this quote was created from (Sales Desk), if any",
    )

    # Dates
    transaction_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Quote issue date",
    )

    due_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
        comment="Quote expiry date",
    )

    # Status & Currency
    stored_status: Mapped[str] = mapped_column(
        "status",
        String(20),
        nullable=False,
        default=QuoteStatus.DRAFT,
        server_default=text("'draft'"),
        index=True,
        comment="draft | sent | approved | invoiced; expired is derived",
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default=Currency.KES,
        server_default=text("'KES'"),
        comment="Quote currency (ISO 4217)",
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
        comment="Final quote amount: subtotal - discount + tax",
    )

    # Optional Fields
    rfq_rfp_number: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="RFQ/RFP reference number",
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Customer-facing notes/terms (appears on quote)",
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
        comment="When quote was sent to customer",
    )

    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When quote was approved",
    )

    invoiced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When quote was converted to invoice",
    )

    expired_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When quote expired (auto-set by scheduled job)",
    )

    # Audit Fields
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="User who created this quote",
    )

    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="User who approved this quote",
    )

    # Immutable owner-header snapshot captured at issue time.
    owner_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("owner_profile_snapshots.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Owner profile as it was when this quote was issued",
    )

    # Optimistic Locking
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
        comment="Version number for optimistic locking",
    )

    # Related Invoice (when converted)
    related_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("invoices.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="Invoice created from this quote",
    )

    # Relationships
    customer = relationship(
        "Customer",
        back_populates="quotes",
        lazy="joined",
    )

    line_items = relationship(
        "QuoteLineItem",
        back_populates="quote",
        cascade="all, delete-orphan",
        order_by="QuoteLineItem.line_number",
        lazy="selectin",
    )

    related_invoice = relationship(
        "Invoice",
        foreign_keys=[related_invoice_id],
        lazy="select",
    )

    # Derived status

    @hybrid_property
    def status(self) -> QuoteStatus:
        """Status today; usable in queries, filters and constructors."""
        stored = QuoteStatus(self.stored_status or QuoteStatus.DRAFT)
        if (
            stored in (QuoteStatus.DRAFT, QuoteStatus.SENT)
            and self.due_date < reporting_date()
        ):
            return QuoteStatus.EXPIRED
        return stored

    @status.inplace.setter
    def _set_status(self, value: QuoteStatus | str) -> None:
        """Store a lifecycle status; an expired quote is one that was sent."""
        status = QuoteStatus(value)
        self.stored_status = (
            QuoteStatus.SENT if status == QuoteStatus.EXPIRED else status
        )

    @status.inplace.expression
    @classmethod
    def _status_expression(cls) -> ColumnElement[str]:
        """SQL twin of the rule above."""
        return case(
            (
                and_(
                    cls.stored_status.in_([QuoteStatus.DRAFT, QuoteStatus.SENT]),
                    cls.due_date < reporting_date(),
                ),
                literal(QuoteStatus.EXPIRED.value),
            ),
            else_=cls.stored_status,
        )

    # Properties
    @property
    def is_draft(self) -> bool:
        """Never sent, so it can be deleted, also once it has expired."""
        return self.stored_status == QuoteStatus.DRAFT

    @property
    def is_editable(self) -> bool:
        """Check if quote can be edited."""
        return self.status in [QuoteStatus.DRAFT, QuoteStatus.SENT]

    @property
    def is_expired(self) -> bool:
        """Check if quote has lapsed."""
        return self.status == QuoteStatus.EXPIRED

    @property
    def days_until_expiry(self) -> int:
        """Calculate days until expiry (negative if expired)."""
        return (self.due_date - reporting_date()).days

    @property
    def can_convert_to_invoice(self) -> bool:
        """SENT or APPROVED (so not expired), and not already converted."""
        return (
            self.status in (QuoteStatus.APPROVED, QuoteStatus.SENT)
            and self.related_invoice_id is None
        )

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
            f"<Quote(id={self.id}, number={self.quote_number}, "
            f"status={self.status}, total={self.total_due})>"
        )


class QuoteLineItem(TenantScoped, Base):
    """
    Individual line item within a quote.

    Each line represents a product/service being quoted.
    """

    __tablename__ = "quote_line_items"

    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_quote_line_items_quantity_positive",
        ),
        CheckConstraint(
            "unit_price >= 0",
            name="ck_quote_line_items_price_non_negative",
        ),
        CheckConstraint(
            "line_total >= 0",
            name="ck_quote_line_items_total_non_negative",
        ),
        CheckConstraint(
            "tax_amount >= 0",
            name="ck_quote_line_items_tax_non_negative",
        ),
        UniqueConstraint(
            "quote_id", "line_number", name="uq_quote_line_items_quote_line_number"
        ),
        # A line can only point at a product of its own organisation, and a
        # product some line points at cannot be deleted (RESTRICT). The line
        # keeps its own name and price, so a product change never alters a
        # quote. No relationship(): nothing navigates from a line to a product.
        ForeignKeyConstraint(
            ["owner_profile_id", "product_id"],
            ["products.owner_profile_id", "products.id"],
            name="fk_quote_line_items_product",
            ondelete="RESTRICT",
        ),
        Index(
            "ix_quote_line_items_product_id",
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

    quote_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("quotes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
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
        comment="Product/service name",
    )

    description: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Detailed line item description",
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
    quote = relationship("Quote", back_populates="line_items")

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
            f"<QuoteLineItem(id={self.id}, quote={self.quote_id}, "
            f"line={self.line_number}, item={self.item_name}, total={self.line_total})>"
        )
