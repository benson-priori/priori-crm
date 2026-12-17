"""SQLAlchemy models for Sales Desk quotes.

A Sales Desk quote prices licences and services for a deal, before tax. It is
not an accounting document: once the customer accepts it, it is synced, which
makes a draft quote in Business Central.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ColumnElement,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    and_,
    case,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.currencies import currency_check
from app.common.database import Base
from app.common.email_outbox import EmailedDocument, email_status_of
from app.common.reporting_time import reporting_date
from app.common.tenancy import TenantScoped
from app.constants.enums import (
    ProductKind,
    SalesQuoteBilling,
    SalesQuoteDisplayStatus,
    SalesQuoteStatus,
)

_STATUS_CHECK_VALUES = ", ".join(f"'{m.value}'" for m in SalesQuoteStatus)
_KIND_CHECK_VALUES = ", ".join(f"'{m.value}'" for m in ProductKind)

#: A quote in one of these expires once its valid-until date has passed.
EXPIRING_STATUSES = (SalesQuoteStatus.DRAFT.value, SalesQuoteStatus.SENT.value)


class SalesQuote(TenantScoped, Base):
    """One offer on a deal, in one currency, without tax.

    draft -> sent -> accepted or declined; accepted -> synced. Prices, the
    annual billing discount and the totals are stored when a draft is saved, so
    a later price change does not alter a quote. The company is the deal's.
    """

    __tablename__ = "sales_quotes"

    __table_args__ = (
        UniqueConstraint("owner_profile_id", "id", name="uq_sales_quotes_owner_id"),
        UniqueConstraint(
            "owner_profile_id", "quote_number", name="uq_sales_quotes_quote_number"
        ),
        # Syncing twice cannot make two links to one quote, nor the other way.
        UniqueConstraint(
            "owner_profile_id", "synced_quote_id", name="uq_sales_quotes_synced_quote"
        ),
        ForeignKeyConstraint(
            ["owner_profile_id", "deal_id"],
            ["deals.owner_profile_id", "deals.id"],
            name="fk_sales_quotes_deal",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["owner_profile_id", "synced_quote_id"],
            ["quotes.owner_profile_id", "quotes.id"],
            name="fk_sales_quotes_synced_quote",
            ondelete="RESTRICT",
        ),
        CheckConstraint(currency_check(), name="valid_currency"),
        CheckConstraint(f"status IN ({_STATUS_CHECK_VALUES})", name="valid_status"),
        CheckConstraint("valid_until >= quote_date", name="valid_after_quote_date"),
        CheckConstraint(
            "annual_discount_pct >= 0 AND annual_discount_pct < 100",
            name="valid_annual_discount",
        ),
        CheckConstraint(
            "(status = 'synced') = (synced_quote_id IS NOT NULL)",
            name="linked_when_synced",
        ),
        CheckConstraint(
            "list_total >= 0 AND annual_total >= 0 AND one_off_total >= 0",
            name="totals_not_negative",
        ),
        Index("ix_sales_quotes_deal", "deal_id"),
        Index("ix_sales_quotes_status_valid", "status", "valid_until"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )
    email_status: Mapped[str | None] = email_status_of(EmailedDocument.SALES_QUOTE, id)

    quote_number: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="QTE-YYYYMMDD-NNN, from the same sequence as Business Central",
    )

    deal_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    currency: Mapped[str] = mapped_column(String(3), nullable=False)

    quote_date: Mapped[date] = mapped_column(Date, nullable=False)

    valid_until: Mapped[date] = mapped_column(Date, nullable=False)

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=SalesQuoteStatus.DRAFT.value,
        server_default=text("'draft'"),
    )

    annual_discount_pct: Mapped[Decimal] = mapped_column(
        Numeric(5, 2),
        nullable=False,
        comment="Discount for annual billing when the draft was last saved",
    )

    list_total: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, comment="First year at list prices"
    )

    annual_total: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, comment="Seats for a year (ARR)"
    )

    one_off_total: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, comment="Services, charged once"
    )

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    answered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="When accepted or declined"
    )

    synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    synced_quote_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="The Business Central quote made from this one",
    )

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )

    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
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

    deal = relationship(
        "Deal", primaryjoin="Deal.id == foreign(SalesQuote.deal_id)", lazy="joined"
    )

    synced_quote = relationship(
        "Quote",
        primaryjoin="Quote.id == foreign(SalesQuote.synced_quote_id)",
        lazy="joined",
    )

    lines: Mapped[list["SalesQuoteLine"]] = relationship(
        "SalesQuoteLine",
        primaryjoin="SalesQuote.id == foreign(SalesQuoteLine.sales_quote_id)",
        order_by="SalesQuoteLine.line_number",
        cascade="all, delete-orphan",
        passive_deletes=True,
        lazy="selectin",
    )

    @property
    def total(self) -> Decimal:
        """The first year: a year of the seats, and the services."""
        return self.annual_total + self.one_off_total

    @staticmethod
    def display_status() -> ColumnElement[str]:
        """The stored status, or expired for an open quote past its date."""
        return case(
            (
                and_(
                    SalesQuote.status.in_(EXPIRING_STATUSES),
                    SalesQuote.valid_until < reporting_date(),
                ),
                SalesQuoteDisplayStatus.EXPIRED.value,
            ),
            else_=SalesQuote.status,
        )

    @property
    def is_expired(self) -> bool:
        return self.status in EXPIRING_STATUSES and self.valid_until < reporting_date()


class SalesQuoteLine(TenantScoped, Base):
    """One product on a Sales Desk quote, as it was priced."""

    __tablename__ = "sales_quote_lines"

    __table_args__ = (
        UniqueConstraint(
            "sales_quote_id", "line_number", name="uq_sales_quote_lines_number"
        ),
        ForeignKeyConstraint(
            ["owner_profile_id", "sales_quote_id"],
            ["sales_quotes.owner_profile_id", "sales_quotes.id"],
            name="fk_sales_quote_lines_quote",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["owner_profile_id", "product_id"],
            ["products.owner_profile_id", "products.id"],
            name="fk_sales_quote_lines_product",
            ondelete="RESTRICT",
        ),
        CheckConstraint(f"kind IN ({_KIND_CHECK_VALUES})", name="valid_kind"),
        CheckConstraint(
            f"(kind = 'service' AND billing = '{SalesQuoteBilling.ONCE.value}') OR "
            f"(kind = 'seat' AND billing IN ('{SalesQuoteBilling.ANNUAL.value}', "
            f"'{SalesQuoteBilling.MONTHLY.value}'))",
            name="billing_matches_kind",
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("discount_pct BETWEEN 0 AND 100", name="valid_discount"),
        Index("ix_sales_quote_lines_product", "product_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    sales_quote_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False
    )

    line_number: Mapped[int] = mapped_column(Integer, nullable=False)

    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    product_name: Mapped[str] = mapped_column(String(120), nullable=False)

    kind: Mapped[str] = mapped_column(String(20), nullable=False)

    billing: Mapped[str] = mapped_column(String(20), nullable=False)

    quantity: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="Seats, or units of a service"
    )

    discount_pct: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)

    list_price: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, comment="Per user per month, or per unit"
    )

    unit_price: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, comment="List price after the discounts"
    )

    list_total: Mapped[Decimal] = mapped_column(Numeric(15, 2), nullable=False)

    line_total: Mapped[Decimal] = mapped_column(
        Numeric(15, 2), nullable=False, comment="For a year, or once for a service"
    )
