"""Reports API endpoints: sales, purchases, VAT and the aged balances.

Restricted to managers and administrators, and audited. The period reports take
the period and comparison of ``params.py``, as the statements do. The aged
balances are point-in-time and take no period.
"""

from functools import partial
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse

from app.common.dependencies import DbSession, ReportCurrency, ReportsServiceDep
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.report_document import ReportFormat
from app.common.reporting_time import reporting_date
from app.common.routing import CommitOnSuccessRoute
from app.lib.config import settings
from app.modules.reports.audit import authorize_and_audit_report_access
from app.modules.reports.documents import purchases_report, sales_report, vat_report
from app.modules.reports.exports import send_report
from app.modules.reports.params import (
    CustomerParam,
    PageParams,
    ReportPeriodParam,
    SearchParam,
    VendorParam,
)
from app.modules.reports.schemas import (
    AgedPayablesDetailResponse,
    AgedPayablesSummaryResponse,
    AgedReceivablesDetailResponse,
    AgedReceivablesSummaryResponse,
    PurchaseOrderEntry,
    PurchasesLedgerEntry,
    PurchasesReportSummaryResponse,
    PurchasesStatusCounts,
    SalesLedgerEntry,
    SalesReportSummaryResponse,
    SalesStatusCounts,
    TaxReportResponse,
    TaxTransaction,
)

router = APIRouter(
    route_class=CommitOnSuccessRoute,
    dependencies=[Depends(authorize_and_audit_report_access, scope="function")],
)

PageParam = Annotated[int, Query(ge=1, le=1000, description="Page number")]
PerPageParam = Annotated[int, Query(ge=1, le=100, description="Items per page")]
#: The statuses a report shows: drafts and cancelled documents are left out.
InvoiceStatusParam = Annotated[
    Literal["sent", "partial", "paid", "overdue"] | None,
    Query(alias="status", description="Only invoices with this status"),
]
ExpenseStatusParam = Annotated[
    Literal["pending", "partial", "paid", "overdue"] | None,
    Query(alias="status", description="Only expenses with this status"),
]


# Sales Report


@router.get(
    "/sales",
    response_model=SalesReportSummaryResponse,
    summary="Sales report summary",
    description=(
        "Sales, collections and balances, by customer and by item, with a chart. "
        "Sales count by invoice date, collections by payment date. Outstanding and "
        "overdue cover every invoice dated up to the period end."
    ),
)
def get_sales_summary(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    period: ReportPeriodParam,
    customer_id: CustomerParam = None,
) -> SalesReportSummaryResponse:
    return service.get_sales_summary(period, currency, customer_id=customer_id)


@router.get(
    "/sales/ledger",
    response_model=PaginatedResponse[SalesLedgerEntry],
    summary="Sales by invoice",
    description="The invoices of the period as they stood at its end, newest first.",
)
def list_sales_ledger(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    period: ReportPeriodParam,
    params: PageParams,
    status: InvoiceStatusParam = None,
    search: SearchParam = None,
    customer_id: CustomerParam = None,
) -> PaginatedResponse[SalesLedgerEntry]:
    return service.list_sales_ledger(
        period,
        currency,
        params,
        status=status,
        search=search,
        customer_id=customer_id,
    )


@router.get(
    "/sales/counts",
    response_model=SalesStatusCounts,
    summary="Sales status filter-tab counts",
)
def get_sales_counts(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    period: ReportPeriodParam,
    search: SearchParam = None,
    customer_id: CustomerParam = None,
) -> SalesStatusCounts:
    return service.get_sales_status_counts(
        period, currency, search=search, customer_id=customer_id
    )


@router.get(
    "/sales/export", summary="Sales report as Excel", response_class=FileResponse
)
async def export_sales(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    period: ReportPeriodParam,
    request: Request,
    db: DbSession,
    customer_id: CustomerParam = None,
) -> FileResponse:
    return await send_report(
        request,
        db,
        ReportFormat.EXCEL,
        period,
        currency,
        partial(sales_report, service, customer_id=customer_id),
    )


