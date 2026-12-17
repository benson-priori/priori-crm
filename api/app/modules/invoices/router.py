"""Invoice API endpoints with comprehensive documentation."""

import logging
from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse

from app.common.dependencies import (
    DbSession,
    InvoiceServiceDep,
    require_privileged,
    verify_internal_secret,
)
from app.common.document_email import DocumentEmailDraft
from app.common.document_filters import STATUSES_HELP, CurrencyFilter
from app.common.downloads import pdf_download
from app.common.exchange_rate import ExchangeRateUpdate
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reporting_time import reporting_date
from app.common.routing import CommitOnSuccessRoute
from app.common.voiding import PaymentState, PaymentVoid
from app.constants.enums import InvoiceStatus, ModuleKey, PaymentMethod
from app.modules.invoices.schemas import (
    CustomerPayment,
    InvoiceCalculationResponse,
    InvoiceCreate,
    InvoiceDuplicateResponse,
    InvoiceFilterParams,
    InvoiceLineItemCreate,
    InvoiceMarkSentRequest,
    InvoiceResponse,
    InvoiceSendRequest,
    InvoiceSendResponse,
    InvoiceStatisticsResponse,
    InvoiceStatusCounts,
    InvoiceSummary,
    InvoiceTotals,
    InvoiceUpdate,
    PaymentCreate,
    PaymentFilterParams,
    PaymentResponse,
    PaymentTotal,
)
from app.modules.invoices.service import InvoiceService

logger = logging.getLogger(__name__)

router = APIRouter(route_class=CommitOnSuccessRoute)


# CREATE


@router.post(
    "",
    response_model=InvoiceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new invoice",
    description="Create a new invoice with line items and automatic calculations.",
    responses={
        201: {"description": "Invoice created successfully"},
        400: {"description": "Invalid request data or customer inactive"},
        404: {"description": "Customer not found"},
        409: {"description": "Invoice number conflict (retried automatically)"},
    },
)
def create_invoice(
    body: InvoiceCreate,
    service: InvoiceServiceDep,
) -> InvoiceResponse:
    """
    Create a new invoice.
    """
    invoice = service.create(body, user_id=service.actor_id)
    return InvoiceResponse.model_validate(invoice)


# READ


def invoice_filters(
    statuses: Annotated[
        list[InvoiceStatus] | None, Query(description=STATUSES_HELP)
    ] = None,
    status: Annotated[
        InvoiceStatus | None, Query(description="Filter by status")
    ] = None,
    currency: CurrencyFilter = None,
    customer_id: Annotated[
        UUID | None, Query(alias="customerId", description="Filter by customer ID")
    ] = None,
    date_from: Annotated[
        date | None, Query(alias="dateFrom", description="Dated on or after this")
    ] = None,
    date_to: Annotated[
        date | None, Query(alias="dateTo", description="Dated on or before this")
    ] = None,
    due_date_from: Annotated[
        date | None, Query(alias="dueDateFrom", description="Due on or after this")
    ] = None,
    due_date_to: Annotated[
        date | None, Query(alias="dueDateTo", description="Due on or before this")
    ] = None,
    search: Annotated[
        str | None,
        Query(max_length=100, description="Search number, reference, or customer name"),
    ] = None,
) -> InvoiceFilterParams:
    """What the invoice list and its export are narrowed by."""
    return InvoiceFilterParams(
        status=status,
        statuses=statuses,
        currency=currency,
        customer_id=customer_id,
        date_from=date_from,
        date_to=date_to,
        due_date_from=due_date_from,
        due_date_to=due_date_to,
        search=search,
    )


InvoiceFilters = Annotated[InvoiceFilterParams, Depends(invoice_filters)]


