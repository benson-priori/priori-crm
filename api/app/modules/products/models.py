"""The products module: an organisation's price catalogue (ADR-0017).

A product is something the organisation sells per seat per month. Its list
price is stored once, in US dollars; the price in another currency is derived
when it is needed (the deal desk converts at the organisation's rate), so
nothing here ever holds a converted amount.

Quote and invoice lines point at the product they were priced from
(``product_id``) but keep their own name, description and price: changing or
removing a product never alters a document. The database refuses to delete a
product a line points at, and refuses a line that points at another
organisation's product (composite foreign key, see the line item models).
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, validates
from sqlalchemy.sql.elements import ColumnElement

from app.common.database import Base
from app.common.financial import quantize_money
from app.common.tenancy import TenantScoped
from app.constants.enums import ProductStatus

#: Longest product name (``products.name``).
NAME_MAX_LENGTH = 120
#: Longest product description (enforced by the schema layer).
DESCRIPTION_MAX_LENGTH = 500
#: Most products an organisation can have; a catalogue is a short list.
MAX_PRODUCTS = 100

#: The currency list prices are stored in.
LIST_CURRENCY = "USD"
#: Months in the "per seat per year" price.
MONTHS_PER_YEAR = 12
#: Seats in the "10-seat ARR" figure on the price list.
ARR_SEATS = 10


class Product(TenantScoped, Base):
    """One product in an organisation's catalogue.

    Lifecycle: active <-> inactive. A product nothing refers to can be
    deleted; the database refuses to delete a referenced one.
    """

    __tablename__ = "products"

    # Check names are the short form: the naming convention prefixes them
    # (ck_products_valid_status, ...).
    __table_args__ = (
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        CheckConstraint("usd_per_seat_month > 0", name="positive_price"),
        CheckConstraint("status IN ('active', 'inactive')", name="valid_status"),
        CheckConstraint("position > 0", name="positive_position"),
        # The target of the composite foreign keys on quote and invoice
        # lines: a line can only point at a product of its own organisation.
        UniqueConstraint("owner_profile_id", "id", name="uq_products_owner_id"),
        # A name is unique within an organisation whatever its status: an
        # inactive product keeps its name, so it is reactivated, not recreated.
        Index(
            "uq_products_owner_name",
            "owner_profile_id",
            text("lower(btrim(name))"),
            unique=True,
        ),
        Index(
            "ix_products_owner_status_position",
            "owner_profile_id",
            "status",
            "position",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
        comment="System-generated product UUID",
    )

    name: Mapped[str] = mapped_column(
        String(NAME_MAX_LENGTH),
        nullable=False,
        comment="Product name; unique per organisation, ignoring case and spaces",
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Optional description (at most 500 characters, schema-enforced)",
    )

    usd_per_seat_month: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        comment=(
            "List price per seat per month in US dollars; other currencies "
            "are derived from it at quote time"
        ),
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=ProductStatus.ACTIVE,
        server_default=text("'active'"),
        comment="active | inactive",
    )

    position: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Catalogue order, 1-based (the quote builder lists in this order)",
    )

    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
        comment="Incremented on every write; used for optimistic concurrency",
    )

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="UUID of the user who created this product",
    )

    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="UUID of the user who last changed this product",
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

    @validates("name")
    def _validate_name(self, key: str, value: str) -> str:
        """Names are stored stripped and never blank."""
        stripped = (value or "").strip()
        if not stripped:
            raise ValueError("name must not be blank")
        return stripped

    # Behaviour

    @property
    def is_active(self) -> bool:
        return self.status == ProductStatus.ACTIVE

    @property
    def usd_per_seat_year(self) -> Decimal:
        """List price per seat per year (monthly x 12), in US dollars."""
        return quantize_money(self.usd_per_seat_month * MONTHS_PER_YEAR)

    @property
    def usd_ten_seat_arr(self) -> Decimal:
        """Annual recurring revenue of a 10-seat order at list, in US dollars."""
        return quantize_money(self.usd_per_seat_month * MONTHS_PER_YEAR * ARR_SEATS)

    def price_in(self, currency: str, units_per_usd: Decimal) -> Decimal:
        """List price per seat per month in ``currency``.

        The one place that answers "what does this product cost in currency
        C": US dollars as stored, any other currency converted at
        ``units_per_usd`` (the organisation's rate for that currency). Every
        reader of a product price goes through here, so a future
        per-currency price table changes this method and nothing else.
        """
        if currency == LIST_CURRENCY:
            return quantize_money(self.usd_per_seat_month)
        return quantize_money(self.usd_per_seat_month * units_per_usd)

    @staticmethod
    def catalogue_order() -> tuple[ColumnElement, ...]:
        """The order every catalogue read uses: position, then name."""
        return (Product.position, func.lower(Product.name), Product.id)

    def __repr__(self) -> str:
        return (
            f"<Product(id={self.id}, name={self.name!r}, "
            f"status={self.status}, version={self.version})>"
        )
