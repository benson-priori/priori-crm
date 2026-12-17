"""
Purchase Order ORM models — Purchases module.

A purchase order is a commitment to a vendor, never a payable: it takes no
payments and never appears in payables or statements. Billing it creates an
``Expense``, which is what is owed.

draft → pending → approved → sent is stored, as is canceled. Partially
received and received are derived from the quantities on the lines. Totals
come from ``apply_document_totals``.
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
    and_,
    case,
    func,
    literal,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates
from sqlalchemy.sql.elements import ColumnElement

from app.common.currencies import currency_check
from app.common.database import Base
from app.common.email_outbox import EmailedDocument, email_status_of
from app.common.financial import calculate_discount, get_tax_rate
from app.common.reporting_time import reporting_date
from app.common.tenancy import TenantScoped
from app.constants.enums import (
    Currency,
    DiscountType,
    DocumentSource,
    DocumentType,
    PurchaseOrderStatus,
    TaxType,
)

#: Stored statuses in which goods can be received and billed.
_RECEIVABLE = (PurchaseOrderStatus.APPROVED, PurchaseOrderStatus.SENT)


class PurchaseOrder(TenantScoped, Base):
    """Purchase order raised against a vendor."""

    __tablename__ = "purchase_orders"

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'pending', 'approved', 'sent', 'canceled')",
            name="ck_purchase_orders_valid_status",
        ),
        CheckConstraint(
            "delivery_date IS NULL OR delivery_date >= order_date",
            name="ck_purchase_orders_delivery_after_order_date",
        ),
        CheckConstraint(
            "subtotal >= 0",
            name="ck_purchase_orders_subtotal_non_negative",
        ),
        CheckConstraint(
            "tax_total >= 0",
            name="ck_purchase_orders_tax_total_non_negative",
        ),
        CheckConstraint(
            "total >= 0",
            name="ck_purchase_orders_total_non_negative",
        ),
        CheckConstraint(
            currency_check(),
            name="ck_purchase_orders_valid_currency",
        ),
        CheckConstraint(
            "discount_percentage IS NULL OR "
            "(discount_percentage >= 0 AND discount_percentage <= 100)",
            name="ck_purchase_orders_discount_range",
        ),
        CheckConstraint(
            "vat_rate IS NULL OR (vat_rate >= 0 AND vat_rate <= 1)",
            name="ck_purchase_orders_vat_rate_range",
        ),
        CheckConstraint(
            "vat_enabled = false OR vat_rate IS NOT NULL",
            name="ck_purchase_orders_vat_rate_present_when_enabled",
        ),
        Index("ix_purchase_orders_vendor_status", "vendor_id", "status"),
        Index("ix_purchase_orders_status_delivery_date", "status", "delivery_date"),
        Index("ix_purchase_orders_order_date", "order_date"),
        Index("ix_purchase_orders_created_at", "created_at"),
        # Numbers and references are unique within an organisation
        UniqueConstraint(
            "owner_profile_id", "po_number", name="uq_purchase_orders_po_number"
        ),
        UniqueConstraint(
            "owner_profile_id",
            "po_reference",
            name="uq_purchase_orders_po_reference",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    email_status: Mapped[str | None] = email_status_of(
        EmailedDocument.PURCHASE_ORDER, id
    )

    po_number: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Sortable system number e.g. PO-20260616-001",
    )

    po_reference: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        index=True,
        comment="Short human-facing reference e.g. PO-000042",
    )

    vendor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("vendors.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="Vendor this purchase order is raised against",
    )

    order_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        comment="Date the purchase order was raised",
    )

    delivery_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Expected delivery date — if set must be >= order_date (DB enforced)",
    )

    compliance_ref: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="Jurisdiction-aware compliance reference (no format validation v1)",
    )

    vendor_reference: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
        comment="The vendor's quote number",
    )

    stored_status: Mapped[str] = mapped_column(
        "status",
        String(20),
        nullable=False,
        default=PurchaseOrderStatus.DRAFT,
        server_default=text("'draft'"),
        index=True,
        comment="draft | pending | approved | sent | canceled; receipts are derived",
    )

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default=Currency.KES,
        server_default=text("'KES'"),
        comment="ISO 4217 currency — locked after first save",
    )

    is_recurring: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="Recurring-PO flag. Informational only in v1 — no auto-generation.",
    )

    vat_enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment=(
            "PO-level VAT toggle. When true, tax_total is computed on the "
            "subtotal at vat_rate (not per line item)."
        ),
    )

    vat_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(5, 4),
        nullable=True,
        comment=(
            "Applied VAT rate as a fraction (e.g. 0.1600 for 16%). Required "
            "when vat_enabled is true; NULL otherwise. A free rate chosen by "
            "the user (range enforced 0..1 by CHECK), NOT looked up from the "
            "per-line TAX_RATES table."
        ),
    )

    vat_compliance_ref: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment=(
            "VAT / compliance reference printed on the PO's VAT line. Defaults "
            "from the owner profile's tax_pin at create time; editable per PO."
        ),
    )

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

    tax_total: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="Σ tax_amount across all line items",
    )

    total: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="subtotal - discount + tax_total",
    )

    notes: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Vendor-facing or internal notes",
    )

    terms_and_conditions: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Terms & conditions (max 2000 chars enforced in schema layer)",
    )

    owner_snapshot_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("owner_profile_snapshots.id", ondelete="RESTRICT"),
        nullable=True,
        comment="Immutable owner-profile snapshot used for this PO's header",
    )

    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Timestamp when the PO transitioned to SENT",
    )

    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When it was submitted for approval",
    )

    submitted_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="User who submitted it",
    )

    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When it was approved (NULL if sent before approvals)",
    )

    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="User who approved it",
    )

    canceled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When it was cancelled",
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

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="User who created this purchase order",
    )

    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
        comment="Incremented on every mutating operation — optimistic lock",
    )

    vendor = relationship(
        "Vendor",
        back_populates="purchase_orders",
        lazy="joined",
    )

    line_items = relationship(
        "PurchaseOrderLineItem",
        back_populates="purchase_order",
        cascade="all, delete-orphan",
        order_by="PurchaseOrderLineItem.line_number",
        lazy="selectin",
    )

    documents = relationship(
        "PurchaseOrderDocument",
        back_populates="purchase_order",
        cascade="all, delete-orphan",
        order_by="PurchaseOrderDocument.uploaded_at",
        lazy="selectin",
        foreign_keys="PurchaseOrderDocument.po_id",
    )

    receipts = relationship(
        "PurchaseOrderReceipt",
        back_populates="purchase_order",
        cascade="all, delete-orphan",
        order_by="(PurchaseOrderReceipt.received_on, PurchaseOrderReceipt.created_at)",
        lazy="selectin",
    )

    expenses = relationship(
        "Expense",
        back_populates="purchase_order",
        order_by="Expense.created_at",
        lazy="select",
        passive_deletes="all",
    )

    # Derived status

    @hybrid_property
    def status(self) -> PurchaseOrderStatus:
        """Status today; usable in queries, filters and constructors."""
        stored = PurchaseOrderStatus(self.stored_status or PurchaseOrderStatus.DRAFT)
        received = self.quantity_received
        if stored not in _RECEIVABLE or received <= 0:
            return stored
        if received >= self.quantity_ordered:
            return PurchaseOrderStatus.RECEIVED
        return PurchaseOrderStatus.PARTIAL

    @status.inplace.setter
    def _set_status(self, value: PurchaseOrderStatus | str) -> None:
        """Store a lifecycle status; what was received is never set this way."""
        status = PurchaseOrderStatus(value)
        if status in (PurchaseOrderStatus.PARTIAL, PurchaseOrderStatus.RECEIVED):
            raise ValueError(f"{status} is derived from receipts and cannot be set")
        self.stored_status = status

    @status.inplace.expression
    @classmethod
    def _status_expression(cls) -> ColumnElement[str]:
        received = cls.line_sum(PurchaseOrderLineItem.quantity_received)
        ordered = cls.line_sum(PurchaseOrderLineItem.quantity)
        return case(
            (
                cls.stored_status.not_in([s.value for s in _RECEIVABLE]),
                cls.stored_status,
            ),
            (received <= 0, cls.stored_status),
            (received >= ordered, literal(PurchaseOrderStatus.RECEIVED.value)),
            else_=literal(PurchaseOrderStatus.PARTIAL.value),
        )

    @classmethod
    def line_sum(cls, column: Any) -> Any:
        """SQL total of a line column, per order."""
        return (
            select(func.coalesce(func.sum(column), 0))
            .where(PurchaseOrderLineItem.po_id == cls.id)
            .correlate(cls)
            .scalar_subquery()
        )

    @property
    def quantity_ordered(self) -> Decimal:
        """Units ordered across all lines."""
        return sum((line.quantity for line in self.line_items), Decimal("0"))

    @property
    def quantity_received(self) -> Decimal:
        """Units received across all lines."""
        return sum(
            (line.quantity_received or Decimal("0") for line in self.line_items),
            Decimal("0"),
        )

    @hybrid_property
    def billed_total(self) -> Decimal:
        """Total of the expenses that bill it, cancelled ones left out."""
        return sum(
            (expense.total_due for expense in self.expenses if expense.is_posted),
            Decimal("0.00"),
        )

    @billed_total.inplace.expression
    @classmethod
    def _billed_total_expression(cls) -> Any:
        from app.modules.expenses.models import Expense

        return (
            select(func.coalesce(func.sum(Expense.total_due), 0))
            .where(Expense.purchase_order_id == cls.id, Expense.is_posted)
            .correlate(cls)
            .scalar_subquery()
        )

    @classmethod
    def unbilled_share(cls) -> Any:
        """SQL fraction of the order's value that no expense bills yet.

        Goes by quantity, so an expense whose amount was corrected still
        settles what it bills.
        """
        line = PurchaseOrderLineItem
        left = cls.line_sum(
            line.line_total * (line.quantity - line.quantity_billed) / line.quantity
        )
        return func.coalesce(left / func.nullif(cls.subtotal, 0), 0)

    @property
    def is_fully_billed(self) -> bool:
        """Every unit ordered is on an expense."""
        return all(line.quantity_billed >= line.quantity for line in self.line_items)

    @property
    def billable_lines(self) -> list[tuple["PurchaseOrderLineItem", Decimal]]:
        """``(line, quantity)`` still to bill (handoff §4).

        Once anything has been received, only what was received can be billed;
        before that, the whole order can. What is already billed is left out.
        """
        if self.stored_status not in _RECEIVABLE:
            return []
        by_receipt = self.quantity_received > 0
        pairs = (
            (
                line,
                (line.quantity_received if by_receipt else line.quantity)
                - line.quantity_billed,
            )
            for line in self.line_items
        )
        return [(line, quantity) for line, quantity in pairs if quantity > 0]

    @hybrid_property
    def can_bill(self) -> bool:
        """Whether there is anything left to turn into an expense."""
        return bool(self.billable_lines)

    @can_bill.inplace.expression
    @classmethod
    def _can_bill_expression(cls) -> ColumnElement[bool]:
        line = PurchaseOrderLineItem
        by_receipt = cls.line_sum(line.quantity_received) > 0
        billable = case((by_receipt, line.quantity_received), else_=line.quantity)
        return and_(
            cls.stored_status.in_([status.value for status in _RECEIVABLE]),
            select(line.id)
            .where(line.po_id == cls.id, billable > line.quantity_billed)
            .correlate(cls)
            .exists(),
        )

    @property
    def is_untouched(self) -> bool:
        """Nothing received and nothing billed, so it can still be cancelled."""
        return all(
            not line.quantity_received and not line.quantity_billed
            for line in self.line_items
        )

    @property
    def is_editable(self) -> bool:
        """Draft and pending purchase orders are editable (handoff §4)."""
        return self.stored_status in (
            PurchaseOrderStatus.DRAFT,
            PurchaseOrderStatus.PENDING,
        )

    @property
    def days_late(self) -> int:
        """Days past the delivery date while goods are still expected."""
        waiting = self.status in (
            PurchaseOrderStatus.APPROVED,
            PurchaseOrderStatus.SENT,
            PurchaseOrderStatus.PARTIAL,
        )
        if not waiting or self.delivery_date is None:
            return 0
        return max((reporting_date() - self.delivery_date).days, 0)

    @property
    def discount_value(self) -> Decimal:
        """The discount in money."""
        return calculate_discount(
            self.subtotal, DiscountType.PERCENTAGE, None, self.discount_percentage
        )

    def __repr__(self) -> str:
        return (
            f"<PurchaseOrder(id={self.id}, ref={self.po_reference}, "
            f"status={self.status}, total={self.total})>"
        )


class PurchaseOrderLineItem(TenantScoped, Base):
    """Individual line item within a purchase order."""

    __tablename__ = "purchase_order_line_items"

    __table_args__ = (
        CheckConstraint(
            "quantity > 0",
            name="ck_po_line_items_quantity_positive",
        ),
        CheckConstraint(
            "unit_price >= 0",
            name="ck_po_line_items_price_non_negative",
        ),
        CheckConstraint(
            "line_total >= 0",
            name="ck_po_line_items_total_non_negative",
        ),
        CheckConstraint(
            "tax_amount >= 0",
            name="ck_po_line_items_tax_non_negative",
        ),
        CheckConstraint(
            "quantity_received >= 0 AND quantity_received <= quantity",
            name="ck_po_line_items_received_range",
        ),
        CheckConstraint(
            "quantity_billed >= 0 AND quantity_billed <= quantity",
            name="ck_po_line_items_billed_range",
        ),
        UniqueConstraint(
            "po_id",
            "line_number",
            name="uq_po_line_items_po_line_number",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    po_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("purchase_orders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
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

    quantity_received: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        default=Decimal("0"),
        server_default=text("0"),
        comment="Received so far (sum of the receipts)",
    )

    quantity_billed: Mapped[Decimal] = mapped_column(
        Numeric(10, 2),
        nullable=False,
        default=Decimal("0"),
        server_default=text("0"),
        comment="On expenses that are not cancelled",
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

    tax_amount: Mapped[Decimal] = mapped_column(
        Numeric(15, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0.00"),
        comment="line_total x tax_rate",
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

    purchase_order = relationship("PurchaseOrder", back_populates="line_items")

    @validates("quantity")
    def validate_quantity(self, key: str, value: Decimal) -> Decimal:
        """Mirror of ExpenseLineItem.validate_quantity."""
        if value <= 0:
            raise ValueError(f"{key} must be greater than 0")
        return value

    @property
    def tax_rate(self) -> Decimal:
        """Convenience accessor — consistent with ExpenseLineItem."""
        return get_tax_rate(TaxType(self.tax_type))

    def __repr__(self) -> str:
        return (
            f"<PurchaseOrderLineItem(id={self.id}, po={self.po_id}, "
            f"line={self.line_number}, total={self.line_total})>"
        )


class PurchaseOrderDocument(TenantScoped, Base):
    """
    Supporting document attached to a purchase order.

    source tracks upload context for audit:
        form          → Create / Edit form
        view          → View screen attach button
        payment_modal → Record Payment modal (proof-of-payment)
    """

    __tablename__ = "purchase_order_documents"

    __table_args__ = (
        CheckConstraint(
            "source IN ('form', 'view', 'payment_modal')",
            name="ck_po_documents_valid_source",
        ),
        CheckConstraint(
            f"document_type IN {DocumentType.db_check_values()}",
            name="ck_po_documents_valid_document_type",
        ),
        CheckConstraint(
            "file_size_bytes > 0",
            name="ck_po_documents_size_positive",
        ),
        Index("ix_purchase_order_documents_po_id", "po_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    po_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("purchase_orders.id", ondelete="CASCADE"),
        nullable=False,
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

    document_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="other",
        server_default=text("'other'"),
        comment=(
            "Classifies a payment-modal attachment: 'invoice' (the bill being "
            "paid) or 'pop' (proof of payment). 'other' for PO-level "
            "(form / view) attachments that carry no payment classification."
        ),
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

    purchase_order = relationship(
        "PurchaseOrder",
        back_populates="documents",
        foreign_keys=[po_id],
    )

    @property
    def file_size_kb(self) -> float:
        """Kilobytes rounded to one decimal — used by the document response schema."""
        return round(self.file_size_bytes / 1024, 1)

    def __repr__(self) -> str:
        return (
            f"<PurchaseOrderDocument(id={self.id}, filename={self.filename}, "
            f"source={self.source})>"
        )


class PurchaseOrderReceipt(TenantScoped, Base):
    """One delivery against a purchase order."""

    __tablename__ = "purchase_order_receipts"

    __table_args__ = (Index("ix_purchase_order_receipts_po_id", "po_id"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    po_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("purchase_orders.id", ondelete="CASCADE"),
        nullable=False,
    )

    received_on: Mapped[date] = mapped_column(
        Date, nullable=False, comment="Day the goods or services arrived"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        server_default=text("CURRENT_TIMESTAMP"),
    )

    recorded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True, comment="User who recorded it"
    )

    purchase_order = relationship("PurchaseOrder", back_populates="receipts")

    lines = relationship(
        "PurchaseOrderReceiptLine",
        back_populates="receipt",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class PurchaseOrderReceiptLine(TenantScoped, Base):
    """How much of one order line a delivery brought."""

    __tablename__ = "purchase_order_receipt_lines"

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_po_receipt_lines_quantity_positive"),
        UniqueConstraint(
            "receipt_id", "po_line_id", name="uq_po_receipt_lines_receipt_line"
        ),
        Index("ix_purchase_order_receipt_lines_po_line_id", "po_line_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    receipt_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("purchase_order_receipts.id", ondelete="CASCADE"),
        nullable=False,
    )

    po_line_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("purchase_order_line_items.id", ondelete="CASCADE"),
        nullable=False,
    )

    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)

    receipt = relationship("PurchaseOrderReceipt", back_populates="lines")
