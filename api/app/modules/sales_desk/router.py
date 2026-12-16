"""Sales Desk analytics API endpoints (issue #45).

Read-only aggregates backing the Sales Desk dashboard (Dashboard.svg), the
notification bell / sidebar badges and the two CSV exports. Every endpoint resolves its service through
``SalesDeskServiceDep``, which (on PostgreSQL) opens ONE read-only
REPEATABLE READ transaction — mirroring the reports module — so each
response is internally consistent under a single snapshot.

Export safety (mirrors the reports export endpoints):
- exact preflight row-count limit, re-checked while streaming;
- generation runs off-thread under the export concurrency cap
  (``common/export_limiter``);
- temp-file-backed FileResponse with background cleanup, and explicit
  cleanup on EVERY failure path;
- append-only, fail-closed, same-session access auditing
  (``modules/sales_desk/audit.py``).
"""

import logging
import os
import tempfile
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.common.currencies import CurrencyCode, require_configured
from app.common.dependencies import CurrentUser, DbSession, SalesDeskServiceDep
from app.common.export_limiter import run_export
from app.common.reporting_time import reporting_date
from app.common.routing import CommitOnSuccessRoute
from app.constants.enums import DealTab
from app.lib.config import settings
from app.modules.deals.router import DealFilters
from app.modules.members.schemas import PersonResponse
from app.modules.members.service import organisation_members
from app.modules.sales_desk.audit import audit_sales_desk_export
from app.modules.sales_desk.schemas import (
    SalesDeskDashboardResponse,
    SalesDeskNotificationsResponse,
)
from app.modules.sales_desk.service import (
    DESK_CURRENCY,
    PIPELINE_EXPORT_COLUMNS,
    write_csv_rows,
)

logger = logging.getLogger(__name__)

router = APIRouter(route_class=CommitOnSuccessRoute)

_CSV_MEDIA_TYPE = "text/csv"

OwnerParam = Annotated[
    UUID | None,
    Query(alias="owner", description="Filter to one sales rep (deal/company owner)"),
]


def desk_currency(
    _user: CurrentUser,
    currency: Annotated[
        CurrencyCode,
        Query(
            description=(
                "Reporting currency: every monetary value in the response is "
                "converted into it server-side (#57)"
            )
        ),
    ] = DESK_CURRENCY,
) -> str:
    """The currency to show the desk in: any the organisation has set up."""
    return require_configured(currency)


@router.get(
    "/reps",
    response_model=list[PersonResponse],
    summary="List who deals and companies can be assigned to",
    description="Every member of the organisation, by name. Open to every member.",
)
def list_reps(db: DbSession) -> list[PersonResponse]:
    return [PersonResponse.of(user) for user in organisation_members(db)]


DeskCurrency = Annotated[str, Depends(desk_currency)]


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
    summary="Sales Desk dashboard aggregates",
    description=(
        "Everything the Sales Desk dashboard renders, computed server-side "
        "under one read snapshot: the four KPI cards (weighted pipeline, "
        "total ARR pipeline, won/lost this period — current org-local "
        "quarter), the rolling 12-month bookings chart (real close dates, "
        "org-local month boundaries), the active pipeline by stage (open "
        "stages only; parked deals excluded), the close-reason bars "
        "(all-time lost-deal counts per enumerated reason, #57), each rep's "
        "won value against their quarterly target (owner settings), and the "
        "most recently added companies. All values are expressed in the "
        "requested reporting currency (USD by default)."
    ),
    responses={200: {"description": "Dashboard payload"}},
)
def get_dashboard(
    service: SalesDeskServiceDep,
    currency: DeskCurrency,
    owner: OwnerParam = None,
) -> SalesDeskDashboardResponse:
    return service.get_dashboard(owner, currency)


@router.get(
    "/notifications",
    response_model=SalesDeskNotificationsResponse,
    summary="Notification bell + sidebar badge counts",
    description=(
        "The bell badge total and the grouped counts feeding the sidebar "
        "badges: companies with unsynced billing profiles, due future-"
        "pipeline items (due nurture prospects + due parked deals), items "
        "due within the next 14 days, and open deals idle for more than 14 "
        "days. The total always equals the sum of the four groups — the "
        "single source of truth for the shared-chrome badges."
    ),
    responses={200: {"description": "Notification counts"}},
)
def get_notifications(
    service: SalesDeskServiceDep,
    owner: OwnerParam = None,
) -> SalesDeskNotificationsResponse:
    return service.get_notifications(owner)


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
    summary="Export the dashboard aggregates to CSV",
    description=(
        "Download the dashboard payload (KPIs, 12-month bookings, pipeline "
        "by stage, rep vs. quota, recently added companies) as a sectioned "
        "CSV, honouring the owner filter. Computed under one read snapshot."
    ),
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
    owner: OwnerParam = None,
) -> FileResponse:
    path = _temporary_csv_path()

    def build_export() -> int:
        rows = service.dashboard_export_rows(owner)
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
