"""Query parameters every report endpoint takes, and their shared parsing."""

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import Depends, Query

from app.common.pagination import PaginationParams
from app.common.report_periods import Comparison
from app.modules.statements.schemas import RangePreset, ReportPeriod

RangeParam = Annotated[
    RangePreset,
    Query(alias="range", description="Reporting period preset"),
]
DateFromParam = Annotated[
    date | None,
    Query(alias="dateFrom", description="Window start (range=custom only)"),
]
DateToParam = Annotated[
    date | None,
    Query(alias="dateTo", description="Window end (range=custom only)"),
]


def report_period(
    range_preset: RangeParam = RangePreset.THIS_YEAR,
    date_from: DateFromParam = None,
    date_to: DateToParam = None,
    comparison: Annotated[
        Comparison,
        Query(
            alias="compare",
            description="What to compare the period with, or none",
        ),
    ] = Comparison.PREVIOUS,
) -> ReportPeriod:
    """The days a report covers and is compared with."""
    return ReportPeriod.resolve(range_preset, date_from, date_to, comparison)


ReportPeriodParam = Annotated[ReportPeriod, Depends(report_period)]


def report_page(
    page: Annotated[int, Query(ge=1, le=1000, description="Page number")] = 1,
    per_page: Annotated[int, Query(ge=1, le=100, description="Items per page")] = 10,
    with_total: Annotated[
        bool,
        Query(
            alias="withTotal",
            description="Also compute total/total_pages (extra COUNT)",
        ),
    ] = False,
) -> PaginationParams:
    return PaginationParams(page=page, per_page=per_page, with_total=with_total)


PageParams = Annotated[PaginationParams, Depends(report_page)]
SearchParam = Annotated[
    str | None,
    Query(max_length=200, description="Substring match on a name or a reference"),
]
CustomerParam = Annotated[
    UUID | None, Query(alias="customerId", description="Only this customer")
]
VendorParam = Annotated[
    UUID | None, Query(alias="vendorId", description="Only this vendor")
]
