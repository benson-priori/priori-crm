"""Adding and removing organisations (Business Central handoff §7).

Two callers create organisations: the platform operator's console, which
invites the first admin by email, and an organisation admin in Settings, who
becomes the new organisation's admin. Both go through
:func:`create_organisation`, so the rules (unique name, unique slug, audit,
an empty organisation whose document counters start at 1) live in one place.

Removing is soft. The organisation's status becomes ``removed``: it keeps
every record, disappears from sign-in, the switcher and scheduled jobs
(which all require ``active``), and only the platform operator can restore
it. Nothing financial is ever deleted.
"""

import logging
import re
import uuid

from sqlalchemy import func
from sqlalchemy.orm import Query, Session

from app.common import tenancy
from app.common.audit import record_audit_event
from app.common.exceptions import (
    ConflictException,
    ForbiddenException,
    NotFoundException,
    ValidationException,
)
from app.common.images import StoredImage
from app.constants.enums import OwnerStatus, UserRole
from app.modules.auth.models import User
from app.modules.members.models import OrganisationMembership
from app.modules.owner.models import SLUG_PATTERN, OwnerProfile
from app.modules.owner.schemas import (
    OrganisationDetails,
    OrganisationSelfCreate,
    OrganisationSummary,
)
from app.modules.owner.service import (
    OwnerService,
    ensure_organisation_name_free,
)
from app.modules.settings.models import OrganisationSetting
from app.modules.settings.sections import ColourSettings, resolve_model

logger = logging.getLogger(__name__)

#: Most active organisations one person may administer. Stops a single
#: compromised admin account from spawning tenants without limit.
MAX_ADMINISTERED_ORGANISATIONS = 10

_SLUG = re.compile(SLUG_PATTERN)


def slug_free(db: Session, slug: str, ignore: uuid.UUID | None = None) -> bool:
    """Whether no other organisation (removed ones included) uses ``slug``."""
    query = db.query(OwnerProfile.id).filter(OwnerProfile.slug == slug)
    if ignore is not None:
        query = query.filter(OwnerProfile.id != ignore)
    return query.first() is None


def slug_from_name(db: Session, name: str) -> str:
    """A free slug derived from ``name``: acme-kenya, then acme-kenya-2, ..."""
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:34].strip("-")
    if len(base) < 2:
        base = "org"
    for n in range(1, 1000):
        candidate = base if n == 1 else f"{base}-{n}"
        if _SLUG.match(candidate) and slug_free(db, candidate):
            return candidate
    raise ConflictException(detail="Choose a different organisation name.")


def create_organisation(
    db: Session, *, name: str, slug: str, actor_id: uuid.UUID | None
) -> OwnerProfile:
    """Create an empty, active organisation and audit it.

    Settings, sequences and records are created lazily per organisation, so
    a new one starts with defaults and every document counter at 1.
    """
    name = name.strip()
    ensure_organisation_name_free(db, name)
    if not slug_free(db, slug):
        raise ConflictException(detail=f"The short name '{slug}' is already taken.")
    profile = OwnerProfile(full_name=name, slug=slug)
    db.add(profile)
    db.flush()
    with tenancy.organisation_scope(profile.id, db):
        record_audit_event(
            db,
            actor_id=actor_id,
            entity_type="organisation",
            entity_id=profile.id,
            action="organisation.created",
            before=None,
            after={"name": profile.full_name, "slug": profile.slug},
        )
    logger.info("Organisation created", extra={"organisation_id": str(profile.id)})
    return profile


