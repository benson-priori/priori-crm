"""Quote API endpoints with comprehensive documentation."""

import logging
from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import StreamingResponse

from app.common.dependencies import (
    QuoteServiceDep,
    require_privileged,
    verify_internal_secret,
)
from app.common.document_email import DocumentEmailDraft
from app.common.document_filters import STATUSES_HELP, CurrencyFilter
from app.common.downloads import pdf_download
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reporting_time import reporting_date
from app.common.routing import CommitOnSuccessRoute
from app.constants.enums import DiscountType, QuoteStatus
from app.modules.quotes.schemas import (
    QuoteApproveRequest,
    QuoteCalculationResponse,
    QuoteConvertToInvoiceResponse,
    QuoteCreate,
    QuoteFilterParams,
    QuoteLineItemCreate,
    QuoteMarkSentRequest,
    QuoteResponse,
    QuoteSendRequest,
    QuoteSendResponse,
    QuoteStatisticsResponse,
    QuoteStatusCounts,
    QuoteSummary,
    QuoteTotals,
    QuoteUpdate,
)
from app.modules.quotes.service import QuoteService

logger = logging.getLogger(__name__)

router = APIRouter(route_class=CommitOnSuccessRoute)


@router.post(
    "",
    response_model=QuoteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new quote",
    description="Create a new quote with line items and automatic calculations.",
    responses={
        201: {"description": "Quote created successfully"},
        400: {"description": "Invalid request data or customer inactive"},
        404: {"description": "Customer not found"},
        409: {"description": "Quote number conflict (retried automatically)"},
    },
)
def create_quote(body: QuoteCreate, service: QuoteServiceDep) -> QuoteResponse:
    """Create a new quote."""
    quote = service.create(body, user_id=service.actor_id)
    return QuoteResponse.model_validate(quote)


