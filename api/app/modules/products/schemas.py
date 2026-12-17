"""Pydantic schemas for the Products module API.

Requests and responses use the same words (``name``, ``description``,
``usd_price``); a request may spell the price ``usdPrice``.
``status`` and ``position`` are never accepted on create or update: the
lifecycle goes through activate / deactivate and the order through
``PUT /products/order``, so the state machine and the ordering rules cannot
be bypassed.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.common.currencies import CurrencyCode
from app.common.validators import empty_str_to_none
from app.constants.enums import ProductKind, ProductStatus
from app.modules.products.models import (
    CATEGORY_MAX_LENGTH,
    DEFAULT_CATEGORY,
    DESCRIPTION_MAX_LENGTH,
    LIST_CURRENCY,
    MAX_PRODUCTS,
    NAME_MAX_LENGTH,
)

#: Digits of ``products.usd_price`` (``numeric(12, 2)``).
PRICE_MAX_DIGITS = 12
_CENTS = Decimal("0.01")


def _clean_name(value: Any) -> Any:
    """Strip a name before the length checks run; a blank name is refused."""
    if value is None:
        raise ValueError("A product needs a name.")
    if isinstance(value, str):
        value = value.strip()
        if not value:
            raise ValueError("A product needs a name.")
    return value


def _clean_description(value: Any) -> Any:
    """Strip a description before the length check runs; blank means none."""
    if isinstance(value, str):
        value = value.strip()
    return empty_str_to_none(value)


def _clean_category(value: Any) -> Any:
    """Strip a category before the length checks run; blank means Other."""
    if isinstance(value, str):
        value = value.strip()
    return value or DEFAULT_CATEGORY


def _to_cents(value: Decimal) -> Decimal:
    return value.quantize(_CENTS)


# Requests


class ProductPriceInput(BaseModel):
    """A fixed list price in one currency."""

    currency: CurrencyCode = Field(description="Any currency but USD")
    price: Decimal = Field(gt=0, max_digits=PRICE_MAX_DIGITS, decimal_places=2)

    @field_validator("currency")
    @classmethod
    def _not_the_list_currency(cls, value: str) -> str:
        if value == LIST_CURRENCY:
            raise ValueError("The USD price is usdPrice.")
        return value

    @field_validator("price")
    @classmethod
    def _round_price(cls, value: Decimal) -> Decimal:
        return _to_cents(value)


def _one_price_per_currency(
    value: list[ProductPriceInput] | None,
) -> list[ProductPriceInput] | None:
    currencies = [price.currency for price in value or []]
    if len(currencies) != len(set(currencies)):
        raise ValueError("Give each currency one price.")
    return value


_PRICES_HELP = (
    "Fixed list prices in other currencies. A currency without one is "
    "converted from the USD price at the organisation's rate"
)


class ProductCreate(BaseModel):
    """A new product. It is appended to the end of the catalogue, active."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=NAME_MAX_LENGTH,
        description="Product name, unique within the organisation (ignoring case)",
    )
    description: str | None = Field(
        None,
        max_length=DESCRIPTION_MAX_LENGTH,
        description="Optional description; blank means none",
    )
    category: str = Field(
        DEFAULT_CATEGORY,
        min_length=1,
        max_length=CATEGORY_MAX_LENGTH,
        description="Group on the price list; blank means Other",
    )
    kind: ProductKind = Field(
        ProductKind.SEAT,
        description="seat: per user per month. service: one-off, per unit",
    )
    usd_price: Decimal = Field(
        ...,
        gt=0,
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=2,
        alias="usdPrice",
        description="List price in US dollars, per user per month or per unit",
    )
    prices: list[ProductPriceInput] = Field(
        default_factory=list, max_length=50, description=_PRICES_HELP
    )

    _strip_name = field_validator("name", mode="before")(_clean_name)
    _strip_description = field_validator("description", mode="before")(
        _clean_description
    )
    _strip_category = field_validator("category", mode="before")(_clean_category)
    _round_price = field_validator("usd_price")(_to_cents)
    _unique_prices = field_validator("prices")(_one_price_per_currency)

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "example": {
                "name": "Microsoft 365 Business Premium",
                "description": "Email, Office apps and device security",
                "category": "Microsoft 365",
                "kind": "seat",
                "usdPrice": "22.00",
                "prices": [{"currency": "KES", "price": "2860.00"}],
            }
        },
    }