class OrganisationsService:
    """An organisation admin adding and removing their own organisations."""

    def __init__(self, db: Session, current_user: User) -> None:
        self._db = db
        self._current_user = current_user

    @property
    def _user_id(self) -> uuid.UUID:
        return self._current_user.id

    def _administered(self) -> Query[OwnerProfile]:
        """Active organisations the caller is an active admin of."""
        return (
            self._db.query(OwnerProfile)
            .join(
                OrganisationMembership,
                OrganisationMembership.owner_profile_id == OwnerProfile.id,
            )
            .filter(
                OrganisationMembership.user_id == self._user_id,
                OrganisationMembership.role == UserRole.ADMIN.value,
                OrganisationMembership.status == "active",
                OwnerProfile.status == OwnerStatus.ACTIVE.value,
            )
        )

    def list_administered(self) -> list[OrganisationDetails]:
        """The organisations the caller runs, by name, with their details.

        Being an admin of each one is what allows reading it here, whichever
        organisation the request acts in.
        """
        profiles = self._administered().order_by(func.lower(OwnerProfile.full_name))
        found = profiles.all()
        stored = {
            row.owner_profile_id: row.value
            for row in self._db.query(OrganisationSetting).filter(
                OrganisationSetting.owner_profile_id.in_([p.id for p in found]),
                OrganisationSetting.section == "colours",
            )
        }
        return [
            self._details(
                profile, resolve_model(ColourSettings, stored.get(profile.id))
            )
            for profile in found
        ]

    @staticmethod
    def _details(profile: OwnerProfile, colours: ColourSettings) -> OrganisationDetails:
        return OrganisationDetails(
            id=profile.id,
            slug=profile.slug,
            name=profile.full_name,
            role=UserRole.ADMIN.value,
            address=profile.address,
            city=profile.city,
            email=profile.email,
            phone=profile.phone,
            tax_pin=profile.tax_pin,
            primary_colour=colours.printed_header,
            accent_colour=colours.printed_accent,
            has_logo=bool(profile.logo_storage_key),
            updated_at=profile.updated_at,
        )

    def serve_logo(self, organisation_id: uuid.UUID) -> StoredImage:
        """The logo of an organisation the caller runs; 404 for any other."""
        profile = (
            self._administered().filter(OwnerProfile.id == organisation_id).first()
        )
        if profile is None:
            raise NotFoundException(
                detail="Organisation not found", resource="organisation"
            )
        with tenancy.organisation_scope(profile.id, self._db):
            return OwnerService(self._db).serve_logo()

    def create(self, data: OrganisationSelfCreate) -> OrganisationSummary:
        """Create an organisation the caller administers.

        The caller is made its admin directly (they are already signed in),
        and switches to it with ``POST /auth/switch-organisation``.
        """
        if self._administered().count() >= MAX_ADMINISTERED_ORGANISATIONS:
            raise ValidationException(
                detail=(
                    f"You can run at most {MAX_ADMINISTERED_ORGANISATIONS} "
                    "organisations. Ask the platform operator for more."
                ),
                errors=[{"field": "name", "reason": "organisation_limit"}],
            )
        slug = data.slug or slug_from_name(self._db, data.name)
        profile = create_organisation(
            self._db, name=data.name, slug=slug, actor_id=self._user_id
        )
        with tenancy.organisation_scope(profile.id, self._db):
            self._db.add(
                OrganisationMembership(
                    owner_profile_id=profile.id,
                    user_id=self._user_id,
                    role=UserRole.ADMIN.value,
                    status="active",
                    invited_by=self._user_id,
                )
            )
            self._db.flush()
        return OrganisationSummary(
            id=profile.id,
            slug=profile.slug,
            name=profile.full_name,
            role=UserRole.ADMIN.value,
        )

    def remove(self, organisation_id: uuid.UUID) -> None:
        """Remove (hide) an organisation the caller administers.

        Refused for the organisation the caller is working in: switch first,
        so nobody removes the books they are looking at by mistake.
        """
        if organisation_id == tenancy.require_organisation_id(self._db):
            raise ConflictException(
                detail=(
                    "You can't remove the organisation you are working in. "
                    "Switch to another one first."
                )
            )
        found = (
            self._db.query(OwnerProfile, OrganisationMembership)
            .join(
                OrganisationMembership,
                OrganisationMembership.owner_profile_id == OwnerProfile.id,
            )
            .filter(
                OwnerProfile.id == organisation_id,
                OwnerProfile.status == OwnerStatus.ACTIVE.value,
                OrganisationMembership.user_id == self._user_id,
                OrganisationMembership.status == "active",
            )
            .with_for_update(of=OwnerProfile)
            .first()
        )
        # One answer for "no such organisation" and "not yours", so the
        # endpoint can't be used to discover other organisations' ids.
        if found is None:
            raise NotFoundException(
                detail="Organisation not found", resource="organisation"
            )
        profile, membership = found
        if membership.role != UserRole.ADMIN.value:
            raise ForbiddenException(
                detail="Only an admin of that organisation can remove it.",
                required_permission=UserRole.ADMIN.value,
            )

        profile.status = OwnerStatus.REMOVED.value
        self._db.flush()
        with tenancy.organisation_scope(profile.id, self._db):
            record_audit_event(
                self._db,
                actor_id=self._user_id,
                entity_type="organisation",
                entity_id=profile.id,
                action="organisation.removed",
                before={"status": OwnerStatus.ACTIVE.value},
                after={"status": OwnerStatus.REMOVED.value},
            )
        from app.modules.settings import cache

        cache.invalidate()
        logger.info("Organisation removed", extra={"organisation_id": str(profile.id)})
