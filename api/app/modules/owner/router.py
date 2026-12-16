"""Owner / document-header API.

GET/PUT the single live owner profile, plus logo upload/remove/serve. Reads
require authentication; profile and logo writes require an elevated role
since this is an organisation-wide setting.
"""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from fastapi.responses import RedirectResponse, StreamingResponse

from app.common.dependencies import (
    OrganisationsServiceDep,
    OwnerServiceDep,
    require_role,
)
from app.common.reporting_time import reporting_date, reporting_timezone
from app.common.routing import CommitOnSuccessRoute
from app.constants.enums import UserRole
from app.modules.owner.schemas import (
    ModuleSettingsResponse,
    OrganisationDetails,
    OrganisationSelfCreate,
    OrganisationSummary,
    OwnerProfileResponse,
    OwnerProfileUpdate,
    SalesPricingSettings,
)
from app.modules.owner.service import LogoDownload

router = APIRouter(route_class=CommitOnSuccessRoute)

_WRITE_ROLES = (UserRole.MANAGER, UserRole.ADMIN)

_LOGO_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {"content": {"application/octet-stream": {}}},
    302: {"description": "Redirect to a presigned URL (S3 backend)"},
    404: {"description": "No logo set"},
}


def _image_response(download: LogoDownload) -> Response:
    """The image itself, or a redirect to where the storage serves it."""
    if download.presigned_url is not None:
        return RedirectResponse(
            url=download.presigned_url, status_code=status.HTTP_302_FOUND
        )
    return StreamingResponse(download.stream, media_type=download.media_type)


def _to_response(profile, service) -> OwnerProfileResponse:
    return OwnerProfileResponse(
        id=profile.id,
        slug=profile.slug,
        status=profile.status,
        enabled_modules=service.enabled_modules_map(),
        full_name=profile.full_name,
        location_watermark=profile.location_watermark,
        address=profile.address,
        city=profile.city,
        email=profile.email,
        phone=profile.phone,
        vat_enabled=profile.vat_enabled,
        vat_rate=profile.vat_rate,
        tax_pin=profile.tax_pin,
        website=profile.website,
        has_logo=bool(profile.logo_storage_key),
        updated_at=profile.updated_at,
        reporting_timezone=reporting_timezone().key,
        reporting_date=reporting_date().isoformat(),
    )


@router.get("", response_model=OwnerProfileResponse, summary="Get the owner profile")
def get_owner_profile(service: OwnerServiceDep) -> OwnerProfileResponse:
    """Return the organisation's profile."""
    return _to_response(service.current_profile(), service)


@router.get(
    "/settings/sales-pricing",
    response_model=SalesPricingSettings,
    summary="Get the Sales Desk pricing settings + price list",
    description=(
        "The documented price-list source for the Quotes & pricing UI "
        "(issue #44): the organisation's active products (Products catalogue) with server-derived "
        "Annual/seat (monthly x 12 at list) and 10-seat ARR (monthly x 12 "
        "x 10) columns, the annual billing discount applied by the quote "
        "builder, and the display-only FX conventions (units per 1 USD) "
        "behind USD-equivalent totals and the conversions row. All values "
        "are decimal strings."
    ),
    responses={200: {"description": "Sales pricing settings + price list"}},
)
def get_sales_pricing_settings(service: OwnerServiceDep) -> SalesPricingSettings:
    """Return the org sales pricing settings and derived price list."""
    return service.sales_pricing_settings()


@router.get(
    "/modules",
    response_model=ModuleSettingsResponse,
    summary="List every module with its effective entitlement state (read-only)",
    description=(
        "Per-owner module entitlements: every ModuleKey with its RESOLVED "
        "enabled state (missing override row = enabled) and whether it is "
        "essential (never disableable). Admin only, READ-ONLY: entitlements "
        "are granted by the platform operator via the /platform API "
        "(ADR-0011); there is no tenant-facing write."
    ),
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def list_module_settings(service: OwnerServiceDep) -> ModuleSettingsResponse:
    """Return the effective entitlement state of every module (admin only)."""
    return ModuleSettingsResponse(modules=service.module_settings())


@router.put(
    "",
    response_model=OwnerProfileResponse,
    summary="Update the owner profile",
    dependencies=[Depends(require_role(*_WRITE_ROLES))],
)
def update_owner_profile(
    body: OwnerProfileUpdate,
    service: OwnerServiceDep,
) -> OwnerProfileResponse:
    """Update the live owner profile. Does not affect already-issued documents."""
    return _to_response(service.update(body), service)


@router.put(
    "/logo",
    response_model=OwnerProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Upload / replace the owner logo",
    dependencies=[Depends(require_role(*_WRITE_ROLES))],
)
def upload_owner_logo(
    service: OwnerServiceDep,
    file: UploadFile = File(...),
) -> OwnerProfileResponse:
    """Validate and store a logo, replacing any existing one."""
    mime_type = file.content_type or "application/octet-stream"
    profile = service.upload_logo(file.file, file.filename or "logo", mime_type)
    return _to_response(profile, service)


@router.delete(
    "/logo",
    response_model=OwnerProfileResponse,
    summary="Remove the owner logo",
    dependencies=[Depends(require_role(*_WRITE_ROLES))],
)
def remove_owner_logo(service: OwnerServiceDep) -> OwnerProfileResponse:
    """Remove the current logo."""
    return _to_response(service.remove_logo(), service)


@router.get(
    "/organisations",
    response_model=list[OrganisationDetails],
    summary="List the organisations you run, with their details",
    description=(
        "Admins only, and only the organisations the caller is an admin of. "
        "The ones they belong to with another role are in GET /me/context, "
        "by name."
    ),
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def list_organisations(
    service: OrganisationsServiceDep,
) -> list[OrganisationDetails]:
    return service.list_administered()


@router.get(
    "/organisations/{organisation_id}/logo",
    summary="Serve the logo of an organisation you run",
    responses=_LOGO_RESPONSES,
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def serve_organisation_logo(
    organisation_id: uuid.UUID, service: OrganisationsServiceDep
):
    return _image_response(service.serve_logo(organisation_id))


@router.post(
    "/organisations",
    response_model=OrganisationSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Add an organisation you will run",
    description=(
        "Admins only. Creates an empty organisation (own books, branding and "
        "document numbers starting at 1) with the caller as its admin. Names "
        "are unique, ignoring case. Switch to it with "
        "POST /auth/switch-organisation."
    ),
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def create_organisation(
    body: OrganisationSelfCreate, service: OrganisationsServiceDep
) -> OrganisationSummary:
    return service.create(body)


@router.delete(
    "/organisations/{organisation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove an organisation you run",
    description=(
        "Admins of the target organisation only, and never the organisation "
        "the request acts in. Removal hides the organisation and keeps all "
        "its records; the platform operator can restore it."
    ),
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def remove_organisation(
    organisation_id: uuid.UUID, service: OrganisationsServiceDep
) -> Response:
    service.remove(organisation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/logo", summary="Serve the owner logo", responses=_LOGO_RESPONSES)
def serve_owner_logo(service: OwnerServiceDep):
    """Stream the logo binary (or redirect to a presigned URL on S3).

    All storage access lives behind the service's public ``serve_logo`` API,
    so the router never depends on the storage backend.
    """
    return _image_response(service.serve_logo())
