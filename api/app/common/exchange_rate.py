"""The exchange rate a document in a foreign currency can carry.

VAT is declared in Kenyan shillings, whatever currency a document is in. The
rate is how many shillings one unit of the document's currency was worth on
its date. It converts the document for the VAT report only: no amount on the
document, and no other report, is ever converted.
"""

from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field
from sqlalchemy import CheckConstraint, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from app.common.exceptions import BadRequestException
from app.constants.enums import TAX_CURRENCY

#: Shillings for one unit of the document's currency, e.g. 129.25 for USD.
ExchangeRate = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=6)]


class HasExchangeRate:
    """The column, for invoices and expenses."""

    exchange_rate: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 6),
        nullable=True,
        comment="Shillings per unit of the document currency, for the VAT report",
    )


def exchange_rate_check(table: str) -> CheckConstraint:
    """A rate is positive, and only for a document not already in shillings."""
    return CheckConstraint(
        "exchange_rate IS NULL OR "
        f"(exchange_rate > 0 AND currency <> '{TAX_CURRENCY.value}')",
        name=f"ck_{table}_exchange_rate",
    )


class ExchangeRateUpdate(BaseModel):
    """Set the rate of a document, or clear it with null."""

    exchange_rate: ExchangeRate | None = Field(
        ...,
        alias="exchangeRate",
        description="Shillings per unit of the document's currency; null clears it",
    )

    model_config = {"populate_by_name": True}


def checked_exchange_rate(currency: str, rate: Decimal | None) -> Decimal | None:
    """``rate``, refused for a document that is already in shillings."""
    if rate is not None and currency == TAX_CURRENCY:
        raise BadRequestException(
            detail=f"A document in {TAX_CURRENCY.value} has no exchange rate.",
            field="exchange_rate",
        )
    return rate
