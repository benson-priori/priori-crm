"""Sales Desk onboarding endpoints.

Winning a deal starts an onboarding; one can also be started by hand.
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, status

from app.common.dependencies import OnboardingServiceDep
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.routing import CommitOnSuccessRoute
from app.constants.enums import OnboardingTab
from app.modules.onboarding.schemas import (
    OnboardingResponse,
    OnboardingStart,
    OnboardingSummary,
    OnboardingTaskCreate,
    OnboardingTaskUpdate,
    OnboardingUpdate,
)

router = APIRouter(route_class=CommitOnSuccessRoute)

_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"description": "Onboarding not found"}
}
_DONE: dict[int | str, dict[str, Any]] = {
    400: {"description": "The onboarding is complete; reopen it first"}
}

OwnerFilter = Annotated[UUID | None, Query(alias="ownerId")]
CompanyFilter = Annotated[UUID | None, Query(alias="companyId")]
SearchFilter = Annotated[
    str | None, Query(max_length=200, description="Company or deal name")
]


@router.get(
    "",
    response_model=PaginatedResponse[OnboardingResponse],
    summary="List onboardings",
    description="Active ones by go-live date, then completed ones, latest first.",
)
def list_onboardings(
    service: OnboardingServiceDep,
    tab: OnboardingTab = OnboardingTab.ALL,
    owner_id: OwnerFilter = None,
    company_id: CompanyFilter = None,
    search: SearchFilter = None,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 10,
    with_total: Annotated[bool, Query(alias="withTotal")] = False,
) -> PaginatedResponse[OnboardingResponse]:
    return service.list_onboardings(
        PaginationParams(page=page, per_page=per_page, with_total=with_total),
        tab=tab,
        owner_id=owner_id,
        company_id=company_id,
        search=search,
    )


@router.get(
    "/summary", response_model=OnboardingSummary, summary="Onboarding header figures"
)
def get_summary(
    service: OnboardingServiceDep,
    owner_id: OwnerFilter = None,
    company_id: CompanyFilter = None,
    search: SearchFilter = None,
) -> OnboardingSummary:
    return service.summary(owner_id=owner_id, company_id=company_id, search=search)


@router.post(
    "",
    response_model=OnboardingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Start an onboarding",
    description=(
        "Copies the checklist in Settings and links the company's latest won deal. "
        "A company has one active onboarding at a time."
    ),
    responses={
        400: {"description": "One is under way, or the go-live is before the start"},
        404: {"description": "Company or owner not found"},
    },
)
def start_onboarding(
    body: OnboardingStart, service: OnboardingServiceDep
) -> OnboardingResponse:
    return service.build_response(service.start(body))


@router.get(
    "/{onboarding_id}",
    response_model=OnboardingResponse,
    summary="Get an onboarding",
    responses=_NOT_FOUND,
)
def get_onboarding(
    onboarding_id: UUID, service: OnboardingServiceDep
) -> OnboardingResponse:
    return service.build_response(service.get_by_id(onboarding_id))


@router.patch(
    "/{onboarding_id}",
    response_model=OnboardingResponse,
    summary="Change the owner, dates or notes",
    responses={
        **_NOT_FOUND,
        400: {"description": "The go-live is before the start"},
        409: {"description": "Someone else changed it first"},
    },
)
def update_onboarding(
    onboarding_id: UUID,
    body: OnboardingUpdate,
    service: OnboardingServiceDep,
    expected_version: Annotated[int, Query(alias="expectedVersion", ge=1)],
) -> OnboardingResponse:
    return service.build_response(service.update(onboarding_id, body, expected_version))


@router.post(
    "/{onboarding_id}/complete",
    response_model=OnboardingResponse,
    summary="Mark an onboarding complete",
    responses={**_NOT_FOUND, 400: {"description": "Already complete, or open tasks"}},
)
def complete_onboarding(
    onboarding_id: UUID, service: OnboardingServiceDep
) -> OnboardingResponse:
    return service.build_response(service.complete(onboarding_id))


@router.post(
    "/{onboarding_id}/reopen",
    response_model=OnboardingResponse,
    summary="Reopen a completed onboarding",
    responses={
        **_NOT_FOUND,
        400: {"description": "Not complete, or the company has another under way"},
    },
)
def reopen_onboarding(
    onboarding_id: UUID, service: OnboardingServiceDep
) -> OnboardingResponse:
    return service.build_response(service.reopen(onboarding_id))


@router.post(
    "/{onboarding_id}/tasks",
    response_model=OnboardingResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a task at the end",
    responses={**_NOT_FOUND, **_DONE},
)
def add_task(
    onboarding_id: UUID, body: OnboardingTaskCreate, service: OnboardingServiceDep
) -> OnboardingResponse:
    return service.build_response(service.add_task(onboarding_id, body.label))


@router.patch(
    "/{onboarding_id}/tasks/{task_id}",
    response_model=OnboardingResponse,
    summary="Tick a task off, mark it waiting, rename it or add a note",
    responses={404: {"description": "Onboarding or task not found"}, **_DONE},
)
def update_task(
    onboarding_id: UUID,
    task_id: UUID,
    body: OnboardingTaskUpdate,
    service: OnboardingServiceDep,
) -> OnboardingResponse:
    return service.build_response(service.update_task(onboarding_id, task_id, body))


@router.delete(
    "/{onboarding_id}/tasks/{task_id}",
    response_model=OnboardingResponse,
    summary="Remove a task; the last one stays",
    responses={
        404: {"description": "Onboarding or task not found"},
        400: {"description": "Complete, or it is the only task"},
    },
)
def remove_task(
    onboarding_id: UUID, task_id: UUID, service: OnboardingServiceDep
) -> OnboardingResponse:
    return service.build_response(service.remove_task(onboarding_id, task_id))
