"""What the customer and vendor statement endpoints have in common."""

from datetime import date
from typing import Annotated

from fastapi import Query

from app.common.currencies import CurrencyCode
from app.common.statement import StatementRange

# What a statement covers, shared by the statement, its exports and its email.
PeriodStartParam = Annotated[
    date | None,
    Query(description="First day (default: 12 months before the last day)"),
]
PeriodEndParam = Annotated[date | None, Query(description="Last day (default: today)")]
StatementRangeParam = Annotated[
    StatementRange | None,
    Query(
        alias="range",
        description="Period preset, instead of dates (custom = the two dates)",
    ),
]
StatementCurrencyParam = Annotated[
    CurrencyCode | None,
    Query(description="Only the account in this currency (default: every currency)"),
]
