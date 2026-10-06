"""Pydantic schemas for the Products module API.

Requests and responses use the same words (``name``, ``description``,
``usd_per_seat_month``); a request may spell the price ``usdPerSeatMonth``.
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

from app.common.validators import empty_str_to_none
from app.constants.enums import ProductStatus
from app.modules.products.models import (
    DESCRIPTION_MAX_LENGTH,
    MAX_PRODUCTS,
    NAME_MAX_LENGTH,
)

#: Digits of ``products.usd_per_seat_month`` (``numeric(12, 2)``).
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


def _to_cents(value: Decimal) -> Decimal:
    return value.quantize(_CENTS)


# Requests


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
    usd_per_seat_month: Decimal = Field(
        ...,
        gt=0,
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=2,
        alias="usdPerSeatMonth",
        description="List price per seat per month in US dollars",
    )

    @field_validator("name", mode="before")
    @classmethod
    def _strip_name(cls, value: Any) -> Any:
        return _clean_name(value)

    @field_validator("description", mode="before")
    @classmethod
    def _strip_description(cls, value: Any) -> Any:
        return _clean_description(value)

    @field_validator("usd_per_seat_month")
    @classmethod
    def _round_price(cls, value: Decimal) -> Decimal:
        return _to_cents(value)

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {
            "example": {
                "name": "Microsoft 365 Business Premium",
                "description": "Email, Office apps and device security",
                "usdPerSeatMonth": "22.00",
            }
        },
    }


class ProductUpdate(BaseModel):
    """Partial update: only the fields sent are changed.

    An omitted field is left alone; ``description`` may be cleared with
    ``null`` or ``""``. ``name`` and ``usdPerSeatMonth`` are required values,
    so sending them as ``null`` is refused.
    """

    name: str | None = Field(None, min_length=1, max_length=NAME_MAX_LENGTH)
    description: str | None = Field(None, max_length=DESCRIPTION_MAX_LENGTH)
    usd_per_seat_month: Decimal | None = Field(
        None,
        gt=0,
        max_digits=PRICE_MAX_DIGITS,
        decimal_places=2,
        alias="usdPerSeatMonth",
    )

    @field_validator("name", mode="before")
    @classmethod
    def _strip_name(cls, value: Any) -> Any:
        return _clean_name(value)

    @field_validator("description", mode="before")
    @classmethod
    def _strip_description(cls, value: Any) -> Any:
        return _clean_description(value)

    @field_validator("usd_per_seat_month", mode="before")
    @classmethod
    def _price_is_required(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("A product needs a price.")
        return value

    @field_validator("usd_per_seat_month")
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

    model_config = {"populate_by_name": True}


# Responses


class ProductResponse(BaseModel):
    """A product as the Products page and the pickers show it.

    The two derived prices are computed on the server (clients never compute
    money): the price per seat per year and the 10-seat ARR, both in US
    dollars at list.
    """

    id: UUID
    name: str
    description: str | None = None
    usd_per_seat_month: Decimal = Field(
        description="List price per seat per month in US dollars"
    )
    usd_per_seat_year: Decimal = Field(
        description="Monthly price x 12, in US dollars (derived)"
    )
    usd_ten_seat_arr: Decimal = Field(
        description="Monthly price x 12 x 10 seats, in US dollars (derived)"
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
