"""Platform-operator (super admin) API (ADR-0011, ADR-0015).

Restricted to the PLATFORM_OPERATOR role:

- organisations: list them with member counts, create one with its first
  admin, rename it, change its slug, suspend or reactivate it;
- module entitlements per organisation (commercial grants made by the
  platform; organisations see them read-only);
- the audit trail across organisations.

The operator never reads an organisation's business records. No
``require_module`` gate: platform administration is infrastructure and must
keep working even when every toggleable module is disabled.
"""

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.common.dependencies import OwnerServiceDep, PlatformServiceDep, require_role
from app.common.routing import CommitOnSuccessRoute
from app.constants.enums import ModuleKey, UserRole
from app.modules.owner.schemas import (
    ModuleSettingsResponse,
    ModuleSettingState,
    ModuleSettingUpdate,
    PlatformOwnersResponse,
    PlatformOwnerSummary,
)
from app.modules.platform.schemas import (
    OrganisationCreate,
    OrganisationUpdate,
    PlatformAuditPage,
)

router = APIRouter(
    route_class=CommitOnSuccessRoute,
    dependencies=[Depends(require_role(UserRole.PLATFORM_OPERATOR))],
)


@router.get(
    "/owners",
    response_model=PlatformOwnersResponse,
    response_model_by_alias=True,
    summary="List every organisation (platform operator only)",
    description=(
        "Name, slug, status and member and admin counts of every "
        "organisation. The operator role carries no access to business data."
    ),
    responses={403: {"description": "Caller is not a platform operator"}},
)
def list_owners(service: PlatformServiceDep) -> PlatformOwnersResponse:
    """Return every organisation for the operator console."""
    return PlatformOwnersResponse(owners=service.organisations())


@router.post(
    "/owners",
    response_model=PlatformOwnerSummary,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    summary="Create an organisation and invite its first admin",
    description=(
        "The admin is emailed an invitation (a sign-in link when the address "
        "already has an account). 409 when the slug is taken."
    ),
    responses={
        403: {"description": "Caller is not a platform operator"},
        409: {"description": "Slug already taken, or the email cannot join"},
    },
)
def create_owner(
    body: OrganisationCreate, service: PlatformServiceDep
) -> PlatformOwnerSummary:
    return service.create(body)


@router.patch(
    "/owners/{owner_id}",
    response_model=PlatformOwnerSummary,
    response_model_by_alias=True,
    summary="Rename, re-slug, suspend or reactivate an organisation",
    description=(
        "Suspending refuses the organisation's members at their next request "
        "until it is reactivated. Every change is audited."
    ),
    responses={
        403: {"description": "Caller is not a platform operator"},
        404: {"description": "Unknown organisation"},
        409: {"description": "Slug already taken"},
    },
)
def update_owner(
    owner_id: uuid.UUID, body: OrganisationUpdate, service: PlatformServiceDep
) -> PlatformOwnerSummary:
    return service.update(owner_id, body)


@router.get(
    "/audit",
    response_model=PlatformAuditPage,
    response_model_by_alias=True,
    summary="List audited actions across organisations, newest first",
    responses={403: {"description": "Caller is not a platform operator"}},
)
def list_audit(
    service: PlatformServiceDep,
    organisation_id: uuid.UUID | None = Query(None, alias="organisationId"),
    page: int = Query(1, ge=1, le=10000),
    per_page: int = Query(25, ge=1, le=100, alias="perPage"),
) -> PlatformAuditPage:
    return service.audit(organisation_id=organisation_id, page=page, per_page=per_page)


@router.get(
    "/owners/{owner_id}/modules",
    response_model=ModuleSettingsResponse,
    summary="List one owner's module entitlements (platform operator only)",
    description=(
        "Every ModuleKey with its RESOLVED enabled state for the given "
        "owner (missing override row = enabled) and whether it is "
        "essential (never disableable)."
    ),
    responses={
        403: {"description": "Caller is not a platform operator"},
        404: {"description": "Unknown owner id"},
    },
)
def list_owner_module_settings(
    owner_id: uuid.UUID,
    service: OwnerServiceDep,
) -> ModuleSettingsResponse:
    """Return the effective entitlement state of every module for one owner."""
    return ModuleSettingsResponse(modules=service.module_settings_for_owner(owner_id))


@router.patch(
    "/owners/{owner_id}/modules/{module_key}",
    response_model=ModuleSettingState,
    summary="Grant or revoke one module for one owner (platform operator only)",
    description=(
        "Upsert the per-owner override for one toggleable module. Disabling "
        "an essential module (auth, owner, health, dashboard) returns 422. "
        "Unknown owner ids return 404 — an owner profile is never created "
        "implicitly. Every change is audited."
    ),
    responses={
        403: {"description": "Caller is not a platform operator"},
        404: {"description": "Unknown owner id"},
        422: {"description": "Unknown module key, or essential module"},
    },
)
def update_owner_module_setting(
    owner_id: uuid.UUID,
    module_key: ModuleKey,
    body: ModuleSettingUpdate,
    service: OwnerServiceDep,
) -> ModuleSettingState:
    """Enable/disable one module for one owner (platform operator only)."""
    return service.set_module_enabled_for_owner(owner_id, module_key, body.enabled)