@router.get(
    "",
    response_model=PaginatedResponse[InvoiceSummary],
    summary="List invoices",
    description="Get paginated list of invoices with filtering and search.",
    responses={
        200: {"description": "List of invoices"},
        400: {"description": "Invalid query parameters"},
    },
)
def list_invoices(
    service: InvoiceServiceDep,
    filters: InvoiceFilters,
    page: Annotated[int, Query(ge=1, description="Page number (1-indexed)")] = 1,
    per_page: Annotated[int, Query(ge=1, le=100, description="Items per page")] = 10,
    with_total: Annotated[
        bool,
        Query(
            alias="withTotal",
            description="Include total/total_pages (runs a COUNT(*); off by default)",
        ),
    ] = False,
    as_of: Annotated[
        date | None,
        Query(
            alias="asOf",
            description=(
                "Work out status and balance on this date, counting only "
                "payments received by then (default: today)"
            ),
        ),
    ] = None,
) -> PaginatedResponse[InvoiceSummary]:
    """
    List invoices with pagination and filtering.
    """
    params = PaginationParams(page=page, per_page=per_page, with_total=with_total)
    filters.as_of = as_of
    return service.list_invoices(params, filters)


@router.get(
    "/counts",
    response_model=InvoiceStatusCounts,
    summary="Get invoice status counts",
    description="Get count of invoices grouped by status for dashboard displays.",
    responses={
        200: {"description": "Invoice counts by status"},
    },
)
def get_invoice_counts(
    service: InvoiceServiceDep,
    currency: CurrencyFilter = None,
    customer_id: Annotated[
        UUID | None,
        Query(description="Filter by customer ID", alias="customerId"),
    ] = None,
    as_of: Annotated[
        date | None,
        Query(
            alias="asOf",
            description=(
                "Work out status and balance on this date, counting only "
                "payments received by then (default: today)"
            ),
        ),
    ] = None,
) -> InvoiceStatusCounts:
    """
    Get invoice counts grouped by status.
    """
    return service.get_status_counts(customer_id, as_of, currency)


@router.get(
    "/totals",
    summary="Get invoice totals",
    description=(
        "What is owed, overdue, in credit and still a draft, for each currency on its own. Amounts in different currencies "
        "are never added together."
    ),
)
def get_invoice_totals(
    service: InvoiceServiceDep,
    currency: CurrencyFilter = None,
    customer_id: Annotated[
        UUID | None,
        Query(description="Filter by customer ID", alias="customerId"),
    ] = None,
) -> list[InvoiceTotals]:
    """Get invoice totals by currency."""
    return service.get_totals(customer_id, currency)


# PAYMENTS


def payment_filters(
    state: Annotated[
        PaymentState,
        Query(description="Recorded payments (default), voided ones, or all"),
    ] = PaymentState.RECORDED,
    customer_id: Annotated[UUID | None, Query(alias="customerId")] = None,
    currency: CurrencyFilter = None,
    method: Annotated[PaymentMethod | None, Query()] = None,
    date_from: Annotated[
        date | None, Query(alias="dateFrom", description="Paid on or after this date")
    ] = None,
    date_to: Annotated[
        date | None, Query(alias="dateTo", description="Paid on or before this date")
    ] = None,
    search: Annotated[
        str | None,
        Query(
            max_length=100,
            description="Search payment number, reference, invoice or customer name",
        ),
    ] = None,
) -> PaymentFilterParams:
    """What the payments list and its totals are narrowed by."""
    return PaymentFilterParams(
        state=state,
        customer_id=customer_id,
        currency=currency,
        method=method,
        date_from=date_from,
        date_to=date_to,
        search=search,
    )


PaymentFilters = Annotated[PaymentFilterParams, Depends(payment_filters)]


@router.get(
    "/payments",
    summary="List payments received",
    description="Payments on every invoice, newest first.",
)
def list_payments(
    service: InvoiceServiceDep,
    filters: PaymentFilters,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 10,
    with_total: Annotated[
        bool, Query(alias="withTotal", description="Include total/total_pages")
    ] = False,
) -> PaginatedResponse[CustomerPayment]:
    """List the payments received."""
    params = PaginationParams(page=page, per_page=per_page, with_total=with_total)
    return service.list_payments(params, filters)


