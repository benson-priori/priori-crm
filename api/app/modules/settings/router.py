"""Organisation settings and session-context API.

- ``/settings``: every section (Admin, Manager), save one section (per the
  section's roles), the change history (Admin), and the app icon.
- ``/me/context``: what every signed-in screen needs (any authenticated user).

Neither router is module-gated: settings are organisation infrastructure,
like ``/owner``.
"""

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import RedirectResponse, StreamingResponse

from app.common.dependencies import (
    OwnerServiceDep,
    SettingsServiceDep,
    require_privileged,
    require_role,
)
from app.common.routing import CommitOnSuccessRoute
from app.constants.enums import UserRole
from app.modules.settings.schemas import (
    PreferencesResponse,
    PreferencesUpdate,
    ProfileUpdate,
    SessionContext,
    SettingsHistoryPage,
    SettingsResponse,
    SettingsSectionState,
    SettingsSectionUpdate,
)

router = APIRouter(route_class=CommitOnSuccessRoute)
me_router = APIRouter(route_class=CommitOnSuccessRoute)


def _publish_version(request: Request, version: int) -> None:
    """Send the version this request saved, not the one read before it."""
    request.state.settings_version = version


@router.get(
    "",
    response_model=SettingsResponse,
    response_model_by_alias=True,
    summary="Get every organisation settings section",
    dependencies=[Depends(require_privileged())],
)
def get_settings(request: Request, service: SettingsServiceDep) -> SettingsResponse:
    """Resolved values, defaults and whether the caller may edit each section."""
    response = service.get_settings()
    _publish_version(request, response.settings_version)
    return response


@router.get(
    "/history",
    response_model=SettingsHistoryPage,
    response_model_by_alias=True,
    summary="List organisation settings changes, newest first",
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def get_settings_history(
    service: SettingsServiceDep,
    page: int = Query(1, ge=1, le=1000),
    per_page: int = Query(25, ge=1, le=100, alias="perPage"),
) -> SettingsHistoryPage:
    return service.history(page=page, per_page=per_page)


@router.put(
    "/{section}",
    response_model=SettingsSectionState,
    response_model_by_alias=True,
    summary="Save one organisation settings section",
    description=(
        "Fields left out keep their current values. A 422 lists each invalid "
        "field; a save that changes nothing records nothing."
    ),
    dependencies=[Depends(require_privileged())],
)
def save_settings_section(
    section: str,
    body: SettingsSectionUpdate,
    request: Request,
    service: SettingsServiceDep,
    owner: OwnerServiceDep,
) -> SettingsSectionState:
    state = service.save_section(section, body.value, note=body.note)
    _publish_version(request, owner.current_profile().settings_version)
    return state


@router.put(
    "/branding/icon",
    response_model=SettingsResponse,
    response_model_by_alias=True,
    summary="Upload or replace the app icon",
    description="PNG, JPEG or WebP. Shown as the browser tab icon.",
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def upload_app_icon(
    request: Request,
    service: SettingsServiceDep,
    owner: OwnerServiceDep,
    file: UploadFile = File(...),
) -> SettingsResponse:
    owner.upload_icon(file.file, file.filename or "icon", file.content_type or "")
    response = service.get_settings()
    _publish_version(request, response.settings_version)
    return response


@router.delete(
    "/branding/icon",
    response_model=SettingsResponse,
    response_model_by_alias=True,
    summary="Remove the app icon",
    dependencies=[Depends(require_role(UserRole.ADMIN))],
)
def remove_app_icon(
    request: Request, service: SettingsServiceDep, owner: OwnerServiceDep
) -> SettingsResponse:
    owner.remove_icon()
    response = service.get_settings()
    _publish_version(request, response.settings_version)
    return response


@router.get(
    "/branding/icon",
    summary="Serve the app icon",
    responses={
        200: {"content": {"image/png": {}}},
        302: {"description": "Redirect to a presigned URL (S3 backend)"},
        404: {"description": "No icon set"},
    },
)
def serve_app_icon(owner: OwnerServiceDep):
    download = owner.serve_icon()
    if download.presigned_url is not None:
        return RedirectResponse(url=download.presigned_url, status_code=302)
    return StreamingResponse(download.stream, media_type=download.media_type)


@me_router.get(
    "/context",
    response_model=SessionContext,
    response_model_by_alias=True,
    summary="Get the signed-in session context",
    description=(
        "The person, their organisation, its effective branding and formats, "
        "enabled modules and the settings version, in one read."
    ),
)
def get_session_context(
    request: Request, service: SettingsServiceDep
) -> SessionContext:
    context = service.context()
    _publish_version(request, context.settings_version)
    return context


@me_router.put(
    "/profile",
    response_model=SessionContext,
    response_model_by_alias=True,
    summary="Change your name",
)
def update_my_profile(
    body: ProfileUpdate, service: SettingsServiceDep
) -> SessionContext:
    service.update_profile(body.first_name, body.last_name)
    return service.context()


@me_router.put(
    "/avatar",
    response_model=SessionContext,
    response_model_by_alias=True,
    summary="Upload or replace your picture",
    description="PNG, JPEG or WebP.",
)
def upload_my_avatar(
    service: SettingsServiceDep, file: UploadFile = File(...)
) -> SessionContext:
    service.upload_avatar(file.file, file.filename or "avatar", file.content_type or "")
    return service.context()


@me_router.delete(
    "/avatar",
    response_model=SessionContext,
    response_model_by_alias=True,
    summary="Remove your picture",
)
def remove_my_avatar(service: SettingsServiceDep) -> SessionContext:
    service.remove_avatar()
    return service.context()


@me_router.get(
    "/avatar",
    summary="Serve your picture",
    responses={
        200: {"content": {"image/png": {}}},
        302: {"description": "Redirect to a presigned URL (S3 backend)"},
        404: {"description": "No picture set"},
    },
)
def serve_my_avatar(service: SettingsServiceDep):
    download = service.serve_avatar()
    if download.presigned_url is not None:
        return RedirectResponse(url=download.presigned_url, status_code=302)
    return StreamingResponse(download.stream, media_type=download.media_type)


@me_router.get(
    "/preferences",
    response_model=PreferencesResponse,
    response_model_by_alias=True,
    summary="Get your preferences",
    description=(
        "Your preferences, their defaults, which overrides your organisation "
        "currently ignores, and its own locale and time zone."
    ),
)
def get_my_preferences(service: SettingsServiceDep) -> PreferencesResponse:
    return service.get_preferences()


@me_router.put(
    "/preferences",
    response_model=PreferencesResponse,
    response_model_by_alias=True,
    summary="Save your preferences",
    description="Preferences left out keep their current values.",
)
def save_my_preferences(
    body: PreferencesUpdate, service: SettingsServiceDep
) -> PreferencesResponse:
    return service.save_preferences(body.value)
