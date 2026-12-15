"""Organisation settings: read, save, history and the session context."""

import logging
from typing import Any

from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.common.currencies import currencies_in_use
from app.common.exceptions import (
    ForbiddenException,
    NotFoundException,
    ValidationException,
    humanize_validation_errors,
)
from app.constants.enums import UserRole
from app.modules.settings import cache
from app.modules.settings.models import (
    OrganisationSetting,
    OrganisationSettingsHistory,
    UserPreference,
)
from app.modules.settings.preferences import (
    LANDING_PAGES,
    UserPreferences,
    screen_formats,
)
from app.modules.settings.schemas import (
    ContextMembership,
    ContextOrganisation,
    ContextUser,
    PreferenceLocks,
    PreferencesResponse,
    SessionContext,
    SettingsActor,
    SettingsHistoryEntry,
    SettingsHistoryPage,
    SettingsResponse,
    SettingsSectionState,
)
from app.modules.settings.sections import (
    SECTIONS,
    CurrencySettings,
    MoneySettings,
    model_overrides,
    overrides_for,
    resolve_model,
    resolve_section,
)

logger = logging.getLogger(__name__)

# History rows written for owner-profile changes carry these section keys.
# Titles for every key that can appear in the history.
HISTORY_TITLES: dict[str, str] = {
    **{key: spec.title for key, spec in SECTIONS.items()},
    "organisation": "Organisation profile",
    "logo": "Logo",
    "icon": "App icon",
    "members": "Members",
}


