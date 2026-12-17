"""Product API endpoints: the organisation's price catalogue.

Everyone signed in may read the catalogue; creating, changing, ordering,
deactivating and deleting products is for admins and managers, enforced by
a route-level dependency so it runs before the request body is read.
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.common.dependencies import ProductServiceDep, require_privileged
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.routing import CommitOnSuccessRoute
from app.modules.products.models import CATEGORY_MAX_LENGTH
from app.modules.products.schemas import (
    ProductCreate,
    ProductFilterParams,
    ProductOrder,
    ProductResponse,
    ProductStatusCounts,
    ProductUpdate,
)

router = APIRouter(route_class=CommitOnSuccessRoute)

CategoryFilter = Annotated[
    str | None,
    Query(max_length=CATEGORY_MAX_LENGTH, description="Only this category"),
]

# Declare /counts and /order before the /{product_id} routes: a literal path
# must be matched before the one that takes an id.


@router.get(
    "",
    response_model=PaginatedResponse[ProductResponse],
    summary="List products",
    description=(
        "Paginated catalogue in catalogue order (position, then name). Filter "
        "by status to drive the All / Active / Inactive tabs, and search the "
        "name and description."
    ),
)
def list_products(
    service: ProductServiceDep,
    page: Annotated[int, Query(ge=1, description="Page number (1-indexed)")] = 1,
    per_page: Annotated[
        int, Query(ge=1, le=100, description="Rows per page (a catalogue holds 100)")
    ] = 10,
    status_filter: Annotated[
        Literal["all", "active", "inactive"],
        Query(alias="status", description="active | inactive | all"),
    ] = "all",
    search: Annotated[
        str | None,
        Query(max_length=100, description="Search the name and description"),
    ] = None,
    category: CategoryFilter = None,
    with_total: Annotated[
        bool,
        Query(
            alias="withTotal",
            description="Include total/total_pages (runs a COUNT(*); off by default)",
        ),
    ] = False,
) -> PaginatedResponse[ProductResponse]:
    """List products with pagination, status filtering and search."""
    params = PaginationParams(page=page, per_page=per_page, with_total=with_total)
    filters = ProductFilterParams(
        status=None if status_filter == "all" else status_filter,
        search=search,
        category=category,
    )
    return service.list_products(params, filters)


@router.get(
    "/counts",
    response_model=ProductStatusCounts,
    summary="Get product counts",
    description=(
        "Counts for the All / Active / Inactive tabs. They follow the search "
        "box and the category, so the badges match the rows each tab would "
        "show. Also lists the categories to choose from."
    ),
)
def get_product_counts(
    service: ProductServiceDep,
    search: Annotated[
        str | None,
        Query(max_length=100, description="Search the name and description"),
    ] = None,
    category: CategoryFilter = None,
) -> ProductStatusCounts:
    """Get product counts by status."""
    return service.get_status_counts(search, category)


@router.put(
    "/order",
    response_model=list[ProductResponse],
    summary="Reorder the catalogue",
    description=(
        "Set the catalogue order. The body must list every product of the "
        "organisation, active or not, exactly once; positions become 1..n. "
        "A list that does not match (a product was added or deleted since "
        "the client loaded it) is a 409: reload and try again."
    ),
    responses={
        200: {"description": "The catalogue in its new order"},
        403: {"description": "Admins and managers only"},
        409: {"description": "The product list has changed"},
    },
    dependencies=[Depends(require_privileged())],
)
def reorder_products(
    body: ProductOrder, service: ProductServiceDep
) -> list[ProductResponse]:
    """Reorder every product in one transaction."""
    products = service.reorder(body.product_ids)
    return service.build_responses(products)


@router.post(
    "",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a product",
    description=(
        "Add an active product to the end of the catalogue. The name must be "
        "unique in the organisation, ignoring case; a catalogue holds at "
        "most 100 products."
    ),
    responses={
        201: {"description": "Product created"},
        403: {"description": "Admins and managers only"},
        409: {"description": "Duplicate name, or the catalogue is full"},
    },
    dependencies=[Depends(require_privileged())],
)
def create_product(body: ProductCreate, service: ProductServiceDep) -> ProductResponse:
    """Create a product."""
    return service.build_response(service.create(body))


@router.get(
    "/{product_id}",
    response_model=ProductResponse,
    summary="Get a product",
    responses={404: {"description": "Product not found"}},
)
def get_product(product_id: UUID, service: ProductServiceDep) -> ProductResponse:
    """Get a product by ID."""
    return service.build_response(service.get_by_id(product_id))


@router.put(
    "/{product_id}",
    response_model=ProductResponse,
    summary="Update a product",
    description=(
        "Partial update: only the fields sent change. Send the version you "
        "loaded as expectedVersion; if the product changed since, the "
        "request is a 409."
    ),
    responses={
        403: {"description": "Admins and managers only"},
        404: {"description": "Product not found"},
        409: {"description": "Stale version, or the name is taken"},
    },
    dependencies=[Depends(require_privileged())],
)
def update_product(
    product_id: UUID,
    body: ProductUpdate,
    service: ProductServiceDep,
    expected_version: Annotated[
        int,
        Query(
            alias="expectedVersion",
            description="The version the client loaded (optimistic locking)",
        ),
    ],
) -> ProductResponse:
    """Update a product."""
    return service.build_response(service.update(product_id, body, expected_version))


@router.post(
    "/{product_id}/activate",
    response_model=ProductResponse,
    summary="Activate a product",
    description="Make an inactive product available for new quotes again.",
    responses={
        400: {"description": "The product is already active"},
        403: {"description": "Admins and managers only"},
        404: {"description": "Product not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def activate_product(product_id: UUID, service: ProductServiceDep) -> ProductResponse:
    """Activate a product."""
    return service.build_response(service.activate(product_id))


@router.post(
    "/{product_id}/deactivate",
    response_model=ProductResponse,
    summary="Deactivate a product",
    description=(
        "Stop offering a product on new quotes. Quotes and invoices that "
        "already carry it keep it unchanged."
    ),
    responses={
        400: {"description": "The product is already inactive"},
        403: {"description": "Admins and managers only"},
        404: {"description": "Product not found"},
    },
    dependencies=[Depends(require_privileged())],
)
def deactivate_product(product_id: UUID, service: ProductServiceDep) -> ProductResponse:
    """Deactivate a product."""
    return service.build_response(service.deactivate(product_id))


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a product",
    description=(
        "Permanently delete a product. A product that a quote or invoice "
        "line refers to cannot be deleted (409): deactivate it instead."
    ),
    responses={
        204: {"description": "Product deleted"},
        403: {"description": "Admins and managers only"},
        404: {"description": "Product not found"},
        409: {"description": "The product is used on quotes or invoices"},
    },
    dependencies=[Depends(require_privileged())],
)
def delete_product(product_id: UUID, service: ProductServiceDep) -> None:
    """Delete a product nothing refers to."""
    service.delete(product_id)
