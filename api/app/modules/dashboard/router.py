"""The dashboard endpoint.

Anyone signed in may open it. Figures from the income statement and the
cashflow are only for those who may view those reports, and audited like them.
"""

from fastapi import APIRouter

from app.common.dependencies import DashboardServiceDep, ReportCurrency
from app.common.routing import CommitOnSuccessRoute
from app.modules.dashboard.schemas import DashboardResponse
from app.modules.reports.audit import ReportFigures
from app.modules.reports.params import ReportPeriodParam

router = APIRouter(route_class=CommitOnSuccessRoute)


@router.get(
    "",
    response_model=DashboardResponse,
    summary="Dashboard",
    description=(
        "Key figures with their change against the comparison period, what needs "
        "attention today, and how sales and purchases perform. `financials` is "
        "null unless the user is a manager or an administrator."
    ),
    responses={400: {"description": "Invalid period parameters"}},
)
def get_dashboard(
    currency: ReportCurrency,
    financials: ReportFigures,
    service: DashboardServiceDep,
    period: ReportPeriodParam,
) -> DashboardResponse:
    return service.get_dashboard(period, currency, financials=financials)