class SettingsService:
    """Settings of the organisation in scope, and the person's preferences."""

    def __init__(self, db: Session, current_user=None) -> None:
        self._db = db
        self._current_user = current_user

    # Reading

    def _profile(self):
        from app.modules.owner.service import OwnerService

        return OwnerService(self._db, current_user=self._current_user).current_profile()

    def _role(self) -> UserRole | None:
        role = getattr(self._current_user, "role", None)
        try:
            return UserRole(role) if role else None
        except ValueError:
            return None

    def _can_edit(self, key: str) -> bool:
        return self._role() in SECTIONS[key].write_roles

    def _stored(self, owner_profile_id) -> dict[str, dict[str, Any]]:
        rows = self._db.query(OrganisationSetting).filter(
            OrganisationSetting.owner_profile_id == owner_profile_id
        )
        return {row.section: row.value for row in rows}

    def _section_state(self, key: str, stored: dict | None) -> SettingsSectionState:
        spec = SECTIONS[key]
        resolved = resolve_section(key, stored)
        return SettingsSectionState(
            key=key,
            title=spec.title,
            value=resolved.model_dump(mode="json", by_alias=True),
            defaults=spec.model().model_dump(mode="json", by_alias=True),
            can_edit=self._can_edit(key),
        )

    def section(self, key: str) -> SettingsSectionState:
        """One section with its defaults, for a screen outside Settings."""
        profile = self._profile()
        row = self._db.get(OrganisationSetting, (profile.id, key))
        return self._section_state(key, row.value if row else None)

    def get_settings(self) -> SettingsResponse:
        profile = self._profile()
        stored = self._stored(profile.id)
        return SettingsResponse(
            settings_version=profile.settings_version,
            sections=[self._section_state(key, stored.get(key)) for key in SECTIONS],
            has_logo=bool(profile.logo_storage_key),
            has_icon=bool(profile.icon_storage_key),
        )

    # Saving

    def save_section(
        self, key: str, value: dict[str, Any], note: str | None = None
    ) -> SettingsSectionState:
        """Validate and save one section; a save that changes nothing records nothing."""
        spec = SECTIONS.get(key)
        if spec is None:
            raise NotFoundException(
                detail="Unknown settings section", resource="settings"
            )
        if not self._can_edit(key):
            raise ForbiddenException(
                detail="You do not have permission to change these settings.",
                required_permission="/".join(sorted(r.value for r in spec.write_roles)),
            )

        profile = self._profile()
        row = self._db.get(OrganisationSetting, (profile.id, key))
        current = resolve_section(key, row.value if row else None)
        # Accept a partial section: the fields sent replace the current ones.
        candidate = {**current.model_dump(by_alias=True), **value}
        if key == "sales_desk":
            # The server owns the onboarding version (see _next_template_version).
            candidate["onboardingTemplateVersion"] = current.onboarding_template_version
        try:
            updated = spec.model.model_validate(candidate)
        except ValidationError as exc:
            errors = humanize_validation_errors(
                [
                    {**e, "loc": ("value", *e["loc"])}
                    for e in jsonable_encoder(exc.errors())
                ]
            )
            raise ValidationException(
                detail=errors[0]["message"]
                if errors
                else "Check the settings you entered.",
                errors=errors,
            ) from exc
        if key == "sales_desk" and updated.onboarding_tasks != current.onboarding_tasks:
            # Each checklist records the version it was created from, so the
            # version moves with every change of tasks (never reused).
            updated = updated.model_copy(
                update={
                    "onboarding_template_version": current.onboarding_template_version
                    + 1
                }
            )

        if isinstance(updated, MoneySettings | CurrencySettings):
            self._check_currencies(updated, profile.id)

        before = current.model_dump(mode="json", by_alias=True)
        after = updated.model_dump(mode="json", by_alias=True)
        if before == after:
            return self._section_state(key, row.value if row else None)

        # Store only what differs from the defaults; back at the defaults, no row.
        overrides = overrides_for(key, updated)
        if overrides and row is None:
            row = OrganisationSetting(
                owner_profile_id=profile.id, section=key, value=overrides
            )
            self._db.add(row)
        elif overrides:
            row.value = overrides
        elif row is not None:
            self._db.delete(row)
        if overrides:
            row.updated_by = getattr(self._current_user, "id", None)

        changed = [f for f in after if before.get(f) != after.get(f)]
        self.record_changes(
            [
                (
                    key,
                    {f: before[f] for f in changed},
                    {f: after[f] for f in changed},
                )
            ],
            note=note,
        )
        logger.info("Organisation settings saved", extra={"section": key})
        return self._section_state(key, overrides or None)

    def _check_currencies(
        self, updated: MoneySettings | CurrencySettings, owner_profile_id: Any
    ) -> None:
        """What neither section can check alone.

        The reporting currency stays turned on, and a currency something uses
        stays listed: reports still need its rate.
        """
        resolved = cache.load(self._db, owner_profile_id)
        money, currencies = resolved.money, resolved.currencies
        if isinstance(updated, MoneySettings):
            money, field = updated, "value.reportingCurrency"
        else:
            removed = set(currencies.codes) - set(updated.codes)
            currencies, field = updated, "value.currencies"
            if used := currencies_in_use(self._db, removed):
                message = (
                    f"{', '.join(used)} cannot be removed while records use it. "
                    "Turn it off instead."
                )
                raise ValidationException(
                    detail=message,
                    errors=[{"field": field, "reason": "in_use", "message": message}],
                )
        if money.reporting_currency not in currencies.enabled_codes:
            message = (
                f"Reports open in {money.reporting_currency}, so it has to be "
                "turned on. Choose another reporting currency in Money and tax, "
                "or turn it on in Currencies."
            )
            raise ValidationException(
                detail=message,
                errors=[{"field": field, "reason": "not_enabled", "message": message}],
            )

    def record_changes(
        self,
        changes: list[tuple[str, dict | None, dict | None]],
        note: str | None = None,
    ) -> int:
        """Bump the settings version once and record each change.

        Used by the section save above and by the owner profile, logo and
        icon writes, so every change that affects what people see is in the
        history and reaches open tabs through ``X-Settings-Version``.
        """
        from sqlalchemy import update
        from sqlalchemy.orm.attributes import set_committed_value

        from app.common.audit import record_audit_event
        from app.modules.owner.models import OwnerProfile

        if not changes:
            return self._profile().settings_version
        profile = self._profile()
        # Incremented in SQL: the row lock serialises two admins saving at
        # once, so every change gets its own version.
        version = self._db.execute(
            update(OwnerProfile)
            .where(OwnerProfile.id == profile.id)
            .values(settings_version=OwnerProfile.settings_version + 1)
            .returning(OwnerProfile.settings_version)
            .execution_options(synchronize_session=False)
        ).scalar_one()
        set_committed_value(profile, "settings_version", version)
        actor_id = getattr(self._current_user, "id", None)
        for section, before, after in changes:
            self._db.add(
                OrganisationSettingsHistory(
                    owner_profile_id=profile.id,
                    section=section,
                    settings_version=profile.settings_version,
                    before=jsonable_encoder(before),
                    after=jsonable_encoder(after),
                    note=(note or "").strip() or None,
                    actor_id=actor_id,
                )
            )
            record_audit_event(
                self._db,
                actor_id=actor_id,
                entity_type="organisation_settings",
                entity_id=profile.id,
                action="settings_updated",
                before={"section": section, "value": jsonable_encoder(before)},
                after={"section": section, "value": jsonable_encoder(after)},
            )
        self._db.flush()
        cache.invalidate()
        return profile.settings_version

    # History

    def history(self, page: int = 1, per_page: int = 25) -> SettingsHistoryPage:
        from app.modules.auth.models import User

        profile = self._profile()
        rows = (
            self._db.query(OrganisationSettingsHistory, User)
            .outerjoin(User, User.id == OrganisationSettingsHistory.actor_id)
            .filter(OrganisationSettingsHistory.owner_profile_id == profile.id)
            .order_by(
                OrganisationSettingsHistory.created_at.desc(),
                OrganisationSettingsHistory.settings_version.desc(),
            )
            .offset((page - 1) * per_page)
            .limit(per_page + 1)
            .all()
        )
        items = [
            SettingsHistoryEntry(
                id=entry.id,
                section=entry.section,
                section_title=HISTORY_TITLES.get(entry.section, entry.section),
                settings_version=entry.settings_version,
                before=entry.before,
                after=entry.after,
                note=entry.note,
                actor=(
                    SettingsActor(
                        id=user.id, name=f"{user.first_name} {user.last_name}".strip()
                    )
                    if user is not None
                    else None
                ),
                created_at=entry.created_at,
            )
            for entry, user in rows[:per_page]
        ]
        return SettingsHistoryPage(
            items=items, page=page, per_page=per_page, has_next=len(rows) > per_page
        )

    # Personal preferences

    def _preferences(self) -> UserPreferences:
        row = self._db.get(UserPreference, self._current_user.id)
        return resolve_model(UserPreferences, row.value if row else None)

    def _memberships(self) -> list[ContextMembership]:
        from app.common import tenancy
        from app.modules.auth.service import organisation_options

        current = tenancy.organisation_id(self._db)
        return [
            ContextMembership(
                id=option.id,
                slug=option.slug,
                name=option.name,
                role=option.role,
                current=option.id == current,
            )
            for option in organisation_options(self._db, self._current_user.id)
        ]

    def get_preferences(self) -> PreferencesResponse:
        prefs = self._preferences()
        org_locale = cache.load(self._db).locale
        return PreferencesResponse(
            organisations=self._memberships(),
            value=prefs.model_dump(mode="json", by_alias=True),
            defaults=UserPreferences().model_dump(mode="json", by_alias=True),
            locked=PreferenceLocks(
                locale=not org_locale.allow_locale_override,
                time_zone=not org_locale.allow_time_zone_override,
            ),
            organisation={
                "locale": org_locale.locale,
                "timeZone": org_locale.time_zone,
            },
            landing_pages=list(LANDING_PAGES),
        )

    def save_preferences(self, value: dict[str, Any]) -> PreferencesResponse:
        """Save the person's preferences (partial); only the changed ones are stored."""
        current = self._preferences()
        try:
            updated = UserPreferences.model_validate(
                {**current.model_dump(by_alias=True), **value}
            )
        except ValidationError as exc:
            errors = humanize_validation_errors(
                [
                    {**e, "loc": ("value", *e["loc"])}
                    for e in jsonable_encoder(exc.errors())
                ]
            )
            raise ValidationException(
                detail=errors[0]["message"]
                if errors
                else "Check the preferences you entered.",
                errors=errors,
            ) from exc
        if updated.default_organisation_id is not None and all(
            m.id != updated.default_organisation_id for m in self._memberships()
        ):
            message = "Choose one of your organisations."
            raise ValidationException(
                detail=message,
                errors=[
                    {
                        "field": "value.defaultOrganisationId",
                        "reason": "not_a_member",
                        "message": message,
                    }
                ],
            )
        overrides = model_overrides(updated)
        row = self._db.get(UserPreference, self._current_user.id)
        if overrides and row is None:
            self._db.add(UserPreference(user_id=self._current_user.id, value=overrides))
        elif overrides:
            row.value = overrides
        elif row is not None:
            self._db.delete(row)
        self._db.flush()
        return self.get_preferences()

    # Your profile

    def _me(self):
        from app.modules.auth.models import User

        return self._db.get(User, self._current_user.id)

    def update_profile(self, first_name: str, last_name: str) -> None:
        user = self._me()
        user.first_name = first_name
        user.last_name = last_name
        self._db.flush()

    def upload_avatar(self, file_obj, filename: str, content_type: str) -> None:
        """Store a PNG, JPEG or WebP picture, replacing the previous one."""
        import secrets

        from app.common.storage_tx import schedule_delete_on_commit
        from app.common.uploads import validate_upload
        from app.lib.storage import storage_service
        from app.modules.owner.service import RASTER_IMAGE_TYPES

        safe_basename, ext, _size = validate_upload(
            file_obj, filename or "avatar", content_type or "application/octet-stream"
        )
        if ext.lower().lstrip(".") not in RASTER_IMAGE_TYPES:
            raise ValidationException(
                detail="Upload your picture as a PNG, JPEG or WebP image.",
                errors=[{"field": "file", "reason": "unsupported_image_type"}],
            )
        user = self._me()
        new_key = storage_service.upload_file(
            file_obj,
            f"users/{user.id}/avatar",
            f"{secrets.token_hex(8)}_{safe_basename}",
        )
        old_key = user.avatar_storage_key
        user.avatar_storage_key = new_key
        self._db.flush()
        if old_key and old_key != new_key:
            schedule_delete_on_commit(self._db, storage_service, old_key)

    def remove_avatar(self) -> None:
        from app.common.storage_tx import schedule_delete_on_commit
        from app.lib.storage import storage_service

        user = self._me()
        old_key = user.avatar_storage_key
        user.avatar_storage_key = None
        self._db.flush()
        if old_key:
            schedule_delete_on_commit(self._db, storage_service, old_key)

    def serve_avatar(self):
        """Your picture, as a presigned URL or a stream; 404 when none is set."""
        from app.lib.storage import storage_service
        from app.modules.owner.service import RASTER_IMAGE_TYPES, LogoDownload

        key = self._me().avatar_storage_key
        if not key:
            raise NotFoundException(detail="No picture set", resource="avatar")
        presigned = storage_service.presigned_url(key)
        if presigned:
            return LogoDownload(presigned_url=presigned)
        extension = key.rsplit(".", 1)[-1].lower() if "." in key else ""
        return LogoDownload(
            stream=storage_service.download_stream(key),
            media_type=RASTER_IMAGE_TYPES.get(extension, "application/octet-stream"),
        )

    # Session context

    def context(self) -> SessionContext:
        """What every signed-in screen needs, in one read."""
        from app.common.reporting_time import reporting_date
        from app.modules.owner.service import OwnerService

        owner_service = OwnerService(self._db, current_user=self._current_user)
        profile = owner_service.current_profile()
        resolved = cache.load(self._db, profile.id)
        prefs = self._preferences()
        user = self._current_user
        return SessionContext(
            user=ContextUser(
                id=user.id,
                email=user.email,
                first_name=user.first_name,
                last_name=user.last_name,
                role=user.role,
                has_avatar=bool(getattr(user, "avatar_storage_key", None)),
                avatar_revision=(
                    user.updated_at.isoformat()
                    if getattr(user, "updated_at", None)
                    else None
                ),
            ),
            organisations=self._memberships(),
            organisation=ContextOrganisation(
                id=profile.id,
                slug=profile.slug,
                name=profile.full_name,
                display_name=resolved.display_name,
                has_logo=bool(profile.logo_storage_key),
                has_icon=bool(profile.icon_storage_key),
                branding_revision=(
                    profile.updated_at.isoformat() if profile.updated_at else None
                ),
            ),
            settings_version=profile.settings_version,
            branding=resolved.branding.model_dump(mode="json", by_alias=True),
            colours=resolved.colours.model_dump(mode="json", by_alias=True),
            locale=resolved.locale.model_dump(mode="json", by_alias=True),
            documents=resolved.documents.model_dump(mode="json", by_alias=True),
            money=resolved.money.model_dump(mode="json", by_alias=True),
            currencies=resolved.currencies.model_dump(mode="json", by_alias=True),
            preferences=prefs.model_dump(mode="json", by_alias=True),
            screen=screen_formats(resolved.locale, prefs),
            enabled_modules=owner_service.enabled_modules_map(),
            reporting_date=reporting_date().isoformat(),
        )
