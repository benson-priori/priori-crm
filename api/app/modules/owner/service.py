"""Owner / document-header service"""

import hashlib
import json
import logging
import re
import secrets
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import BinaryIO

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.common import tenancy
from app.common.uploads import validate_upload
from app.constants.enums import DealStage, ModuleKey, OwnerStatus
from app.lib.config import settings
from app.lib.storage import StorageService, storage_service
from app.modules.owner.models import (
    OwnerModuleSetting,
    OwnerProfile,
    OwnerProfileSnapshot,
)
from app.modules.owner.schemas import (
    ModuleSettingState,
    OnboardingTemplate,
    OwnerInfo,
    OwnerProfileUpdate,
    PurchaseOrderSettingsDefaults,
    SalesPriceListEntry,
    SalesPricingSettings,
)
from app.modules.products import catalogue

logger = logging.getLogger(__name__)

# Fields that constitute the rendered header; the snapshot hash is computed
# over exactly these so two profiles render-identically iff they hash-equal.
# jurisdiction (Settings > Documents) is included because it drives the
# jurisdiction-aware compliance label printed on the document.
_SNAPSHOT_FIELDS = (
    "full_name",
    "location_watermark",
    "address",
    "city",
    "email",
    "phone",
    "vat_enabled",
    "vat_rate",
    "tax_pin",
    "website",
    "logo_storage_key",
    "jurisdiction",
)


def branding_directory(organisation_id, kind: str) -> str:
    """Where an organisation's branding images are stored (``logo``, ``icon``).

    Every organisation's files live under its own ``tenants/<id>/`` prefix.
    """
    return f"tenants/{organisation_id}/branding/{kind}"


# Raster only: icons and pictures are shown to every member, and an SVG can
# carry script.
RASTER_IMAGE_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
}

#: Document logos are printed small; 300 KB is ample and keeps PDFs light
#: (Business Central handoff §7).
MAX_LOGO_BYTES = 300 * 1024

# Profile fields grouped by the settings history section they belong to.
_HISTORY_GROUPS: dict[str, tuple[str, ...]] = {
    "organisation": (
        "full_name",
        "location_watermark",
        "address",
        "city",
        "email",
        "phone",
        "vat_enabled",
        "vat_rate",
        "tax_pin",
        "website",
    ),
}


def _comparable(value):
    """Normalise a profile value so 16, 16.0 and Decimal('16.00') compare equal.

    Empty text, lists and mappings count as unset, so saving "no rep
    targets" over a never-set column is not a change. Mapping values are
    decimal strings (probabilities, targets), so "0.5" equals "0.50".
    """
    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        return Decimal(str(value)).normalize()
    if isinstance(value, dict):
        return {k: _comparable_number(v) for k, v in value.items()} or None
    if value in ("", []):
        return None
    return value


def _comparable_number(value):
    if isinstance(value, str):
        try:
            return Decimal(value).normalize()
        except InvalidOperation:
            return value
    return _comparable(value)


def ensure_organisation_name_free(
    db: Session, name: str, ignore: uuid.UUID | None = None
) -> None:
    """Refuse a name another organisation already uses (case-insensitive).

    The single rule behind every create and rename, so the operator console,
    the Settings page and the profile form cannot disagree. A unique index
    on ``lower(full_name)`` backs it up against a concurrent save.
    """
    from sqlalchemy import func

    from app.common.exceptions import ConflictException

    query = db.query(OwnerProfile.id).filter(
        func.lower(OwnerProfile.full_name) == name.strip().lower(),
        OwnerProfile.status != OwnerStatus.REMOVED.value,
    )
    if ignore is not None:
        query = query.filter(OwnerProfile.id != ignore)
    if query.first() is not None:
        raise ConflictException(
            detail=f"An organisation called '{name.strip()}' already exists."
        )


