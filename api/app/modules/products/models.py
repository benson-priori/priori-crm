"""The products module: an organisation's price catalogue (ADR-0017).

A product is a seat licence, priced per user per month, or a one-off service,
priced per unit. Its list price is stored in US dollars. The price in another
currency is the fixed one the organisation set (``product_prices``) or, without
one, the dollar price converted when it is needed at the organisation's rate,
so nothing here ever holds a converted amount.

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
    ForeignKeyConstraint,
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
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates
from sqlalchemy.sql.elements import ColumnElement

from app.common.currencies import currency_check
from app.common.database import Base
from app.common.financial import quantize_money
from app.common.tenancy import TenantScoped
from app.constants.enums import ProductKind, ProductStatus

#: Longest product name (``products.name``).
NAME_MAX_LENGTH = 120
#: Longest product description (enforced by the schema layer).
DESCRIPTION_MAX_LENGTH = 500
#: Longest product category (``products.category``).
CATEGORY_MAX_LENGTH = 60
#: The category of a product nobody has put in one.
DEFAULT_CATEGORY = "Other"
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
        CheckConstraint("usd_price > 0", name="positive_price"),
        CheckConstraint("btrim(category) <> ''", name="category_not_blank"),
        CheckConstraint("kind IN ('seat', 'service')", name="valid_kind"),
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

    category: Mapped[str] = mapped_column(
        String(CATEGORY_MAX_LENGTH),
        nullable=False,
        default=DEFAULT_CATEGORY,
        server_default=text(f"'{DEFAULT_CATEGORY}'"),
        comment="Group on the price list, such as Microsoft 365 or Services",
    )

    kind: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default=ProductKind.SEAT,
        server_default=text("'seat'"),
        comment="seat (per user per month) | service (one-off per unit)",
    )

    usd_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        comment=(
            "List price in US dollars: per user per month (seat) or per unit "
            "(service); other currencies are converted from it unless they "
            "have a fixed price"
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

    prices: Mapped[list["ProductPrice"]] = relationship(
        "ProductPrice",
        primaryjoin="Product.id == foreign(ProductPrice.product_id)",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ProductPrice.currency",
        lazy="selectin",
    )

    @validates("name", "category")
    def _validate_text(self, key: str, value: str) -> str:
        """Names and categories are stored stripped and never blank."""
        stripped = (value or "").strip()
        if not stripped:
            raise ValueError(f"{key} must not be blank")
        return stripped

    # Behaviour

    @property
    def is_active(self) -> bool:
        return self.status == ProductStatus.ACTIVE

    @property
    def is_seat(self) -> bool:
        return self.kind == ProductKind.SEAT

    @property
    def usd_per_seat_year(self) -> Decimal | None:
        """A seat's list price per year (monthly x 12), in US dollars."""
        if not self.is_seat:
            return None
        return quantize_money(self.usd_price * MONTHS_PER_YEAR)

    @property
    def usd_ten_seat_arr(self) -> Decimal | None:
        """Annual recurring revenue of a 10-seat order at list, in US dollars."""
        if not self.is_seat:
            return None
        return quantize_money(self.usd_price * MONTHS_PER_YEAR * ARR_SEATS)

    @property
    def fixed_prices(self) -> dict[str, Decimal]:
        """The prices set by hand, by currency. US dollars are never among them."""
        return {price.currency: price.price for price in self.prices}

    def price_in(self, currency: str, units_per_usd: Decimal) -> Decimal:
        """List price in ``currency``, per user per month or per unit.

        The one place that answers "what does this product cost in currency
        C": US dollars as stored, the fixed price if the organisation set one,
        or else converted at ``units_per_usd`` (its rate for the currency).
        """
        if currency == LIST_CURRENCY:
            return quantize_money(self.usd_price)
        fixed = self.fixed_prices.get(currency)
        if fixed is not None:
            return quantize_money(fixed)
        return quantize_money(self.usd_price * units_per_usd)

    @staticmethod
    def catalogue_order() -> tuple[ColumnElement, ...]:
        """The order every catalogue read uses: position, then name."""
        return (Product.position, func.lower(Product.name), Product.id)

    def __repr__(self) -> str:
        return (
            f"<Product(id={self.id}, name={self.name!r}, "
            f"status={self.status}, version={self.version})>"
        )


class ProductPrice(TenantScoped, Base):
    """A product's fixed list price in one currency other than US dollars."""

    __tablename__ = "product_prices"

    __table_args__ = (
        # Only a product of the same organisation, and gone with it.
        ForeignKeyConstraint(
            ["owner_profile_id", "product_id"],
            ["products.owner_profile_id", "products.id"],
            name="fk_product_prices_product",
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "product_id", "currency", name="uq_product_prices_product_currency"
        ),
        CheckConstraint(currency_check(), name="valid_currency"),
        CheckConstraint(f"currency <> '{LIST_CURRENCY}'", name="not_usd"),
        CheckConstraint("price > 0", name="positive_price"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )

    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        comment="Never USD: that price is products.usd_price",
    )

    price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        comment="List price per user per month (seat) or per unit (service)",
    )

    def __repr__(self) -> str:
        return (
            f"<ProductPrice(product_id={self.product_id}, "
            f"{self.currency} {self.price})>"
        )
