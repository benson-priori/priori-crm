"""Sales Desk companies API."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.common.dependencies import CompanyServiceDep, require_module
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.routing import CommitOnSuccessRoute
from app.constants.enums import CompanyStatus, ModuleKey
from app.modules.companies.schemas import (
    CompanyCounts,
    CompanyCreate,
    CompanyCustomerLink,
    CompanyDetailResponse,
    CompanyResponse,
    CompanyUpdate,
)

router = APIRouter(route_class=CommitOnSuccessRoute)

OwnerFilter = Annotated[
    UUID | None, Query(alias="ownerId", description="Only this rep's companies")
]
SearchFilter = Annotated[
    str | None, Query(description="Name, industry, contact, email or tenant")
]


@router.post(
    "",
    response_model=CompanyDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a company",
    description=(
        "Adds a company to the Sales Desk. It is not a customer until it is "
        "linked to one; send `customerId` for a company that already is, and "
        "whatever is left out is copied from the customer."
    ),
    responses={
        404: {"description": "Owner or customer not found"},
        409: {"description": "The name, or the customer, is already taken"},
    },
)
def create_company(
    body: CompanyCreate, service: CompanyServiceDep
) -> CompanyDetailResponse:
    return service.build_detail(service.create(body))


@router.get(
    "",
    response_model=PaginatedResponse[CompanyResponse],
    summary="List companies",
    description="Companies by name, with their status and open pipeline.",
)
def list_companies(
    service: CompanyServiceDep,
    page: Annotated[int, Query(ge=1)] = 1,
    per_page: Annotated[int, Query(ge=1, le=100)] = 25,
    company_status: Annotated[CompanyStatus | None, Query(alias="status")] = None,
    owner_id: OwnerFilter = None,
    search: SearchFilter = None,
    customer_id: Annotated[
        UUID | None,
        Query(alias="customerId", description="The company of this customer"),
    ] = None,
    with_total: Annotated[
        bool, Query(alias="withTotal", description="Include the total count")
    ] = False,
) -> PaginatedResponse[CompanyResponse]:
    return service.list_companies(
        PaginationParams(page=page, per_page=per_page, with_total=with_total),
        status=company_status,
        owner_id=owner_id,
        search=search,
        customer_id=customer_id,
    )


@router.get(
    "/counts",
    response_model=CompanyCounts,
    summary="Count companies by status",
)
def count_companies(
    service: CompanyServiceDep,
    owner_id: OwnerFilter = None,
    search: SearchFilter = None,
) -> CompanyCounts:
    return service.counts(owner_id, search)


@router.get(
    "/{company_id}",
    response_model=CompanyDetailResponse,
    summary="Get a company",
    responses={404: {"description": "Company not found"}},
)
def get_company(company_id: UUID, service: CompanyServiceDep) -> CompanyDetailResponse:
    return service.build_detail(service.get_by_id(company_id))


@router.put(
    "/{company_id}",
    response_model=CompanyDetailResponse,
    summary="Change a company",
    description=(
        "Changes only the fields sent. The currency is locked once the company "
        "has a deal. The linked customer is not changed."
    ),
    responses={
        400: {"description": "The currency is locked or not turned on"},
        404: {"description": "Company or owner not found"},
        409: {"description": "Name taken, or someone else changed the company"},
    },
)
def update_company(
    company_id: UUID,
    body: CompanyUpdate,
    service: CompanyServiceDep,
    expected_version: Annotated[int, Query(alias="expectedVersion")],
) -> CompanyDetailResponse:
    return service.build_detail(service.update(company_id, body, expected_version))


@router.put(
    "/{company_id}/customer",
    response_model=CompanyDetailResponse,
    summary="Link a company to a customer",
    description=(
        "Links the company to a Business Central customer, or removes the link "
        "with null. Changing or removing a link takes an admin or a manager."
    ),
    dependencies=[Depends(require_module(ModuleKey.CUSTOMERS))],
    responses={
        403: {"description": "Not allowed to change an existing link"},
        404: {"description": "Company or customer not found"},
        409: {"description": "The customer is linked to another company"},
    },
)
def link_company_customer(
    company_id: UUID, body: CompanyCustomerLink, service: CompanyServiceDep
) -> CompanyDetailResponse:
    return service.build_detail(service.link_customer(company_id, body.customer_id))