@router.get(
    "/payments/totals",
    summary="Total payments received",
    description=(
        "What the payments in the list add up to, for each currency on its own. "
        "For managers and admins: it is the cash that came in."
    ),
    responses={403: {"description": "Insufficient role"}},
    dependencies=[Depends(require_privileged())],
)
def get_payment_totals(
    service: InvoiceServiceDep, filters: PaymentFilters
) -> list[PaymentTotal]:
    """Add up the payments received."""
    return service.payment_totals(filters)


# CALCULATIONS


@router.post(
    "/calculate",
    response_model=InvoiceCalculationResponse,
    summary="Calculate invoice totals",
    description="Calculate totals without saving (preview for frontend).",
    responses={
        200: {"description": "Calculated totals"},
        400: {"description": "Invalid line items or discount"},
    },
)
def calculate_invoice_totals(
    line_items: list[InvoiceLineItemCreate],
    transaction_date: Annotated[
        date,
        Query(
            alias="transactionDate",
            description=(
                "Invoice transaction date used as the tax point for VAT validation"
            ),
        ),
    ],
    discount_type: Annotated[str | None, Query()] = None,
    discount_amount: Annotated[float | None, Query()] = None,
    discount_percentage: Annotated[float | None, Query()] = None,
    vat_enabled: Annotated[
        bool,
        Query(
            alias="vatEnabled",
            description="Enable document-level VAT on the discounted subtotal",
        ),
    ] = False,
    vat_rate: Annotated[
        float | None,
        Query(
            alias="vatRate",
            ge=0,
            le=1,
            description=(
                "VAT rate as a fraction (e.g. 0.16). Required when vatEnabled."
            ),
        ),
    ] = None,
) -> InvoiceCalculationResponse:
    """
    Calculate invoice totals without saving.
    """
    from decimal import Decimal

    from app.common.exceptions import BadRequestException
    from app.constants.enums import DiscountType

    # Preview/persist parity: a rate is required when VAT is enabled.
    if vat_enabled and vat_rate is None:
        raise BadRequestException(
            detail="vat_rate is required when vat_enabled is true",
            field="vatRate",
        )

    # Convert discount parameters
    dt = DiscountType(discount_type) if discount_type else None
    da = Decimal(str(discount_amount)) if discount_amount else None
    dp = Decimal(str(discount_percentage)) if discount_percentage else None
    vr = Decimal(str(vat_rate)) if vat_rate is not None else None

    return InvoiceService.calculate_totals(
        line_items,
        dt,
        da,
        dp,
        vat_enabled=vat_enabled,
        vat_rate=vr,
        tax_point_date=transaction_date,
    )


@router.get(
    "/export/excel",
    summary="Export invoices to Excel",
    description="Export filtered invoices to Excel spreadsheet.",
    responses={
        200: {
            "description": "Excel file",
            "content": {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}
            },
        },
    },
)
async def export_invoices_to_excel(
    service: InvoiceServiceDep,
    filters: InvoiceFilters,
    include_line_items: Annotated[
        bool,
        Query(
            alias="includeLineItems", description="Include line items in separate sheet"
        ),
    ] = False,
) -> StreamingResponse:
    """
    Export invoices to Excel.
    """
    import io

    from app.common.excel import ExcelExporter
    from app.common.export_limiter import run_export
    from app.lib.config import settings

    # Batch-load full ORM rows (customer eager-joined; line items via
    # selectinload when requested) instead of one get_by_id per row.
    # Fetch one row beyond the cap so truncation is detectable.
    rows = service.list_for_export(
        filters,
        include_line_items=include_line_items,
        limit=settings.BATCH_SIZE + 1,
    )
    truncated = len(rows) > settings.BATCH_SIZE
    invoices = rows[: settings.BATCH_SIZE]

    # Cap concurrency and run the CPU-bound workbook build off the event
    # loop. Rows are already loaded, so the generator is pure CPU.
    exporter = ExcelExporter()
    xlsx_bytes = await run_export(
        exporter.export_invoices, invoices, include_line_items
    )

    filename = f"Invoices_{reporting_date().strftime('%Y%m%d')}.xlsx"
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Truncated": "true" if truncated else "false",
            "X-Export-Limit": str(settings.BATCH_SIZE),
        },
    )