def quote_filters(
    statuses: Annotated[
        list[QuoteStatus] | None, Query(description=STATUSES_HELP)
    ] = None,
    status: Annotated[QuoteStatus | None, Query(description="Filter by status")] = None,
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
) -> QuoteFilterParams:
    """What the quote list and its export are narrowed by."""
    return QuoteFilterParams(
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


QuoteFilters = Annotated[QuoteFilterParams, Depends(quote_filters)]


@router.get(
    "",
    response_model=PaginatedResponse[QuoteSummary],
    summary="List quotes",
    description="Get paginated list of quotes with filtering and search.",
    responses={
        200: {"description": "List of quotes"},
        400: {"description": "Invalid query parameters"},
    },
)
def list_quotes(
    service: QuoteServiceDep,
    filters: QuoteFilters,
    page: Annotated[int, Query(ge=1, description="Page number (1-indexed)")] = 1,
    per_page: Annotated[int, Query(ge=1, le=100, description="Items per page")] = 10,
    with_total: Annotated[
        bool,
        Query(
            alias="withTotal",
            description="Include total/total_pages (runs a COUNT(*); off by default)",
        ),
    ] = False,
) -> PaginatedResponse[QuoteSummary]:
    """List quotes with pagination and filtering."""
    params = PaginationParams(page=page, per_page=per_page, with_total=with_total)
    return service.list_quotes(params, filters)


@router.get(
    "/counts",
    response_model=QuoteStatusCounts,
    summary="Get quote status counts",
    description="Get count of quotes grouped by status for dashboard displays.",
    responses={
        200: {"description": "Quote counts by status"},
    },
)
def get_quote_counts(
    service: QuoteServiceDep,
    currency: CurrencyFilter = None,
    customer_id: Annotated[
        UUID | None,
        Query(description="Filter by customer ID", alias="customerId"),
    ] = None,
) -> QuoteStatusCounts:
    """Get quote counts grouped by status."""
    return service.get_status_counts(customer_id, currency)


@router.get(
    "/totals",
    summary="Get quote totals",
    description=(
        "What drafts, open, accepted and invoiced quotes come to, for each currency on its own. Amounts in different currencies "
        "are never added together."
    ),
)
def get_quote_totals(
    service: QuoteServiceDep,
    currency: CurrencyFilter = None,
    customer_id: Annotated[
        UUID | None,
        Query(description="Filter by customer ID", alias="customerId"),
    ] = None,
) -> list[QuoteTotals]:
    """Get quote totals by currency."""
    return service.get_totals(customer_id, currency)


@router.post(
    "/calculate",
    response_model=QuoteCalculationResponse,
    summary="Calculate quote totals",
    description="Calculate totals without saving (preview for frontend).",
    responses={
        200: {"description": "Calculated totals"},
        400: {"description": "Invalid line items or discount"},
    },
)
def calculate_quote_totals(
    line_items: list[QuoteLineItemCreate],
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
) -> QuoteCalculationResponse:
    """Calculate quote totals without saving (preview)."""
    from app.common.exceptions import BadRequestException

    # Preview/persist parity: a rate is required when VAT is enabled.
    if vat_enabled and vat_rate is None:
        raise BadRequestException(
            detail="vat_rate is required when vat_enabled is true",
            field="vatRate",
        )

    dt = DiscountType(discount_type) if discount_type else None
    da = Decimal(str(discount_amount)) if discount_amount is not None else None
    dp = Decimal(str(discount_percentage)) if discount_percentage is not None else None
    vr = Decimal(str(vat_rate)) if vat_rate is not None else None

    return QuoteService.calculate_totals(
        line_items, dt, da, dp, vat_enabled=vat_enabled, vat_rate=vr
    )


@router.get(
    "/export/excel",
    summary="Export quotes to Excel",
    description="Export filtered quotes to Excel spreadsheet.",
    responses={
        200: {
            "description": "Excel file",
            "content": {
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {}
            },
        },
    },
)
async def export_quotes_to_excel(
    service: QuoteServiceDep,
    filters: QuoteFilters,
    include_line_items: Annotated[
        bool,
        Query(
            alias="includeLineItems", description="Include line items in separate sheet"
        ),
    ] = False,
) -> StreamingResponse:
    """Export quotes to Excel."""
    import io

    from fastapi.responses import StreamingResponse

    from app.common.excel import ExcelExporter
    from app.common.export_limiter import run_export
    from app.lib.config import settings

    # Batch-load full ORM rows instead of one get_by_id per row.
    # Fetch one row beyond the cap so truncation is detectable.
    rows = service.list_for_export(
        filters,
        include_line_items=include_line_items,
        limit=settings.BATCH_SIZE + 1,
    )
    truncated = len(rows) > settings.BATCH_SIZE
    quotes = rows[: settings.BATCH_SIZE]

    # Cap concurrency and build the workbook off the event loop.
    exporter = ExcelExporter()
    xlsx_bytes = await run_export(exporter.export_quotes, quotes, include_line_items)

    filename = f"Quotes_{reporting_date().strftime('%Y%m%d')}.xlsx"
    return StreamingResponse(
        io.BytesIO(xlsx_bytes),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Truncated": "true" if truncated else "false",
            "X-Export-Limit": str(settings.BATCH_SIZE),
        },
    )


@router.get(
    "/stats/summary",
    summary="Get quote statistics",
    description="Get aggregated quote statistics for dashboard.",
    responses={
        200: {"description": "Quote statistics"},
    },
)
def get_quote_statistics(
    service: QuoteServiceDep,
    date_from: Annotated[date | None, Query(alias="dateFrom")] = None,
    date_to: Annotated[date | None, Query(alias="dateTo")] = None,
) -> QuoteStatisticsResponse:
    """Get quote statistics for dashboard. Defaults to current month."""
    stats = service.get_quote_statistics(date_from, date_to)
    return QuoteStatisticsResponse(**stats)