class ProductUpdate(BaseModel):
    """Partial update: only the fields sent are changed.

    An omitted field is left alone; ``description`` may be cleared with
    ``null`` or ``""``. ``prices`` replaces every fixed price, so ``[]``
    removes them all; only ones in a currency that is turned off stay. The other fields are required values, so sending them
    as ``null`` is refused.
    """

    name: str | None = Field(None, min_length=1, max_length=NAME_MAX_LENGTH)
    description: str | None = Field(None, max_length=DESCRIPTION_MAX_LENGTH)
    category: str | None = Field(None, min_length=1, max_length=CATEGORY_MAX_LENGTH)
    kind: ProductKind | None = None
    usd_price: Decimal | None = Field(
        None,
        gt=0,
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=2,
        alias="usdPrice",
    )
    prices: list[ProductPriceInput] | None = Field(
        None, max_length=50, description=_PRICES_HELP
    )

    _strip_name = field_validator("name", mode="before")(_clean_name)
    _strip_description = field_validator("description", mode="before")(
        _clean_description
    )
    _strip_category = field_validator("category", mode="before")(_clean_category)
    _unique_prices = field_validator("prices")(_one_price_per_currency)

    @field_validator("usd_price", "kind", "prices", mode="before")
    @classmethod
    def _required_value(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("This cannot be empty.")
        return value

    @field_validator("usd_price")
    @classmethod
    def _round_price(cls, value: Decimal | None) -> Decimal | None:
        return None if value is None else _to_cents(value)

    model_config = {"populate_by_name": True}


class ProductOrder(BaseModel):
    """The whole catalogue in its new order.

    Must name every product of the organisation, active or not, exactly once;
    anything else means the list changed under the client, which is a 409.
    """

    product_ids: list[UUID] = Field(
        ...,
        max_length=MAX_PRODUCTS,
        alias="productIds",
        description="Every product of the organisation, in the new order",
    )

    model_config = {"populate_by_name": True}


class ProductFilterParams(BaseModel):
    """Filters of the product list (and of its counts, which ignore status)."""

    status: ProductStatus | None = Field(
        None, description="Filter by status; omit for every product"
    )
    search: str | None = Field(
        None,
        max_length=100,
        description="Search across the name and the description",
    )
    category: str | None = Field(None, description="Only this category")

    model_config = {"populate_by_name": True}


# Responses


class ProductListPrice(BaseModel):
    """What a product costs at list in one of the organisation's currencies."""

    currency: str
    price: Decimal
    fixed: bool = Field(
        description="Set by hand; false when converted from the USD price"
    )


class ProductResponse(BaseModel):
    """A product as the Products page and the pickers show it.

    The derived prices are computed on the server (clients never compute
    money).
    """

    id: UUID
    name: str
    description: str | None = None
    category: str
    kind: ProductKind
    usd_price: Decimal = Field(
        description="List price in US dollars, per user per month or per unit"
    )
    usd_per_seat_year: Decimal | None = Field(
        None, description="Monthly price x 12, in US dollars; null for a service"
    )
    usd_ten_seat_arr: Decimal | None = Field(
        None, description="10 seats for a year, in US dollars; null for a service"
    )
    price_list: list[ProductListPrice] = Field(
        description="The list price in every currency that is turned on"
    )
    status: ProductStatus
    position: int = Field(description="Catalogue order, 1-based")
    version: int = Field(description="Send back as expectedVersion when editing")
    created_by: UUID | None = None
    updated_by: UUID | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ProductStatusCounts(BaseModel):
    """Counts behind the All / Active / Inactive tabs."""

    all: int = 0
    active: int = 0
    inactive: int = 0
    categories: list[str] = Field(
        default_factory=list,
        description="Every category in use, by name, whatever the filters",
    )