# STATISTICS & ANALYTICS (Bonus)


@router.get(
    "/stats/summary",
    summary="Get invoice statistics",
    description="Get aggregated invoice statistics for dashboard.",
    responses={
        200: {"description": "Invoice statistics"},
    },
)
def get_invoice_statistics(
    service: InvoiceServiceDep,
    date_from: Annotated[date | None, Query(alias="dateFrom")] = None,
    date_to: Annotated[date | None, Query(alias="dateTo")] = None,
) -> InvoiceStatisticsResponse:
    """
    Get invoice statistics for dashboard.
    """
    stats = service.get_invoice_statistics(date_from, date_to)
    return InvoiceStatisticsResponse(**stats)


@router.get(
    "/number/{invoice_number}",
    response_model=InvoiceResponse,
    summary="Get invoice by number",
    description="Retrieve invoice by invoice number (e.g., INV-20240707-001).",
    responses={
        200: {"description": "Invoice details"},
        404: {"description": "Invoice not found"},
    },
)
def get_invoice_by_number(
    invoice_number: str,
    service: InvoiceServiceDep,
) -> InvoiceResponse:
    """
    Get invoice by invoice number.
    """
    invoice = service.get_by_number(invoice_number)
    return InvoiceResponse.model_validate(invoice)


# DUPLICATE


@router.post(
    "/{invoice_id}/duplicate",
    response_model=InvoiceDuplicateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Duplicate invoice",
    description="Create a copy of an invoice as a new DRAFT.",
    responses={
        201: {"description": "Invoice duplicated successfully"},
        404: {"description": "Invoice not found"},
    },
)
def duplicate_invoice(
    invoice_id: UUID,
    service: InvoiceServiceDep,
) -> InvoiceDuplicateResponse:
    """
    Duplicate an existing invoice.
    """
    return service.duplicate_invoice(invoice_id, service.actor_id)


# GET BY ID


@router.get(
    "/{invoice_id}",
    response_model=InvoiceResponse,
    summary="Get invoice details",
    description="Retrieve complete invoice information with line items and payments.",
    responses={
        200: {"description": "Invoice details"},
        404: {"description": "Invoice not found"},
    },
)
def get_invoice(
    invoice_id: UUID,
    service: InvoiceServiceDep,
) -> InvoiceResponse:
    """
    Get detailed invoice information by ID.
    """
    invoice = service.get_by_id(invoice_id)
    return InvoiceResponse.model_validate(invoice)


# UPDATE


@router.put(
    "/{invoice_id}",
    response_model=InvoiceResponse,
    summary="Update invoice",
    description=(
        "Change a draft or a sent invoice, the customer included, as long as "
        "it is not cancelled and has no payments."
    ),
    responses={
        200: {"description": "Invoice updated successfully"},
        400: {"description": "Invoice not editable or validation failed"},
        404: {"description": "Invoice not found"},
        409: {"description": "Version conflict (concurrent edit detected)"},
    },
)
def update_invoice(
    invoice_id: UUID,
    body: InvoiceUpdate,
    service: InvoiceServiceDep,
    expected_version: Annotated[
        int,
        Query(description="Expected version number for optimistic locking"),
    ],
) -> InvoiceResponse:
    """
    Update an existing invoice.
    """
    invoice = service.update(invoice_id, body, expected_version)
    return InvoiceResponse.model_validate(invoice)


# ACTIONS


