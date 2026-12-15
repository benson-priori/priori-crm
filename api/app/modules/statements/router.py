"""Income statement and cashflow endpoints.

Restricted to managers and administrators, and audited, like every report.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse

from app.common.dependencies import DbSession, ReportCurrency, StatementsServiceDep
from app.common.pagination import PaginatedResponse
from app.common.report_document import ReportFormat
from app.common.routing import CommitOnSuccessRoute
from app.modules.reports.audit import authorize_and_audit_report_access
from app.modules.reports.documents import cashflow, income_statement
from app.modules.reports.exports import send_report
from app.modules.reports.params import PageParams, ReportPeriodParam, SearchParam
from app.modules.statements.schemas import (
    CashflowCounts,
    CashflowEntry,
    CashflowResponse,
    IncomeSection,
    IncomeStatementResponse,
    IncomeStatementTransaction,
    StatementOverviewResponse,
)

router = APIRouter(
    route_class=CommitOnSuccessRoute,
    dependencies=[Depends(authorize_and_audit_report_access, scope="function")],
    responses={400: {"description": "Invalid period parameters"}},
)


@router.get(
    "/overview",
    response_model=StatementOverviewResponse,
    summary="Financial overview",
    description=(
        "Revenue, expenses, net profit and margin of the income statement: "
        "accrual, excluding VAT."
    ),
)
def get_overview(
    currency: ReportCurrency,
    service: StatementsServiceDep,
    period: ReportPeriodParam,
) -> StatementOverviewResponse:
    return service.get_overview(period, currency)


# Income statement


@router.get(
    "/income-statement",
    response_model=IncomeStatementResponse,
    summary="Income statement",
    description=(
        "Revenue by item, cost of sales and operating expenses by category, gross "
        "and net profit with their margins. Accrual, after discounts, excluding "
        "VAT. Each section's total equals the sum of its lines."
    ),
)
def get_income_statement(
    currency: ReportCurrency,
    service: StatementsServiceDep,
    period: ReportPeriodParam,
) -> IncomeStatementResponse:
    return service.get_income_statement(period, currency)


@router.get(
    "/income-statement/transactions",
    response_model=PaginatedResponse[IncomeStatementTransaction],
    summary="Documents behind the income statement",
    description="What each invoice and expense adds to each line, newest first.",
)
def list_income_transactions(
    currency: ReportCurrency,
    service: StatementsServiceDep,
    period: ReportPeriodParam,
    params: PageParams,
    section: Annotated[
        IncomeSection | None, Query(description="Only this section")
    ] = None,
    line: Annotated[
        str | None, Query(max_length=500, description="Only the line with this key")
    ] = None,
    search: SearchParam = None,
) -> PaginatedResponse[IncomeStatementTransaction]:
    return service.list_income_transactions(
        period, currency, params, section=section, line=line, search=search
    )


@router.get(
    "/income-statement/export",
    summary="Income statement as Excel",
    response_class=FileResponse,
)
async def export_income_statement(
    currency: ReportCurrency,
    service: StatementsServiceDep,
    period: ReportPeriodParam,
    request: Request,
    db: DbSession,
) -> FileResponse:
    return await send_report(
        request,
        db,
        ReportFormat.EXCEL,
        period,
        currency,
        lambda asked: income_statement(service, asked),
    )


@router.get(
    "/income-statement/pdf",
    summary="Income statement as PDF",
    response_class=FileResponse,
)
async def print_income_statement(
    currency: ReportCurrency,
    service: StatementsServiceDep,
    period: ReportPeriodParam,
    request: Request,
    db: DbSession,
) -> FileResponse:
    return await send_report(
        request,
        db,
        ReportFormat.PDF,
        period,
        currency,
        lambda asked: income_statement(service, asked),
    )


# Cashflow


@router.get(
    "/cashflow",
    response_model=CashflowResponse,
    summary="Cashflow",
    description=(
        "Opening cash, cash in by customer, cash out by expense category, and "
        "closing cash. Cash basis: every payment recorded in the period, on its "
        "own date."
    ),
)
def get_cashflow(
    currency: ReportCurrency,
    service: StatementsServiceDep,
    period: ReportPeriodParam,
) -> CashflowResponse:
    return service.get_cashflow(period, currency)


@router.get(
    "/cashflow/transactions",
    response_model=PaginatedResponse[CashflowEntry],
    summary="Payments behind the cashflow",
    description="Payments received (positive) and paid (negative), newest first.",
)
def list_cash_transactions(
    currency: ReportCurrency,
    service: StatementsServiceDep,
    period: ReportPeriodParam,
    params: PageParams,
    direction: Annotated[
        Literal["in", "out"] | None, Query(description="Received or paid only")
    ] = None,
    group: Annotated[
        str | None, Query(max_length=100, description="Only the line with this key")
    ] = None,
    search: SearchParam = None,
) -> PaginatedResponse[CashflowEntry]:
    return service.list_cash_transactions(
        period, currency, params, direction=direction, group=group, search=search
    )


@router.get(
    "/cashflow/counts",
    response_model=CashflowCounts,
    summary="Cashflow filter-tab counts",
)
def get_cashflow_counts(
    currency: ReportCurrency,
    service: StatementsServiceDep,
    period: ReportPeriodParam,
    group: Annotated[
        str | None, Query(max_length=100, description="Only the line with this key")
    ] = None,
    search: SearchParam = None,
) -> CashflowCounts:
    return service.get_cashflow_counts(period, currency, group=group, search=search)


@router.get(
    "/cashflow/export", summary="Cashflow as Excel", response_class=FileResponse
)
async def export_cashflow(
    currency: ReportCurrency,
    service: StatementsServiceDep,
    period: ReportPeriodParam,
    request: Request,
    db: DbSession,
) -> FileResponse:
    return await send_report(
        request,
        db,
        ReportFormat.EXCEL,
        period,
        currency,
        lambda asked: cashflow(service, asked),
    )


@router.get("/cashflow/pdf", summary="Cashflow as PDF", response_class=FileResponse)
async def print_cashflow(
    currency: ReportCurrency,
    service: StatementsServiceDep,
    period: ReportPeriodParam,
    request: Request,
    db: DbSession,
) -> FileResponse:
    return await send_report(
        request,
        db,
        ReportFormat.PDF,
        period,
        currency,
        lambda asked: cashflow(service, asked),
    )