@router.get(
    "/number/{quote_number}",
    response_model=QuoteResponse,
    summary="Get quote by number",
    description="Retrieve quote by quote number (e.g., QTE-20260315-001).",
    responses={
        200: {"description": "Quote details"},
        404: {"description": "Quote not found"},
    },
)
def get_quote_by_number(
    quote_number: str,
    service: QuoteServiceDep,
) -> QuoteResponse:
    """Get quote by quote number."""
    quote = service.get_by_number(quote_number)
    return QuoteResponse.model_validate(quote)


# GET BY ID


@router.get(
    "/{quote_id}",
    response_model=QuoteResponse,
    summary="Get quote details",
    description="Retrieve complete quote information with line items.",
    responses={
        200: {"description": "Quote details"},
        404: {"description": "Quote not found"},
    },
)
def get_quote(quote_id: UUID, service: QuoteServiceDep) -> QuoteResponse:
    """Get detailed quote information by ID."""
    quote = service.get_by_id(quote_id)
    return QuoteResponse.model_validate(quote)


# UPDATE


@router.put(
    "/{quote_id}",
    response_model=QuoteResponse,
    summary="Update quote",
    description="Change a draft or sent quote that has not expired.",
    responses={
        200: {"description": "Quote updated successfully"},
        400: {"description": "Quote not editable or validation failed"},
        404: {"description": "Quote not found"},
        409: {"description": "Version conflict (concurrent edit detected)"},
    },
)
def update_quote(
    quote_id: UUID,
    body: QuoteUpdate,
    service: QuoteServiceDep,
    expected_version: Annotated[
        int,
        Query(description="Expected version number for optimistic locking"),
    ],
) -> QuoteResponse:
    """Update an existing quote."""
    quote = service.update(quote_id, body, expected_version)
    return QuoteResponse.model_validate(quote)


# STATUS CHANGES


@router.post(
    "/{quote_id}/mark-sent",
    response_model=QuoteResponse,
    summary="Mark quote as sent",
    description="Change quote status from DRAFT to SENT without sending email.",
    responses={
        200: {"description": "Quote marked as sent"},
        400: {"description": "Quote not in DRAFT status"},
        404: {"description": "Quote not found"},
    },
)
def mark_quote_as_sent(
    quote_id: UUID,
    service: QuoteServiceDep,
    body: QuoteMarkSentRequest | None = None,
) -> QuoteResponse:
    """Mark quote as sent (without sending email)."""
    sent_at = body.sent_at if body else None
    quote = service.mark_as_sent(quote_id, sent_at)
    return QuoteResponse.model_validate(quote)


@router.get(
    "/{quote_id}/email-draft",
    response_model=DocumentEmailDraft,
    summary="The email that would be sent, to check first",
    responses={404: {"description": "Quote not found"}},
)
def get_quote_email_draft(
    quote_id: UUID, service: QuoteServiceDep
) -> DocumentEmailDraft:
    return service.email_draft(quote_id)


@router.post(
    "/{quote_id}/send",
    response_model=QuoteSendResponse,
    summary="Send quote via email",
    description=(
        "Sends the document as a PDF and marks it sent. One already sent can be "
        "sent again. A failed first attempt is retried automatically, and "
        "repeating the same email within a minute sends nothing."
    ),
    responses={
        200: {"description": "Quote sent successfully"},
        400: {"description": "Quote already invoiced or customer has no email"},
        404: {"description": "Quote not found"},
        429: {"description": "Too many emails in the last hour"},
    },
)
def send_quote(
    quote_id: UUID,
    service: QuoteServiceDep,
    body: QuoteSendRequest | None = None,
) -> QuoteSendResponse:
    """
    Send quote via email.
    """
    request_data = body or QuoteSendRequest()

    result = service.send_quote(
        quote_id,
        to_email=request_data.to_email,
        subject=request_data.subject,
        body=request_data.body,
        attach_pdf=request_data.attach_pdf,
    )

    return QuoteSendResponse(**result)