@router.get("/sales/pdf", summary="Sales report as PDF", response_class=FileResponse)
async def print_sales(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    period: ReportPeriodParam,
    request: Request,
    db: DbSession,
    customer_id: CustomerParam = None,
) -> FileResponse:
    return await send_report(
        request,
        db,
        ReportFormat.PDF,
        period,
        currency,
        partial(sales_report, service, customer_id=customer_id),
    )


# Purchases Report


@router.get(
    "/purchases",
    response_model=PurchasesReportSummaryResponse,
    summary="Purchases report summary",
    description=(
        "Expenses, payments and balances, by vendor and by category, with a chart. "
        "Purchase orders are commitments and never part of the expense figures."
    ),
)
def get_purchases_summary(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    period: ReportPeriodParam,
    vendor_id: VendorParam = None,
) -> PurchasesReportSummaryResponse:
    return service.get_purchases_summary(period, currency, vendor_id=vendor_id)


@router.get(
    "/purchases/ledger",
    response_model=PaginatedResponse[PurchasesLedgerEntry],
    summary="Purchases by expense",
    description="The expenses of the period as they stood at its end, newest first.",
)
def list_purchases_ledger(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    period: ReportPeriodParam,
    params: PageParams,
    status: ExpenseStatusParam = None,
    search: SearchParam = None,
    vendor_id: VendorParam = None,
) -> PaginatedResponse[PurchasesLedgerEntry]:
    return service.list_purchases_ledger(
        period, currency, params, status=status, search=search, vendor_id=vendor_id
    )


@router.get(
    "/purchases/counts",
    response_model=PurchasesStatusCounts,
    summary="Expense status filter-tab counts",
)
def get_purchases_counts(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    period: ReportPeriodParam,
    search: SearchParam = None,
    vendor_id: VendorParam = None,
) -> PurchasesStatusCounts:
    return service.get_purchases_status_counts(
        period, currency, search=search, vendor_id=vendor_id
    )


@router.get(
    "/purchases/orders",
    response_model=PaginatedResponse[PurchaseOrderEntry],
    summary="Purchase order commitments",
    description=(
        "Orders placed in the period, with what is billed on each so far. Every "
        "order except drafts and cancelled ones."
    ),
)
def list_purchase_orders(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    period: ReportPeriodParam,
    params: PageParams,
    search: SearchParam = None,
    vendor_id: VendorParam = None,
) -> PaginatedResponse[PurchaseOrderEntry]:
    return service.list_purchase_orders(
        period, currency, params, search=search, vendor_id=vendor_id
    )


@router.get(
    "/purchases/export",
    summary="Purchases report as Excel",
    response_class=FileResponse,
)
async def export_purchases(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    period: ReportPeriodParam,
    request: Request,
    db: DbSession,
    vendor_id: VendorParam = None,
) -> FileResponse:
    return await send_report(
        request,
        db,
        ReportFormat.EXCEL,
        period,
        currency,
        partial(purchases_report, service, vendor_id=vendor_id),
    )


@router.get(
    "/purchases/pdf", summary="Purchases report as PDF", response_class=FileResponse
)
async def print_purchases(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    period: ReportPeriodParam,
    request: Request,
    db: DbSession,
    vendor_id: VendorParam = None,
) -> FileResponse:
    return await send_report(
        request,
        db,
        ReportFormat.PDF,
        period,
        currency,
        partial(purchases_report, service, vendor_id=vendor_id),
    )


# Tax Report


@router.get(
    "/taxes",
    response_model=TaxReportResponse,
    summary="VAT report (estimate)",
    description=(
        "Output VAT less input VAT by type, as an estimate before eTIMS and customs "
        "matching. In KES it covers every document: foreign ones are converted at "
        "their own exchange rate or, without one, at the organisation's rate, and "
        "counted as estimated. In another currency it covers only that currency."
    ),
)
def get_tax_report(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    period: ReportPeriodParam,
) -> TaxReportResponse:
    return service.get_tax_report(period, currency)


