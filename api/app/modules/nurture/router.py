"""Future pipeline endpoints: planned deals, nurtured or parked."""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.common.dependencies import NurtureServiceDep
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.routing import CommitOnSuccessRoute
from app.constants.enums import PlannedDealTab
from app.modules.deals.schemas import DealResponse
from app.modules.nurture.schemas import (
    PlannedDealInput,
    PlannedDealResponse,
    PlannedDealSummary,
)

router = APIRouter(route_class=CommitOnSuccessRoute)

_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"description": "Planned deal not found"}
}

OwnerFilter = Annotated[UUID | None, Query(alias="ownerId")]
CompanyFilter = Annotated[UUID | None, Query(alias="companyId")]
SearchFilter = Annotated[
    str | None, Query(max_length=200, description="Title, company or reason")
]


@router.get(
    "",
    response_model=PaginatedResponse[PlannedDealResponse],
    summary="List planned deals",
    description=(
        "Soonest engage date first. `all`, `parked` and `nurture` leave out the "
        "ones moved to the pipeline."
    ),
)
def list_planned_deals(
    service: NurtureServiceDep,
    tab: PlannedDealTab = PlannedDealTab.ALL,
    owner_id: OwnerFilter = None,
    company_id: CompanyFilter = None,
    search: SearchFilter = None,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 10,
    with_total: Annotated[bool, Query(alias="withTotal")] = False,
) -> PaginatedResponse[PlannedDealResponse]:
    return service.list_planned(
        PaginationParams(page=page, per_page=per_page, with_total=with_total),
        tab=tab,
        owner_id=owner_id,
        company_id=company_id,
        search=search,
    )


@router.get(
    "/summary",
    response_model=PlannedDealSummary,
    summary="Future pipeline counts and estimates",
)
def get_summary(
    service: NurtureServiceDep,
    owner_id: OwnerFilter = None,
    company_id: CompanyFilter = None,
    search: SearchFilter = None,
) -> PlannedDealSummary:
    return service.summary(owner_id=owner_id, company_id=company_id, search=search)


@router.post(
    "",
    response_model=PlannedDealResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a planned deal",
    responses={404: {"description": "Company or owner not found"}},
)
def create_planned_deal(
    body: PlannedDealInput, service: NurtureServiceDep
) -> PlannedDealResponse:
    return service.build_response(service.create(body))


@router.get(
    "/{planned_id}",
    response_model=PlannedDealResponse,
    summary="Get a planned deal",
    responses=_NOT_FOUND,
)
def get_planned_deal(
    planned_id: UUID, service: NurtureServiceDep
) -> PlannedDealResponse:
    return service.build_response(service.get_by_id(planned_id))


@router.put(
    "/{planned_id}",
    response_model=PlannedDealResponse,
    summary="Change a planned deal",
    description="On one that holds a parked deal, the deal changes with it.",
    responses={
        **_NOT_FOUND,
        400: {"description": "Moved already, or fixed by the parked deal"},
        409: {"description": "Someone else changed it first"},
    },
)
def update_planned_deal(
    planned_id: UUID,
    body: PlannedDealInput,
    service: NurtureServiceDep,
    expected_version: Annotated[int, Query(alias="expectedVersion", ge=1)],
) -> PlannedDealResponse:
    return service.build_response(service.update(planned_id, body, expected_version))


@router.delete(
    "/{planned_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a planned deal",
    responses={**_NOT_FOUND, 400: {"description": "Moved, or holds a parked deal"}},
)
def delete_planned_deal(planned_id: UUID, service: NurtureServiceDep) -> None:
    service.delete(planned_id)


@router.post(
    "/{planned_id}/move",
    response_model=DealResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Move it to the pipeline",
    description=(
        "Opens a deal at Activation, expected to close in 60 days, and returns it. "
        "A parked deal returns to the stage it left instead."
    ),
    responses={
        **_NOT_FOUND,
        400: {"description": "Moved already, no owner, or the currency is off"},
    },
)
def move_planned_deal(planned_id: UUID, service: NurtureServiceDep) -> DealResponse:
    return service.build_moved(service.move(planned_id))
