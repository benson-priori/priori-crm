"""Sales Desk deals API."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.common.currencies import CurrencyCode, require_configured
from app.common.dependencies import CurrentUser, DealQuoteServiceDep, DealServiceDep
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.routing import CommitOnSuccessRoute
from app.constants.enums import DealCloseWindow, DealFocus, DealStage, DealTab
from app.modules.deals.schemas import (
    DealActivityCreate,
    DealCloseRequest,
    DealCreate,
    DealFilterParams,
    DealParkRequest,
    DealPipelineSummary,
    DealQuoteCreateRequest,
    DealQuotePreviewResponse,
    DealResponse,
    DealStageRequest,
    DealSummaryRow,
    DealUpdate,
    FollowUp,
)
from app.modules.quotes.schemas import QuoteResponse

router = APIRouter(route_class=CommitOnSuccessRoute)

_NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Deal not found"}}


def deal_filters(
    _user: CurrentUser,
    owner_id: Annotated[UUID | None, Query(alias="ownerId")] = None,
    company_id: Annotated[UUID | None, Query(alias="companyId")] = None,
    stage: Annotated[
        DealStage | None, Query(description="Deals still in the pipeline at a stage")
    ] = None,
    currency: Annotated[CurrencyCode | None, Query()] = None,
    close: Annotated[
        DealCloseWindow | None,
        Query(
            description=(
                "When it should close, or when it did if it is closed. Quarters "
                "follow the financial year"
            )
        ),
    ] = None,
    focus: Annotated[
        DealFocus | None,
        Query(
            description=(
                "Open deals that stand out; attention = stalled, or past the "
                "close or follow-up date"
            )
        ),
    ] = None,
    search: Annotated[
        str | None, Query(description="Deal name, number or company")
    ] = None,
) -> DealFilterParams:
    """The pipeline filters, shared by the list, the summary and the export."""
    return DealFilterParams(
        owner_id=owner_id,
        company_id=company_id,
        stage=stage,
        currency=None if currency is None else require_configured(currency),
        close=close,
        focus=focus,
        search=search,
    )


DealFilters = Annotated[DealFilterParams, Depends(deal_filters)]


@router.post(
    "",
    response_model=DealResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a deal",
    description=(
        "Opens a deal with a company. The currency defaults to the company's and "
        "must be turned on; a company that is a customer gets a billing profile "
        "in it if they have none."
    ),
    responses={
        400: {"description": "Currency not turned on, or the customer is inactive"},
        404: {"description": "Company or owner not found"},
    },
)
def create_deal(body: DealCreate, service: DealServiceDep) -> DealResponse:
    return service.build_response(service.create(body, user_id=service.actor_id))


@router.get(
    "",
    response_model=PaginatedResponse[DealSummaryRow],
    summary="List deals",
    description=(
        "Open deals by expected close, then parked ones, then closed ones with "
        "the latest first."
    ),
)
def list_deals(
    service: DealServiceDep,
    filters: DealFilters,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
    tab: DealTab = DealTab.ALL,
    with_total: Annotated[
        bool, Query(alias="withTotal", description="Include the total count")
    ] = False,
) -> PaginatedResponse[DealSummaryRow]:
    return service.list_deals(
        PaginationParams(page=page, per_page=per_page, with_total=with_total),
        filters,
        tab,
    )


@router.get(
    "/summary",
    response_model=DealPipelineSummary,
    summary="Pipeline counts and totals",
    description=(
        "Counts per tab, totals per stage and how many deals need attention, in "
        "one currency: the one sent, else the organisation's reporting currency. "
        "Nothing is converted."
    ),
)
def get_pipeline_summary(
    service: DealServiceDep, filters: DealFilters
) -> DealPipelineSummary:
    return service.summary(filters)


@router.get(
    "/{deal_id}",
    response_model=DealResponse,
    summary="Get a deal",
    description="The deal with its history, newest first, and its quotes.",
    responses=_NOT_FOUND,
)
def get_deal(deal_id: UUID, service: DealServiceDep) -> DealResponse:
    return service.build_response(service.get_by_id(deal_id))


@router.put(
    "/{deal_id}",
    response_model=DealResponse,
    summary="Change a deal",
    description=(
        "Changes only the fields sent. The company and currency are locked once "
        "the deal has a quote or is closed; the stage and probability of a deal "
        "that is not open cannot change."
    ),
    responses={
        **_NOT_FOUND,
        400: {"description": "The field is locked"},
        409: {"description": "Someone else changed the deal"},
    },
)
def update_deal(
    deal_id: UUID,
    body: DealUpdate,
    service: DealServiceDep,
    expected_version: Annotated[int, Query(alias="expectedVersion")],
) -> DealResponse:
    return service.build_response(service.update(deal_id, body, expected_version))


@router.delete(
    "/{deal_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a deal",
    description="Not possible once it is won or lost, or has an issued quote.",
    responses={**_NOT_FOUND, 400: {"description": "The deal has to stay"}},
)
def delete_deal(deal_id: UUID, service: DealServiceDep) -> None:
    service.delete(deal_id)


@router.post(
    "/{deal_id}/stage",
    response_model=DealResponse,
    summary="Move a deal to a stage",
    description=(
        "Any stage, forwards or back, while the deal is open. A probability set "
        "by hand is cleared."
    ),
    responses={**_NOT_FOUND, 400: {"description": "The deal is not open"}},
)
def move_deal(
    deal_id: UUID, body: DealStageRequest, service: DealServiceDep
) -> DealResponse:
    return service.build_response(service.move(deal_id, body.stage))


@router.post(
    "/{deal_id}/activities",
    response_model=DealResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Log a call, email, meeting or note",
    description="Can also set the next follow-up, or clear it with null.",
    responses={**_NOT_FOUND, 400: {"description": "The date is after today"}},
)
def log_deal_activity(
    deal_id: UUID, body: DealActivityCreate, service: DealServiceDep
) -> DealResponse:
    return service.build_response(service.log_activity(deal_id, body))


@router.put(
    "/{deal_id}/follow-up",
    response_model=DealResponse,
    summary="Plan the next follow-up",
    responses={**_NOT_FOUND, 400: {"description": "Not open, or a past date"}},
)
def plan_follow_up(
    deal_id: UUID, body: FollowUp, service: DealServiceDep
) -> DealResponse:
    return service.build_response(service.plan_follow_up(deal_id, body))


@router.delete(
    "/{deal_id}/follow-up",
    response_model=DealResponse,
    summary="Clear the next follow-up",
    responses=_NOT_FOUND,
)
def clear_follow_up(deal_id: UUID, service: DealServiceDep) -> DealResponse:
    return service.build_response(service.plan_follow_up(deal_id, None))


@router.post(
    "/{deal_id}/close",
    response_model=DealResponse,
    summary="Win or lose a deal",
    description=(
        "A lost deal needs a reason. A win starts the company's onboarding "
        "unless one is under way."
    ),
    responses={**_NOT_FOUND, 400: {"description": "The deal is not open"}},
)
def close_deal(
    deal_id: UUID, body: DealCloseRequest, service: DealServiceDep
) -> DealResponse:
    return service.build_response(service.close(deal_id, body))


@router.post(
    "/{deal_id}/reopen",
    response_model=DealResponse,
    summary="Reopen a won or lost deal",
    description=(
        "It goes back to negotiation. A close date that has passed becomes 14 "
        "days from today. An onboarding it started stays."
    ),
    responses={**_NOT_FOUND, 400: {"description": "The deal is not closed"}},
)
def reopen_deal(deal_id: UUID, service: DealServiceDep) -> DealResponse:
    return service.build_response(service.reopen(deal_id))


@router.post(
    "/{deal_id}/park",
    response_model=DealResponse,
    summary="Move a deal to the future pipeline",
    responses={**_NOT_FOUND, 400: {"description": "Not open, or not a later date"}},
)
def park_deal(
    deal_id: UUID, body: DealParkRequest, service: DealServiceDep
) -> DealResponse:
    return service.build_response(service.park(deal_id, body.parked_until, body.note))


@router.post(
    "/{deal_id}/resume",
    response_model=DealResponse,
    summary="Bring a parked deal back",
    responses={**_NOT_FOUND, 400: {"description": "The deal is not parked"}},
)
def resume_deal(deal_id: UUID, service: DealServiceDep) -> DealResponse:
    return service.build_response(service.resume(deal_id))


@router.post(
    "/{deal_id}/quotes",
    response_model=QuoteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a quote from a deal (prefill flow)",
    description=(
        "Create a quote in the EXISTING quotes module, prefilled from the "
        "deal: customer from the deal, currency from the matching customer "
        "billing profile (defaulting to the deal currency), "
        "line prices derived server-side from the organisation's products catalogue "
        "(annual billing -15%, extra discount %), line tax treatment from "
        "the billing profile, reference from the existing reference "
        "sequence, and all totals/VAT computed by the existing document "
        "services. The created quote is linked via deal_id and survives "
        "deal closure unchanged."
    ),
    responses={
        201: {"description": "Quote created and linked to the deal"},
        400: {
            "description": ("Unknown catalog product, closed deal, or invalid dates")
        },
        404: {"description": "Deal or billing profile not found"},
    },
)
def create_deal_quote(
    deal_id: UUID,
    body: DealQuoteCreateRequest,
    service: DealQuoteServiceDep,
) -> QuoteResponse:
    """Create a quote from a deal via the existing quotes service."""
    quote = service.create_quote_for_deal(deal_id, body, user_id=service.actor_id)
    return QuoteResponse.model_validate(quote)


@router.post(
    "/{deal_id}/quotes/preview",
    response_model=DealQuotePreviewResponse,
    summary="Preview quote-builder pricing for a deal",
    description=(
        "Builder support (nothing persisted): per-line server-computed "
        "discounted per-user/month + list price, line totals with billing "
        "period, the totals block (subtotal, VAT line per the billing "
        "profile's tax treatment, grand total), the conversions row (the "
        "total in USD and KES) and the profile "
        "banner data. Totals are produced exclusively by the existing "
        "BaseDocumentService.calculate_totals delegation."
    ),
    responses={
        200: {"description": "Server-computed builder pricing"},
        400: {"description": "Unknown catalog product"},
        404: {"description": "Deal or billing profile not found"},
    },
)
def preview_deal_quote(
    deal_id: UUID,
    body: DealQuoteCreateRequest,
    service: DealQuoteServiceDep,
) -> DealQuotePreviewResponse:
    """Preview server-computed quote pricing for the builder."""
    return service.preview_quote_for_deal(deal_id, body)
