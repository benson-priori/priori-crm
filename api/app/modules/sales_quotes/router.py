"""Sales Desk quotes API."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import StreamingResponse

from app.common.currencies import CurrencyCode, require_configured
from app.common.dependencies import (
    CurrentUser,
    SalesQuoteServiceDep,
    require_privileged,
)
from app.common.document_email import (
    DocumentEmailDraft,
    DocumentSendRequest,
    DocumentSendResponse,
)
from app.common.downloads import PDF_MEDIA_TYPE, pdf_download
from app.common.export_limiter import run_export
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.routing import CommitOnSuccessRoute
from app.constants.enums import SalesQuoteDisplayStatus
from app.modules.sales_quotes.schemas import (
    SalesQuoteCounts,
    SalesQuoteCreate,
    SalesQuotePreview,
    SalesQuotePreviewRequest,
    SalesQuoteResponse,
    SalesQuoteSave,
    SalesQuoteSummary,
)

router = APIRouter(route_class=CommitOnSuccessRoute)

_MISSING: dict[int | str, dict[str, Any]] = {404: {"description": "Quote not found"}}
_NOT_ALLOWED: dict[int | str, dict[str, Any]] = {
    400: {"description": "The quote's status does not allow this"},
    **_MISSING,
}


def quote_filters(
    _user: CurrentUser,
    deal_id: Annotated[UUID | None, Query(alias="dealId")] = None,
    company_id: Annotated[UUID | None, Query(alias="companyId")] = None,
    owner_id: Annotated[
        UUID | None, Query(alias="ownerId", description="Sales rep of the deal")
    ] = None,
    product_id: Annotated[
        UUID | None, Query(alias="productId", description="Quotes with this product")
    ] = None,
    currency: Annotated[CurrencyCode | None, Query()] = None,
    search: Annotated[
        str | None, Query(description="Quote number, deal or company")
    ] = None,
) -> dict[str, Any]:
    """The filters the list and the counts share."""
    return {
        "deal_id": deal_id,
        "company_id": company_id,
        "owner_id": owner_id,
        "product_id": product_id,
        "currency": None if currency is None else require_configured(currency),
        "search": search,
    }


QuoteFilters = Annotated[dict[str, Any], Depends(quote_filters)]


@router.post(
    "",
    response_model=SalesQuoteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Quote a deal",
    description=(
        "Saves a draft for an open deal, priced from the catalogue. A deal in "
        "Activation or Qualification moves to Proposal & Quote."
    ),
    responses={
        400: {"description": "Deal not open, product not for sale or currency off"},
        404: {"description": "Deal not found"},
    },
)
def create_sales_quote(
    body: SalesQuoteCreate, service: SalesQuoteServiceDep
) -> SalesQuoteResponse:
    return service.build_response(service.create(body))


@router.post(
    "/preview",
    response_model=SalesQuotePreview,
    summary="Price lines without saving them",
)
def preview_sales_quote(
    body: SalesQuotePreviewRequest, service: SalesQuoteServiceDep
) -> SalesQuotePreview:
    return service.preview(body)


@router.get(
    "",
    response_model=PaginatedResponse[SalesQuoteSummary],
    summary="List Sales Desk quotes, newest first",
)
def list_sales_quotes(
    service: SalesQuoteServiceDep,
    filters: QuoteFilters,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
    quote_status: Annotated[
        SalesQuoteDisplayStatus | None, Query(alias="status")
    ] = None,
    with_total: Annotated[
        bool, Query(alias="withTotal", description="Include the total count")
    ] = False,
) -> PaginatedResponse[SalesQuoteSummary]:
    return service.list_quotes(
        PaginationParams(page=page, per_page=per_page, with_total=with_total),
        filters,
        quote_status,
    )


@router.get(
    "/counts", response_model=SalesQuoteCounts, summary="Count quotes by status"
)
def count_sales_quotes(
    service: SalesQuoteServiceDep, filters: QuoteFilters
) -> SalesQuoteCounts:
    return service.counts(filters)


@router.get(
    "/{quote_id}",
    response_model=SalesQuoteResponse,
    summary="Get a Sales Desk quote",
    responses=_MISSING,
)
def get_sales_quote(
    quote_id: UUID, service: SalesQuoteServiceDep
) -> SalesQuoteResponse:
    return service.build_response(service.get_by_id(quote_id))


@router.get(
    "/{quote_id}/pdf",
    summary="Download a Sales Desk quote as PDF",
    responses={
        200: {"description": "PDF file", "content": {PDF_MEDIA_TYPE: {}}},
        **_MISSING,
    },
)
async def download_sales_quote_pdf(
    quote_id: UUID, service: SalesQuoteServiceDep
) -> StreamingResponse:
    content, quote = await run_export(service.generate_pdf_for_download, quote_id)
    return pdf_download(content, quote.quote_number)


@router.put(
    "/{quote_id}",
    response_model=SalesQuoteResponse,
    summary="Save a draft",
    description="Replaces the draft's lines and prices them again.",
    responses={**_NOT_ALLOWED, 409: {"description": "Someone else changed it"}},
)
def update_sales_quote(
    quote_id: UUID,
    body: SalesQuoteSave,
    service: SalesQuoteServiceDep,
    expected_version: Annotated[int, Query(alias="expectedVersion")],
) -> SalesQuoteResponse:
    return service.build_response(service.update(quote_id, body, expected_version))


@router.delete(
    "/{quote_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a draft",
    description="Managers and admins only.",
    responses={
        **_NOT_ALLOWED,
        403: {"description": "Only managers and admins can delete quotes"},
    },
    dependencies=[Depends(require_privileged())],
)
def delete_sales_quote(quote_id: UUID, service: SalesQuoteServiceDep) -> Response:
    service.delete(quote_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{quote_id}/mark-sent",
    response_model=SalesQuoteResponse,
    summary="Mark a draft as sent",
    responses=_NOT_ALLOWED,
)
def mark_sales_quote_sent(
    quote_id: UUID, service: SalesQuoteServiceDep
) -> SalesQuoteResponse:
    return service.build_response(service.mark_sent(quote_id))


@router.get(
    "/{quote_id}/email-draft",
    response_model=DocumentEmailDraft,
    summary="The email that would be sent, to check first",
    responses={404: {"description": "Quote not found"}},
)
def get_sales_quote_email_draft(
    quote_id: UUID, service: SalesQuoteServiceDep
) -> DocumentEmailDraft:
    return service.email_draft(quote_id)


@router.post(
    "/{quote_id}/send",
    response_model=DocumentSendResponse,
    summary="Email a Sales Desk quote to the company",
    description=(
        "Sends the document as a PDF and marks it sent. One already sent can be "
        "sent again. A failed first attempt is retried automatically, and "
        "repeating the same email within a minute sends nothing."
    ),
    responses={
        **_NOT_ALLOWED,
        429: {"description": "Too many emails in the last hour"},
    },
)
def send_sales_quote(
    quote_id: UUID,
    service: SalesQuoteServiceDep,
    body: DocumentSendRequest | None = None,
) -> DocumentSendResponse:
    sent = service.send(quote_id, body or DocumentSendRequest())
    return DocumentSendResponse(**sent.result("Quote"))


@router.post(
    "/{quote_id}/accept",
    response_model=SalesQuoteResponse,
    summary="Mark a sent quote as accepted",
    description="Moves an open deal to Negotiation.",
    responses=_NOT_ALLOWED,
)
def accept_sales_quote(
    quote_id: UUID, service: SalesQuoteServiceDep
) -> SalesQuoteResponse:
    return service.build_response(service.accept(quote_id))


@router.post(
    "/{quote_id}/decline",
    response_model=SalesQuoteResponse,
    summary="Mark a sent quote as declined",
    responses=_NOT_ALLOWED,
)
def decline_sales_quote(
    quote_id: UUID, service: SalesQuoteServiceDep
) -> SalesQuoteResponse:
    return service.build_response(service.decline(quote_id))


@router.post(
    "/{quote_id}/duplicate",
    response_model=SalesQuoteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Copy a quote into a new draft",
    description="Any quote of an open deal, at today's prices.",
    responses=_NOT_ALLOWED,
)
def duplicate_sales_quote(
    quote_id: UUID, service: SalesQuoteServiceDep
) -> SalesQuoteResponse:
    return service.build_response(service.duplicate(quote_id))


@router.post(
    "/{quote_id}/sync",
    response_model=SalesQuoteResponse,
    summary="Sync an accepted quote to Business Central",
    description=(
        "Makes a draft quote there, and a customer of a company that is not one "
        "yet. Repeating it changes nothing and returns the same quote."
    ),
    responses={
        **_NOT_ALLOWED,
        403: {"description": "The customers or quotes module is off"},
        409: {"description": "The company is already a customer: link it first"},
    },
)
def sync_sales_quote(
    quote_id: UUID, service: SalesQuoteServiceDep
) -> SalesQuoteResponse:
    return service.build_response(service.sync(quote_id))