@router.get(
    "/taxes/transactions",
    response_model=PaginatedResponse[TaxTransaction],
    summary="Documents behind the VAT report",
)
def list_tax_transactions(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    period: ReportPeriodParam,
    params: PageParams,
    source: Annotated[
        Literal["invoice", "expense"] | None,
        Query(description="Only sales or only purchases"),
    ] = None,
    estimated_only: Annotated[
        bool,
        Query(
            alias="estimatedOnly",
            description="Only documents converted without a rate of their own",
        ),
    ] = False,
) -> PaginatedResponse[TaxTransaction]:
    return service.list_tax_transactions(
        period, currency, params, source=source, estimated_only=estimated_only
    )


@router.get("/taxes/export", summary="VAT report as Excel", response_class=FileResponse)
async def export_taxes(
    currency: ReportCurrency,
    service: ReportsServiceDep,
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
        partial(vat_report, service),
        max_rows=settings.TAX_REPORT_EXPORT_MAX_ROWS,
    )


@router.get("/taxes/pdf", summary="VAT report as PDF", response_class=FileResponse)
async def print_taxes(
    currency: ReportCurrency,
    service: ReportsServiceDep,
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
        partial(vat_report, service),
    )


# Aged Receivables


@router.get(
    "/aged-receivables",
    response_model=AgedReceivablesSummaryResponse,
    summary="Aged receivables summary",
    description=(
        "Outstanding invoice balances grouped by customer and aging bucket "
        "(Current, 1-30, 31-60, 61-90, 90+ days overdue). Point-in-time: "
        "no date range filter. Includes only SENT, PARTIAL, OVERDUE invoices "
        "with balance_due > 0."
    ),
)
def get_aged_receivables(
    currency: ReportCurrency,
    service: ReportsServiceDep,
) -> AgedReceivablesSummaryResponse:
    as_of_date = reporting_date()
    return service.get_aged_receivables(str(currency), as_of_date)


@router.get(
    "/aged-receivables/detail",
    response_model=AgedReceivablesDetailResponse,
    summary="Aged receivables invoice-level detail",
    description=(
        "Individual outstanding invoice rows with aging bucket and days overdue. "
        "Ordered oldest-due first. Paginated with sentinel pattern (no COUNT)."
    ),
)
def list_aged_receivables_detail(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    page: PageParam = 1,
    per_page: PerPageParam = 25,
) -> AgedReceivablesDetailResponse:
    as_of_date = reporting_date()
    params = PaginationParams(page=page, per_page=per_page, with_total=False)
    return service.list_aged_receivables_detail(str(currency), as_of_date, params)


# Aged Payables


@router.get(
    "/aged-payables",
    response_model=AgedPayablesSummaryResponse,
    summary="Aged payables summary",
    description=(
        "Outstanding payable balances grouped by vendor and aging bucket. "
        "Expenses: bucketed by due_date. "
        "Point-in-time: no date range filter."
    ),
)
def get_aged_payables(
    currency: ReportCurrency,
    service: ReportsServiceDep,
) -> AgedPayablesSummaryResponse:
    as_of_date = reporting_date()
    return service.get_aged_payables(str(currency), as_of_date)


@router.get(
    "/aged-payables/detail",
    response_model=AgedPayablesDetailResponse,
    summary="Aged payables detail",
    description="Individual outstanding expense rows with bucket and days overdue.",
)
def list_aged_payables_detail(
    currency: ReportCurrency,
    service: ReportsServiceDep,
    page: PageParam = 1,
    per_page: PerPageParam = 25,
) -> AgedPayablesDetailResponse:
    as_of_date = reporting_date()
    params = PaginationParams(page=page, per_page=per_page, with_total=False)
    return service.list_aged_payables_detail(str(currency), as_of_date, params)