#: Kenya Revenue Authority PIN: a letter, nine digits, a letter.
KRA_PIN_PATTERN = re.compile(r"^[A-Z]\d{9}[A-Z]$")


def validate_tax_pin(pin: str | None, jurisdiction: str | None) -> str | None:
    """Upper-case the PIN and, for Kenya, require the KRA format."""
    from app.common.exceptions import ValidationException

    if not pin:
        return None
    pin = pin.strip().upper()
    if (jurisdiction or "").upper() == "KE" and not KRA_PIN_PATTERN.match(pin):
        raise ValidationException(
            detail="A KRA PIN is a letter, nine digits and a letter, such as P051234567Q.",
            errors=[{"field": "taxPin", "reason": "invalid_kra_pin"}],
        )
    return pin


@dataclass(frozen=True)
class LogoDownload:
    """Result of serving the owner logo.

    Exactly one of ``presigned_url`` / ``stream`` is set: a backend that can
    mint a presigned URL (S3) returns the URL so the download bypasses the
    app worker; otherwise the bytes are streamed through the app (local).
    """

    presigned_url: str | None = None
    stream: Iterator[bytes] | None = None
    media_type: str = "application/octet-stream"


class OwnerService:
    """Manage the organisation in scope, its module entitlements and its
    immutable snapshots."""

    def __init__(
        self,
        db: Session,
        current_user=None,
        storage: StorageService | None = None,
    ) -> None:
        self._db = db
        self._current_user = current_user
        self._storage = storage or storage_service

    # Transaction-safe storage cleanup

    def _schedule_object_cleanup(self, *keys: str | None) -> None:
        """Delete superseded storage objects only after the tx commits.

        Thin wrapper over the shared ``storage_tx`` helper: the service
        flushes but never commits (the request-scoped commit is owned by
        ``CommitOnSuccessRoute`` in ``app/common/routing.py``; ``get_db()``'s
        teardown commit is a safety net only), so the old object is only
        deleted once the outer
        transaction actually commits — a later rollback never orphans the new
        key. Best-effort: a failed delete is logged, never raised.
        """
        from app.common.storage_tx import schedule_delete_on_commit

        schedule_delete_on_commit(self._db, self._storage, *keys)

    # Live profile

    def current_profile(self) -> OwnerProfile:
        """The organisation in scope.

        Organisations are created by the platform operator, never on first
        read; a request can only name one through its token, so a missing
        row means it was removed underneath the session.
        """
        from app.common.exceptions import NotFoundException

        profile = self._db.get(OwnerProfile, tenancy.require_organisation_id(self._db))
        if profile is None:
            raise NotFoundException(
                detail="Organisation not found", resource="organisation"
            )
        return profile

    def update(self, data: OwnerProfileUpdate) -> OwnerProfile:
        """Apply validated profile fields to the organisation.

        Every changed field is recorded in the settings history, and the
        settings version moves so open tabs pick it up.
        """
        from app.modules.settings import cache

        profile = self.current_profile()
        updates = data.model_dump(exclude_unset=True)
        if "full_name" in updates:
            ensure_organisation_name_free(self._db, updates["full_name"], profile.id)
            updates["full_name"] = updates["full_name"].strip()
        if "tax_pin" in updates:
            updates["tax_pin"] = validate_tax_pin(
                updates["tax_pin"],
                cache.load(self._db, profile.id).documents.jurisdiction,
            )
        before = {field: getattr(profile, field) for field in updates}
        for field, value in updates.items():
            setattr(profile, field, value)
        self._db.flush()
        self._record_profile_changes(profile, before)
        logger.info("Owner profile updated")
        return profile

    def _record_profile_changes(self, profile: OwnerProfile, before: dict) -> None:
        from app.modules.settings.service import SettingsService

        changes = []
        for section, fields in _HISTORY_GROUPS.items():
            changed = [
                f
                for f in fields
                if f in before
                and _comparable(before[f]) != _comparable(getattr(profile, f))
            ]
            if changed:
                changes.append(
                    (
                        section,
                        {f: before[f] for f in changed},
                        {f: getattr(profile, f) for f in changed},
                    )
                )
        SettingsService(self._db, current_user=self._current_user).record_changes(
            changes
        )

    def onboarding_template(self) -> OnboardingTemplate:
        """The onboarding tasks and their version (Settings > Sales Desk).

        Defaults to the design's 7 seeded tasks. The onboarding service
        copies these labels at create time only.
        """
        from app.modules.settings import cache

        sales_desk = cache.load(self._db).sales_desk
        return OnboardingTemplate(
            tasks=list(sales_desk.onboarding_tasks),
            version=sales_desk.onboarding_template_version,
        )

    # Per-owner module entitlements (feature toggles)

    def _module_overrides(self, profile: OwnerProfile) -> dict[str, bool]:
        """Load the explicit per-module overrides for a profile."""
        rows = (
            self._db.query(OwnerModuleSetting)
            .filter(OwnerModuleSetting.owner_profile_id == profile.id)
            .all()
        )
        return {row.module_key: row.enabled for row in rows}

    def _module_settings_for_profile(
        self, profile: OwnerProfile
    ) -> list[ModuleSettingState]:
        """Effective state of EVERY module key for one owner profile.

        Missing override = enabled (default-on). Essential modules are
        always enabled regardless of any (never-created) override row.
        """
        overrides = self._module_overrides(profile)
        return [
            ModuleSettingState(
                module_key=key.value,
                enabled=True if key.is_essential else overrides.get(key.value, True),
                essential=key.is_essential,
            )
            for key in ModuleKey
        ]

    def module_settings(self) -> list[ModuleSettingState]:
        """Effective module states for the live owner (read-only settings screen)."""
        return self._module_settings_for_profile(self.current_profile())

    def _get_owner_profile_or_404(self, owner_profile_id: uuid.UUID) -> OwnerProfile:
        """Resolve an owner profile by id — 404, never implicit creation.

        The /platform API must not get-or-create: an entitlement row can
        never precede its tenant (ADR-0011).
        """
        from app.common.exceptions import NotFoundException

        profile = self._db.get(OwnerProfile, owner_profile_id)
        if profile is None:
            raise NotFoundException(
                detail="Owner profile not found", resource="owner_profile"
            )
        return profile

    def owner_profiles(self) -> list[OwnerProfile]:
        """Every owner profile, for the platform-operator listing (ADR-0011)."""
        return self._db.query(OwnerProfile).order_by(OwnerProfile.full_name).all()

    def module_settings_for_owner(
        self, owner_profile_id: uuid.UUID
    ) -> list[ModuleSettingState]:
        """Effective module states of one owner (platform-operator view)."""
        return self._module_settings_for_profile(
            self._get_owner_profile_or_404(owner_profile_id)
        )

    def enabled_modules_map(self) -> dict[str, bool]:
        """module_key -> effective enabled state, for the bootstrap response."""
        return {s.module_key: s.enabled for s in self.module_settings()}

    def set_module_enabled_for_owner(
        self, owner_profile_id: uuid.UUID, module_key: ModuleKey, enabled: bool
    ) -> ModuleSettingState:
        """Upsert one module override for one owner (platform operator; audited).

        Entitlements are operator-granted (ADR-0011): this is the only
        write path, invoked from the /platform API. Disabling an essential
        module is a 422 — those are core infrastructure (auth, owner,
        health, dashboard) and the router gates deliberately do not exist
        for them.
        """
        from app.common.audit import record_audit_event
        from app.common.exceptions import ValidationException

        if module_key.is_essential and not enabled:
            raise ValidationException(
                detail=(
                    f"The '{module_key.value}' module is essential and "
                    "cannot be disabled."
                ),
                errors=[{"field": "module_key", "reason": "essential_module"}],
            )

        profile = self._get_owner_profile_or_404(owner_profile_id)
        row = (
            self._db.query(OwnerModuleSetting)
            .filter(
                OwnerModuleSetting.owner_profile_id == profile.id,
                OwnerModuleSetting.module_key == module_key.value,
            )
            .first()
        )
        before_enabled = row.enabled if row is not None else True
        actor_id = getattr(self._current_user, "id", None)

        if row is None:
            row = OwnerModuleSetting(
                owner_profile_id=profile.id,
                module_key=module_key.value,
                enabled=enabled,
                updated_by=actor_id,
            )
            self._db.add(row)
        else:
            row.enabled = enabled
            row.updated_by = actor_id
        self._db.flush()

        record_audit_event(
            self._db,
            actor_id=actor_id,
            entity_type="owner_module_setting",
            entity_id=row.id,
            action="module_enabled" if enabled else "module_disabled",
            before={"module_key": module_key.value, "enabled": before_enabled},
            after={"module_key": module_key.value, "enabled": enabled},
        )
        logger.info(
            "Module entitlement changed",
            extra={"module_key": module_key.value, "enabled": enabled},
        )
        return ModuleSettingState(
            module_key=module_key.value,
            enabled=enabled,
            essential=module_key.is_essential,
        )

    # Snapshots (immutable)

    def _header_values(self, profile: OwnerProfile) -> dict:
        """The rendered header: the profile's fields and the jurisdiction."""
        from app.modules.settings import cache

        values = {
            f: getattr(profile, f) for f in _SNAPSHOT_FIELDS if f != "jurisdiction"
        }
        values["jurisdiction"] = cache.load(self._db, profile.id).documents.jurisdiction
        return {f: values[f] for f in _SNAPSHOT_FIELDS}

    def _document_look(self, profile: OwnerProfile) -> dict[str, str | None]:
        """The organisation's document look, as stored on a snapshot.

        Values left at their defaults are stored as NULL, which prints the
        original look, so an organisation that never changed Colours or
        Locale and formats keeps producing the same snapshots.
        """
        from app.common.document_format import DocumentFormat
        from app.modules.settings import cache

        fmt = DocumentFormat.from_settings(cache.load(self._db, profile.id))
        return {
            "date_style": None if fmt.date_style == "default" else fmt.date_style,
            "currency_display": (
                None if fmt.currency_display == "default" else fmt.currency_display
            ),
            "header_colour": fmt.header_colour,
            "accent_colour": fmt.accent_colour,
        }

    def _document_brand(self, profile: OwnerProfile) -> dict:
        """Brand line and payment details, as stored on a snapshot.

        Unset values are NULL, so an organisation that never filled them in
        keeps producing the same snapshots.
        """
        from app.modules.settings import cache

        resolved = cache.load(self._db, profile.id)
        payments = resolved.payments.model_dump(mode="json", exclude_none=True)
        return {
            "document_name": resolved.branding.document_name,
            "tagline": resolved.branding.tagline,
            "payment_details": payments or None,
        }

    @staticmethod
    def _content_hash(
        header: dict,
        look: dict[str, str | None] | None = None,
        brand: dict | None = None,
    ) -> str:
        """Stable digest over the rendered header values.

        The document look and brand join the digest only when they differ
        from the original, so existing snapshots keep matching unchanged
        profiles.
        """
        parts = [str(header.get(f) or "") for f in _SNAPSHOT_FIELDS]
        if look and any(look.values()):
            parts += [str(look[key] or "") for key in sorted(look)]
        if brand and any(brand.values()):
            parts.append(json.dumps(brand, sort_keys=True, separators=(",", ":")))
        joined = "\x1f".join(parts)
        return hashlib.sha256(joined.encode("utf-8")).hexdigest()

    def snapshot_current(self) -> OwnerProfileSnapshot:
        """Return an immutable snapshot of the current live profile.

        Content-addressed: an unchanged profile reuses its existing snapshot
        row instead of creating a duplicate, so repeatedly issuing documents
        does not grow the table.
        """
        profile = self.current_profile()
        header = self._header_values(profile)
        look = self._document_look(profile)
        brand = self._document_brand(profile)
        content_hash = self._content_hash(header, look, brand)

        existing = (
            self._db.query(OwnerProfileSnapshot)
            .filter(OwnerProfileSnapshot.content_hash == content_hash)
            .first()
        )
        if existing is not None:
            return existing

        snapshot = OwnerProfileSnapshot(
            content_hash=content_hash,
            **header,
            **look,
            **brand,
        )
        self._db.add(snapshot)
        try:
            # SAVEPOINT so a lost race does not poison the outer transaction.
            with self._db.begin_nested():
                self._db.flush()
        except IntegrityError:
            # Lost the race to an identical snapshot; reuse the winner.
            return (
                self._db.query(OwnerProfileSnapshot)
                .filter(OwnerProfileSnapshot.content_hash == content_hash)
                .first()
            )
        return snapshot

    # Org-scoped Purchase Order settings defaults (PO-11)

    def purchase_order_defaults(self) -> PurchaseOrderSettingsDefaults:
        """The defaults a new purchase order starts with (Settings > Documents).

        The PO service applies these at create time only.
        """
        from app.modules.settings import cache

        documents = cache.load(self._db).documents
        return PurchaseOrderSettingsDefaults(
            terms_and_conditions=documents.purchase_order_terms or "",
            send_message=documents.purchase_order_message,
            jurisdiction=documents.jurisdiction,
        )

    # Sales Desk pricing settings (issue #44)

    def sales_pricing_settings(self) -> SalesPricingSettings:
        """Resolve the org sales pricing settings + derived price list.

        The documented price-list source for the Quotes & pricing UI
        (#49). The catalogue is the organisation's active products (the
        Products module, read through its named interface file); the annual
        billing discount and the FX conventions come from its Sales Desk
        and Money and tax settings. The derived Annual/seat (monthly x 12
        at list) and 10-seat ARR (monthly x 12 x 10) columns match
        ``Quotes___Pricing.svg`` verbatim. Values are decimal strings — no
        floats anywhere.
        """
        from app.modules.settings import cache

        resolved = cache.load(self._db)
        entries = [
            SalesPriceListEntry(
                id=product.id,
                name=product.name,
                usd_per_seat_month=str(product.usd_per_seat_month),
                usd_per_seat_year=str(product.usd_per_seat_year),
                usd_ten_seat_arr=str(product.usd_ten_seat_arr),
            )
            for product in catalogue.active_products(self._db)
        ]
        return SalesPricingSettings(
            catalog=entries,
            annual_billing_discount_pct=str(
                resolved.sales_desk.annual_billing_discount_pct
            ),
            fx_units_per_usd=resolved.money.fx_units_per_usd(),
            rates_as_of=resolved.money.rates_as_of,
        )

    # Render DTO

    def load_logo_bytes(
        self, source: OwnerProfile | OwnerProfileSnapshot | None
    ) -> bytes | None:
        """Read the raw logo image bytes for a profile/snapshot.

        Used by PDF rendering to embed the logo. Reads through the storage
        facade so it works for both the local and S3 backends. Fails soft:
        any missing key or storage error returns ``None`` so document
        generation degrades to a text-only header rather than erroring.
        """
        key = getattr(source, "logo_storage_key", None)
        if not key:
            return None
        try:
            with self._storage.open_file(key) as handle:
                return handle.read()
        except Exception:
            logger.warning("Owner logo could not be read for PDF embed", exc_info=True)
            return None

    @staticmethod
    def to_owner_info(source: OwnerProfile | OwnerProfileSnapshot | None) -> OwnerInfo:
        """Build the render DTO from a profile/snapshot, or a settings fallback."""
        if source is None:
            return OwnerInfo(full_name=settings.APP_NAME)
        return OwnerInfo(
            full_name=source.full_name,
            location_watermark=source.location_watermark,
            address=source.address,
            city=source.city,
            email=source.email,
            phone=source.phone,
            vat_enabled=source.vat_enabled,
            vat_rate=source.vat_rate,
            tax_pin=source.tax_pin,
            website=source.website,
            logo_storage_key=source.logo_storage_key,
            jurisdiction=getattr(source, "jurisdiction", None),
            document_name=getattr(source, "document_name", None),
            tagline=getattr(source, "tagline", None),
            payment_details=getattr(source, "payment_details", None),
        )

    def owner_info(
        self, source: OwnerProfile | OwnerProfileSnapshot | None
    ) -> OwnerInfo:
        """The render DTO, with the live brand line and payment details for
        the live profile (a snapshot already carries its frozen ones)."""
        info = self.to_owner_info(source)
        if isinstance(source, OwnerProfile):
            info = info.model_copy(update=self._document_brand(source))
        return info

    # Logo

    @staticmethod
    def _validate_brand_image(
        file_obj: BinaryIO,
        filename: str,
        content_type: str,
        label: str,
        max_bytes: int | None = None,
    ) -> str:
        """Run the shared upload guards, then require a raster image.

        Returns the safe file name. Branding images are shown to everyone
        and embedded in documents, so anything but PNG, JPEG or WebP
        (a PDF, an office file, text) is refused.
        """
        from app.common.exceptions import ValidationException

        safe_basename, ext, size = validate_upload(
            file_obj, filename or label, content_type or "application/octet-stream"
        )
        if ext.lower().lstrip(".") not in RASTER_IMAGE_TYPES:
            raise ValidationException(
                detail=f"Upload the {label} as a PNG, JPEG or WebP image.",
                errors=[{"field": "file", "reason": f"unsupported_{label}_type"}],
            )
        if max_bytes is not None and size > max_bytes:
            raise ValidationException(
                detail=f"The {label} must be at most {max_bytes // 1024} KB.",
                errors=[{"field": "file", "reason": f"{label}_too_large"}],
            )
        return safe_basename

    def upload_logo(
        self, file_obj: BinaryIO, filename: str, content_type: str
    ) -> OwnerProfile:
        """Validate and store a new logo, replacing any previous one."""
        safe_basename = self._validate_brand_image(
            file_obj, filename, content_type, "logo", MAX_LOGO_BYTES
        )
        unique = secrets.token_hex(8)
        stored_name = f"{unique}_{safe_basename}"
        profile = self.current_profile()
        new_key = self._storage.upload_file(
            file_obj, branding_directory(profile.id, "logo"), stored_name
        )

        old_key = profile.logo_storage_key
        profile.logo_storage_key = new_key
        self._db.flush()
        self._record_image_change("logo", old_key, new_key, safe_basename)

        # Delete the superseded object only once the outer transaction has
        # committed, so a later rollback never orphans the new key.
        if old_key and old_key != new_key:
            self._schedule_object_cleanup(old_key)
        logger.info("Owner logo uploaded")
        return profile

    def remove_logo(self) -> OwnerProfile:
        """Remove the current logo (clears the key and deletes the object)."""
        profile = self.current_profile()
        old_key = profile.logo_storage_key
        profile.logo_storage_key = None
        self._db.flush()
        if old_key:
            self._record_image_change("logo", old_key, None)
            self._schedule_object_cleanup(old_key)
        logger.info("Owner logo removed")
        return profile

    def _record_image_change(
        self,
        section: str,
        old_key: str | None,
        new_key: str | None,
        filename: str | None = None,
    ) -> None:
        """History keeps whether an image was set and its file name, never the image."""
        from app.modules.settings.service import SettingsService

        SettingsService(self._db, current_user=self._current_user).record_changes(
            [
                (
                    section,
                    {"set": bool(old_key)},
                    {"set": bool(new_key), **({"file": filename} if filename else {})},
                )
            ]
        )

    # App icon (browser tab icon)

    def upload_icon(
        self, file_obj: BinaryIO, filename: str, content_type: str
    ) -> OwnerProfile:
        """Validate and store the app icon (PNG, JPEG or WebP), replacing any previous one."""
        safe_basename = self._validate_brand_image(
            file_obj, filename, content_type, "icon"
        )
        stored_name = f"{secrets.token_hex(8)}_{safe_basename}"
        profile = self.current_profile()
        new_key = self._storage.upload_file(
            file_obj, branding_directory(profile.id, "icon"), stored_name
        )

        old_key = profile.icon_storage_key
        profile.icon_storage_key = new_key
        self._db.flush()
        self._record_image_change("icon", old_key, new_key, safe_basename)
        if old_key and old_key != new_key:
            self._schedule_object_cleanup(old_key)
        logger.info("App icon uploaded")
        return profile

    def remove_icon(self) -> OwnerProfile:
        """Remove the app icon (clears the key and deletes the object)."""
        profile = self.current_profile()
        old_key = profile.icon_storage_key
        profile.icon_storage_key = None
        self._db.flush()
        if old_key:
            self._record_image_change("icon", old_key, None)
            self._schedule_object_cleanup(old_key)
        logger.info("App icon removed")
        return profile

    def serve_icon(self) -> LogoDownload:
        """Serve the app icon; raises NotFoundException when none is set."""
        from app.common.exceptions import NotFoundException

        profile = self.current_profile()
        key = profile.icon_storage_key
        if not key:
            raise NotFoundException(detail="No app icon set", resource="icon")
        presigned = self._storage.presigned_url(key)
        if presigned:
            return LogoDownload(presigned_url=presigned)
        extension = key.rsplit(".", 1)[-1].lower() if "." in key else ""
        return LogoDownload(
            stream=self._storage.download_stream(key),
            media_type=RASTER_IMAGE_TYPES.get(extension, "application/octet-stream"),
        )

    def serve_logo(self) -> LogoDownload:
        """Serve the current owner logo.

        Returns a presigned URL when the backend supports it (S3), otherwise a
        byte stream the router can return directly. Keeps all storage access
        inside the service so callers never touch the storage backend.

        Raises NotFoundException when no logo is set.
        """
        from app.common.exceptions import NotFoundException

        profile = self.current_profile()
        key = profile.logo_storage_key
        if not key:
            raise NotFoundException(detail="No logo set", resource="logo")

        presigned = self._storage.presigned_url(key)
        if presigned:
            return LogoDownload(presigned_url=presigned)
        return LogoDownload(stream=self._storage.download_stream(key))


# Sales Desk analytics settings resolution (issue #45)
#
# Module-level, read-only resolvers so read-side consumers (deal responses,
# the Sales Desk dashboard under its READ ONLY snapshot transaction) can
# resolve the organisation's settings without writing anything.


def resolve_deal_stage_probabilities(db: Session) -> dict[DealStage, Decimal]:
    """Per-stage win probabilities (Settings > Sales Desk)."""
    from app.modules.settings import cache

    sales_desk = cache.load(db).sales_desk
    return {stage: sales_desk.probability(stage.value) for stage in DealStage}


def resolve_rep_quarterly_targets(
    db: Session,
) -> tuple[dict[uuid.UUID, Decimal], Decimal]:
    """Per-rep quarterly won-value targets (USD) + the default for the rest.

    Returns ``(targets, default)`` from Settings > Sales Desk: reps without
    an entry use ``default``.
    """
    from app.modules.settings import cache

    sales_desk = cache.load(db).sales_desk
    targets = {uuid.UUID(key): value for key, value in sales_desk.rep_targets.items()}
    return targets, sales_desk.default_rep_target