@router.post(
    "/{invoice_id}/mark-sent",
    response_model=InvoiceResponse,
    summary="Mark invoice as sent",
    description="Change invoice status from DRAFT to SENT without sending email.",
    responses={
        200: {"description": "Invoice marked as sent"},
        400: {"description": "Invoice not in DRAFT status"},
        404: {"description": "Invoice not found"},
    },
)
def mark_invoice_as_sent(
    invoice_id: UUID,
    service: InvoiceServiceDep,
    body: InvoiceMarkSentRequest | None = None,
) -> InvoiceResponse:
    """
    Mark invoice as sent (without actually sending email).
    """
    sent_at = body.sent_at if body else None
    invoice = service.mark_as_sent(invoice_id, sent_at)
    return InvoiceResponse.model_validate(invoice)


@router.get(
    "/{invoice_id}/email-draft",
    response_model=DocumentEmailDraft,
    summary="The email that would be sent, to check first",
    responses={404: {"description": "Invoice not found"}},
)
def get_invoice_email_draft(
    invoice_id: UUID, service: InvoiceServiceDep
) -> DocumentEmailDraft:
    return service.email_draft(invoice_id)


@router.post(
    "/{invoice_id}/send",
    response_model=InvoiceSendResponse,
    summary="Send invoice via email",
    description=(
        "Sends the document as a PDF and marks it sent. One already sent can be "
        "sent again. A failed first attempt is retried automatically, and "
        "repeating the same email within a minute sends nothing."
    ),
    responses={
        200: {"description": "Invoice sent successfully"},
        400: {"description": "Invoice canceled or customer has no email"},
        404: {"description": "Invoice not found"},
        429: {"description": "Too many emails in the last hour"},
    },
)
def send_invoice(
    invoice_id: UUID,
    service: InvoiceServiceDep,
    body: InvoiceSendRequest | None = None,
) -> InvoiceSendResponse:
    """
    Send invoice via email.
    """
    request_data = body or InvoiceSendRequest()

    result = service.send_invoice(
        invoice_id,
        to_email=request_data.to_email,
        subject=request_data.subject,
        body=request_data.body,
        attach_pdf=request_data.attach_pdf,
    )

    return InvoiceSendResponse(**result)