@router.post(
    "/{quote_id}/approve",
    response_model=QuoteResponse,
    summary="Approve quote",
    description="Approve a quote (transitions to APPROVED status).",
    responses={
        200: {"description": "Quote approved successfully"},
        400: {"description": "Quote not in SENT/DRAFT status or is expired"},
        403: {"description": "Insufficient role to approve quotes"},
        404: {"description": "Quote not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def approve_quote(
    quote_id: UUID,
    service: QuoteServiceDep,
    body: QuoteApproveRequest | None = None,
) -> QuoteResponse:
    """Approve a quote."""
    approved_at = body.approved_at if body else None
    quote = service.approve_quote(quote_id, approved_at, service.actor_id)
    return QuoteResponse.model_validate(quote)


@router.post(
    "/{quote_id}/convert-to-invoice",
    response_model=QuoteConvertToInvoiceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Convert quote to invoice",
    description=(
        "Convert a sent or approved quote to a new draft invoice, due on the "
        "customer's payment terms counted from today."
    ),
    responses={
        201: {"description": "Quote converted to invoice successfully"},
        400: {
            "description": "Quote cannot be converted (still a draft, expired, or already converted)"
        },
        403: {"description": "Insufficient role to convert quotes"},
        404: {"description": "Quote not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def convert_quote_to_invoice(
    quote_id: UUID,
    service: QuoteServiceDep,
) -> QuoteConvertToInvoiceResponse:
    """Convert an approved quote to an invoice."""
    result = service.convert_to_invoice(quote_id, service.actor_id)
    return QuoteConvertToInvoiceResponse(**result)


@router.post(
    "/{quote_id}/duplicate",
    response_model=QuoteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Duplicate quote",
    description=(
        "Copy a quote, in any status, into a new DRAFT dated today and valid "
        "for the organisation's usual period. The way to quote again after a "
        "quote has expired."
    ),
    responses={
        201: {"description": "The new draft quote"},
        400: {"description": "Customer inactive or quote has no line items"},
        404: {"description": "Quote not found"},
    },
)
def duplicate_quote(quote_id: UUID, service: QuoteServiceDep) -> QuoteResponse:
    """Duplicate an existing quote."""
    quote = service.duplicate_quote(quote_id, service.actor_id)
    return QuoteResponse.model_validate(quote)


@router.delete(
    "/{quote_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete quote",
    description="Delete a quote that was never sent, also once it has expired.",
    responses={
        204: {"description": "Quote deleted successfully"},
        400: {"description": "The quote was sent"},
        404: {"description": "Quote not found"},
    },
)
def delete_quote(quote_id: UUID, service: QuoteServiceDep) -> None:
    """Delete a quote that was never sent."""
    service.delete_quote(quote_id)


@router.get(
    "/{quote_id}/pdf",
    summary="Download quote as PDF",
    description="Generate and download quote PDF.",
    responses={
        200: {
            "description": "PDF file",
            "content": {"application/pdf": {}},
        },
        404: {"description": "Quote not found"},
    },
)
async def download_quote_pdf(quote_id: UUID, service: QuoteServiceDep):
    """Generate and download quote as PDF."""
    from app.common.export_limiter import run_export

    # Cap concurrent PDF builds and run the blocking render in a worker thread.
    pdf_data, quote = await run_export(service.generate_pdf_for_download, quote_id)
    return pdf_download(pdf_data, quote.quote_reference)


# SCHEDULER  (internal — hidden from public OpenAPI docs)


@router.post(
    "/internal/transition-expired",
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
    summary="Nightly expired transition (internal)",
    description=(
        "Does nothing: expiry is worked out on every read. Kept for one "
        "release so a scheduler that still calls it does not fail. Requires "
        "the X-Internal-Secret header; not a public client endpoint."
    ),
    dependencies=[Depends(verify_internal_secret)],
)
def trigger_quote_expired_transition() -> dict:
    return {
        "transitioned": 0,
        "organisations": {},
        "message": "Quotes expire by themselves; nothing to transition",
    }
