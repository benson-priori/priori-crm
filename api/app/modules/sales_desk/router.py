"""Sales Desk dashboard, notification counts, reps and CSV exports.

Every figure of a response comes from one read-only snapshot. An export is
checked against the row limit, built in a temporary file that is always
removed, and audited; when the audit fails the file is not served.
"""

import logging
import os
import tempfile
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.common.currencies import CurrencyCode, require_configured
from app.common.dependencies import CurrentUser, DbSession, SalesDeskServiceDep
from app.common.export_limiter import run_export
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reporting_time import reporting_date
from app.common.routing import CommitOnSuccessRoute
from app.constants.enums import DashboardPeriod, DealTab
from app.lib.config import settings
from app.modules.deals.router import DealFilters
from app.modules.members.schemas import PersonResponse
from app.modules.members.service import organisation_members
from app.modules.sales_desk.audit import audit_sales_desk_export
from app.modules.sales_desk.schemas import (
    RecentUpdate,
    SalesDeskDashboardResponse,
    SalesDeskNotificationsResponse,
)
from app.modules.sales_desk.service import (
    PIPELINE_EXPORT_COLUMNS,
    write_csv_rows,
)

logger = logging.getLogger(__name__)

router = APIRouter(route_class=CommitOnSuccessRoute)

_CSV_MEDIA_TYPE = "text/csv"

OwnerParam = Annotated[
    UUID | None, Query(alias="ownerId", description="One sales rep's deals")
]


def dashboard_options(
    _user: CurrentUser,
    currency: Annotated[
        CurrencyCode | None,
        Query(description="One currency; defaults to the organisation's"),
    ] = None,
    period: DashboardPeriod = DashboardPeriod.QUARTER,
    owner_id: OwnerParam = None,
    company_id: Annotated[UUID | None, Query(alias="companyId")] = None,
) -> dict[str, Any]:
    return {
        "currency": require_configured(currency) if currency else None,
        "period": period,
        "owner_id": owner_id,
        "company_id": company_id,
    }


DashboardOptions = Annotated[dict[str, Any], Depends(dashboard_options)]


@router.get(
    "/reps",
    response_model=list[PersonResponse],
    summary="List who deals and companies can be assigned to",
    description="Every member of the organisation, by name. Open to every member.",
)
def list_reps(db: DbSession, _user: CurrentUser) -> list[PersonResponse]:
    return [PersonResponse.of(user) for user in organisation_members(db)]


def _temporary_csv_path() -> str:
    fd, path = tempfile.mkstemp(prefix="sales-desk-export-", suffix=".csv")
    os.close(fd)
    return path


def _remove_export(path: str) -> None:
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        logger.warning(
            "Failed to remove sales desk export",
            exc_info=True,
            extra={"path": path},
        )


def _file_response(path: str, filename: str) -> FileResponse:
    return FileResponse(
        path,
        media_type=_CSV_MEDIA_TYPE,
        filename=filename,
        background=BackgroundTask(_remove_export, path),
    )


@router.get(
    "/dashboard",
    response_model=SalesDeskDashboardResponse,
    summary="Sales Desk dashboard",
    description=(
        "Pipeline, results, reps and activity of the deals in one currency. Deals "
        "in other currencies are left out and counted. Quarters and years follow "
        "the financial year."
    ),
)
def get_dashboard(
    service: SalesDeskServiceDep, options: DashboardOptions
) -> SalesDeskDashboardResponse:
    return service.get_dashboard(**options)


@router.get(
    "/activities",
    response_model=PaginatedResponse[RecentUpdate],
    summary="List what happened on a company's deals",
    description="Across all its deals and currencies, the latest first.",
)
def list_activities(
    service: SalesDeskServiceDep,
    company_id: Annotated[UUID, Query(alias="companyId")],
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
    with_total: Annotated[
        bool, Query(alias="withTotal", description="Include the total count")
    ] = False,
) -> PaginatedResponse[RecentUpdate]:
    return service.list_updates(
        PaginationParams(page=page, per_page=per_page, with_total=with_total),
        company_id,
    )


@router.get(
    "/notifications",
    response_model=SalesDeskNotificationsResponse,
    summary="Counts for the bell and the sidebar badges",
)
def get_notifications(
    service: SalesDeskServiceDep, owner_id: OwnerParam = None
) -> SalesDeskNotificationsResponse:
    return service.get_notifications(owner_id)


@router.get(
    "/exports/pipeline",
    summary="Export the pipeline deal list to CSV",
    description=(
        "The pipeline list as CSV: the same filters, deals and order as "
        "`GET /deals`. Amounts are in each deal's own currency."
    ),
    response_class=FileResponse,
    dependencies=[Depends(audit_sales_desk_export, scope="function")],
    responses={
        200: {"description": "CSV download"},
        400: {"description": "Export exceeds the row limit"},
        503: {"description": "Export capacity exhausted; retry shortly"},
    },
)
async def export_pipeline(
    service: SalesDeskServiceDep,
    request: Request,
    filters: DealFilters,
    tab: DealTab = DealTab.ALL,
) -> FileResponse:
    path = _temporary_csv_path()

    def build_export() -> int:
        preflight_count = service.count_pipeline_export_rows(filters, tab)
        service.validate_export_size(preflight_count, "Pipeline")
        actual_count = 0

        def counted_rows():
            nonlocal actual_count
            yield PIPELINE_EXPORT_COLUMNS
            for row in service.iter_pipeline_export_rows(
                filters, tab, batch_size=settings.BATCH_SIZE
            ):
                actual_count += 1
                service.validate_export_size(actual_count, "Pipeline")
                yield row

        write_csv_rows(counted_rows(), path)
        return actual_count

    try:
        actual_count = await run_export(build_export)
    except BaseException:
        _remove_export(path)
        raise

    request.state.sales_desk_export_metrics = {"exported_data_row_count": actual_count}
    request.state.sales_desk_export_path = path
    return _file_response(path, f"pipeline-export-{reporting_date()}.csv")


@router.get(
    "/exports/dashboard",
    summary="Export the dashboard to CSV",
    description="The same figures and filters as `GET /sales-desk/dashboard`.",
    response_class=FileResponse,
    dependencies=[Depends(audit_sales_desk_export, scope="function")],
    responses={
        200: {"description": "CSV download"},
        400: {"description": "Export exceeds the row limit"},
        503: {"description": "Export capacity exhausted; retry shortly"},
    },
)
async def export_dashboard(
    service: SalesDeskServiceDep,
    request: Request,
    options: DashboardOptions,
) -> FileResponse:
    path = _temporary_csv_path()

    def build_export() -> int:
        rows = service.dashboard_export_rows(**options)
        service.validate_export_size(len(rows), "Dashboard")
        return write_csv_rows(rows, path)

    try:
        actual_count = await run_export(build_export)
    except BaseException:
        _remove_export(path)
        raise

    request.state.sales_desk_export_metrics = {"exported_data_row_count": actual_count}
    request.state.sales_desk_export_path = path
    return _file_response(path, f"dashboard-export-{reporting_date()}.csv")