@router.post(
    "/{invoice_id}/payments",
    response_model=PaymentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record payment",
    description=(
        "Record a payment against a sent invoice. The date must fall between "
        "the invoice date and today, and a reference is required unless the "
        "method is cash. An amount above the balance is accepted and leaves "
        "a credit."
    ),
    responses={
        201: {"description": "Payment recorded successfully"},
        400: {
            "description": (
                "Invoice is DRAFT/CANCELED, the date is out of range or the "
                "reference is missing"
            )
        },
        403: {"description": "Insufficient role to record payments"},
        404: {"description": "Invoice not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def record_payment(
    invoice_id: UUID,
    body: PaymentCreate,
    service: InvoiceServiceDep,
) -> PaymentResponse:
    """
    Record a payment against an invoice.
    """
    payment = service.record_payment(invoice_id, body, service.actor_id)
    return PaymentResponse.model_validate(payment)


@router.post(
    "/{invoice_id}/payments/{payment_id}/void",
    response_model=InvoiceResponse,
    summary="Void payment",
    description=(
        "Take back a payment recorded by mistake. It stays in the history with "
        "the reason, counts nowhere, and the invoice owes the amount again."
    ),
    responses={
        400: {"description": "The payment is already voided"},
        403: {"description": "Insufficient role to void payments"},
        404: {"description": "Invoice or payment not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def void_payment(
    invoice_id: UUID,
    payment_id: UUID,
    body: PaymentVoid,
    service: InvoiceServiceDep,
) -> InvoiceResponse:
    """Void a payment."""
    invoice = service.void_payment(invoice_id, payment_id, body.reason)
    return InvoiceResponse.model_validate(invoice)


@router.put(
    "/{invoice_id}/exchange-rate",
    response_model=InvoiceResponse,
    summary="Set the exchange rate",
    description=(
        "Set or clear the rate that converts a foreign-currency invoice to "
        "shillings in the VAT report. Allowed once it is paid too, because no "
        "amount on the invoice changes."
    ),
    responses={
        200: {"description": "Exchange rate saved"},
        400: {"description": "It is in shillings already, or cancelled"},
        403: {"description": "Insufficient role to set exchange rates"},
        404: {"description": "Invoice not found"},
        409: {"description": "Version conflict (concurrent edit detected)"},
    },
    dependencies=[Depends(require_privileged())],
)
def set_invoice_exchange_rate(
    invoice_id: UUID,
    body: ExchangeRateUpdate,
    service: InvoiceServiceDep,
    expected_version: Annotated[int, Query(alias="expectedVersion")],
) -> InvoiceResponse:
    invoice = service.set_exchange_rate(
        invoice_id, body.exchange_rate, expected_version
    )
    return InvoiceResponse.model_validate(invoice)


@router.post(
    "/{invoice_id}/cancel",
    response_model=InvoiceResponse,
    summary="Cancel invoice",
    description=(
        "Cancel an invoice that has no payments (terminal state - irreversible)."
    ),
    responses={
        200: {"description": "Invoice canceled successfully"},
        400: {"description": "Invoice already canceled, or it has payments"},
        403: {"description": "Insufficient role to cancel invoices"},
        404: {"description": "Invoice not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def cancel_invoice(
    invoice_id: UUID,
    service: InvoiceServiceDep,
) -> InvoiceResponse:
    """
    Cancel an invoice.
    """
    invoice = service.cancel_invoice(invoice_id)
    return InvoiceResponse.model_validate(invoice)


@router.delete(
    "/{invoice_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete invoice",
    description=(
        "Delete an invoice (only DRAFT invoices can be deleted). A quote it "
        "was converted from goes back to approved."
    ),
    responses={
        204: {"description": "Invoice deleted successfully"},
        400: {"description": "Invoice is not in DRAFT status"},
        404: {"description": "Invoice not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def delete_invoice(invoice_id: UUID, service: InvoiceServiceDep) -> None:
    """Delete an invoice (only DRAFT invoices can be deleted)."""
    service.delete_invoice(invoice_id)
    return None  # 204 No Content


# PDF & EXPORT


@router.get(
    "/{invoice_id}/pdf",
    summary="Download invoice as PDF",
    description="Generate and download invoice PDF.",
    responses={
        200: {
            "description": "PDF file",
            "content": {"application/pdf": {}},
        },
        404: {"description": "Invoice not found"},
    },
)
async def download_invoice_pdf(
    invoice_id: UUID,
    service: InvoiceServiceDep,
) -> StreamingResponse:
    """
    Generate and download invoice as PDF.
    """
    from app.common.export_limiter import run_export

    # Cap concurrent PDF builds and run the blocking render in a worker
    # thread. The request-scoped Session is only used by this one thread
    # while the handler awaits, so off-thread use is safe.
    pdf_data, invoice = await run_export(service.generate_pdf_for_download, invoice_id)
    return pdf_download(pdf_data, invoice.invoice_reference)


# SCHEDULER  (internal — hidden from public OpenAPI docs)


@router.post(
    "/internal/transition-overdue",
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
    summary="Nightly overdue email (internal)",
    description=(
        "Emails each active organisation's opted-in admins and managers the "
        "invoices that became overdue since the last run. Overdue itself is "
        "worked out on every read and does not depend on this job. Called by "
        "the nightly scheduler. Requires the X-Internal-Secret header; not a "
        "public client endpoint."
    ),
    dependencies=[Depends(verify_internal_secret)],
)
def trigger_invoice_overdue_transition(db: DbSession) -> dict:
    from app.common.jobs import for_each_organisation, total

    results = for_each_organisation(
        db,
        lambda _profile: InvoiceService(db).notify_overdue(),
        ModuleKey.INVOICES,
    )
    updated = total(results)
    return {
        "transitioned": updated,
        "organisations": results,
        "message": f"{updated} invoice(s) became overdue",
    }
