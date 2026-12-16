"""What the customer and vendor statement endpoints have in common."""

from datetime import date
from typing import Annotated

from fastapi import Query

from app.common.statement import StatementRange

# The period of a statement, shared by the statement and its two exports.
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
