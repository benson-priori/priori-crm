"""The platform console: organisations and the audit trail (super admin only).

The platform operator (super admin) creates organisations, suspends and
reactivates them, and reads the audit trail across all of them (ADR-0011,
ADR-0015). They never see an organisation's business records.
"""

import logging
import uuid

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.common import tenancy
from app.common.audit import AuditEvent, record_audit_event
from app.common.exceptions import ConflictException, NotFoundException
from app.constants.enums import OwnerStatus, UserRole
from app.modules.auth.models import User
from app.modules.members.models import OrganisationMembership
from app.modules.members.schemas import MemberInvite
from app.modules.owner.models import OwnerProfile
from app.modules.owner.schemas import PlatformOwnerSummary
from app.modules.platform.schemas import (
    OrganisationCreate,
    OrganisationUpdate,
    PlatformAuditActor,
    PlatformAuditEntry,
    PlatformAuditOrganisation,
    PlatformAuditPage,
)

logger = logging.getLogger(__name__)


class PlatformService:
    """Organisations as the super admin manages them."""

    def __init__(self, db: Session, current_user=None) -> None:
        self._db = db
        self._current_user = current_user

    # Organisations

    def organisations(self) -> list[PlatformOwnerSummary]:
        """Every organisation with its member and admin counts, by name."""
        counted = OrganisationMembership.status.in_(("active", "invited"))
        rows = (
            self._db.query(
                OwnerProfile,
                func.count(case((counted, 1))),
                func.count(
                    case(
                        (
                            (OrganisationMembership.status == "active")
                            & (OrganisationMembership.role == UserRole.ADMIN.value),
                            1,
                        )
                    )
                ),
            )
            .outerjoin(
                OrganisationMembership,
                OrganisationMembership.owner_profile_id == OwnerProfile.id,
            )
            .group_by(OwnerProfile.id)
            .order_by(func.lower(OwnerProfile.full_name))
            .all()
        )
        return [
            self._summary(profile, members, admins) for profile, members, admins in rows
        ]

    def organisation(self, organisation_id: uuid.UUID) -> PlatformOwnerSummary:
        found = next((o for o in self.organisations() if o.id == organisation_id), None)
        if found is None:
            raise NotFoundException(
                detail="Organisation not found", resource="organisation"
            )
        return found

    @staticmethod
    def _summary(
        profile: OwnerProfile, members: int, admins: int
    ) -> PlatformOwnerSummary:
        return PlatformOwnerSummary(
            id=profile.id,
            full_name=profile.full_name,
            slug=profile.slug,
            status=profile.status,
            members=members,
            admins=admins,
            created_at=profile.created_at,
        )

    def _profile(self, organisation_id: uuid.UUID) -> OwnerProfile:
        profile = self._db.get(OwnerProfile, organisation_id)
        if profile is None:
            raise NotFoundException(
                detail="Organisation not found", resource="organisation"
            )
        return profile

    def _slug_free(self, slug: str, ignore: uuid.UUID | None = None) -> None:
        query = self._db.query(OwnerProfile.id).filter(OwnerProfile.slug == slug)
        if ignore is not None:
            query = query.filter(OwnerProfile.id != ignore)
        if query.first() is not None:
            raise ConflictException(detail=f"The short name '{slug}' is already taken.")

    def create(self, data: OrganisationCreate) -> PlatformOwnerSummary:
        """Create an organisation and invite its first admin."""
        from app.modules.members.service import MembersService

        self._slug_free(data.slug)
        profile = OwnerProfile(full_name=data.name, slug=data.slug)
        self._db.add(profile)
        self._db.flush()

        with tenancy.organisation_scope(profile.id, self._db):
            record_audit_event(
                self._db,
                actor_id=getattr(self._current_user, "id", None),
                entity_type="organisation",
                entity_id=profile.id,
                action="organisation.created",
                before=None,
                after={"name": profile.full_name, "slug": profile.slug},
            )
            MembersService(self._db, current_user=self._current_user).invite(
                MemberInvite(
                    email=data.admin_email,
                    first_name=data.admin_first_name,
                    last_name=data.admin_last_name,
                    role=UserRole.ADMIN.value,
                )
            )
        logger.info("Organisation created", extra={"organisation_id": str(profile.id)})
        return self.organisation(profile.id)

    def update(
        self, organisation_id: uuid.UUID, data: OrganisationUpdate
    ) -> PlatformOwnerSummary:
        """Rename, re-slug, suspend or reactivate an organisation (audited).

        Suspending takes effect at each member's next request: their tokens
        are refused until the organisation is reactivated.
        """
        profile = self._profile(organisation_id)
        before = {
            "name": profile.full_name,
            "slug": profile.slug,
            "status": profile.status,
        }
        if data.slug is not None and data.slug != profile.slug:
            self._slug_free(data.slug, ignore=profile.id)
            profile.slug = data.slug
        if data.name is not None:
            profile.full_name = data.name
        if data.status is not None:
            profile.status = OwnerStatus(data.status).value
        after = {
            "name": profile.full_name,
            "slug": profile.slug,
            "status": profile.status,
        }
        if after == before:
            return self.organisation(profile.id)
        self._db.flush()

        if before["status"] != after["status"]:
            action = (
                "organisation.suspended"
                if after["status"] == OwnerStatus.SUSPENDED.value
                else "organisation.reactivated"
            )
        else:
            action = "organisation.updated"
        with tenancy.organisation_scope(profile.id, self._db):
            record_audit_event(
                self._db,
                actor_id=getattr(self._current_user, "id", None),
                entity_type="organisation",
                entity_id=profile.id,
                action=action,
                before=before,
                after=after,
            )
        from app.modules.settings import cache

        cache.invalidate()
        logger.info(
            "Organisation changed",
            extra={"organisation_id": str(profile.id), "action": action},
        )
        return self.organisation(profile.id)

    # Audit trail

    def audit(
        self,
        *,
        organisation_id: uuid.UUID | None = None,
        page: int = 1,
        per_page: int = 25,
    ) -> PlatformAuditPage:
        """Audited actions across organisations, newest first."""
        query = self._db.query(AuditEvent)
        if organisation_id is not None:
            query = query.filter(AuditEvent.owner_profile_id == organisation_id)
        total = query.count()
        events = (
            query.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
            .offset((page - 1) * per_page)
            .limit(per_page)
            .all()
        )
        actor_ids = {e.actor_id for e in events if e.actor_id is not None}
        organisation_ids = {e.owner_profile_id for e in events if e.owner_profile_id}
        actors = (
            {u.id: u for u in self._db.query(User).filter(User.id.in_(actor_ids))}
            if actor_ids
            else {}
        )
        organisations = (
            {
                p.id: p
                for p in self._db.query(OwnerProfile).filter(
                    OwnerProfile.id.in_(organisation_ids)
                )
            }
            if organisation_ids
            else {}
        )
        entries = []
        for event in events:
            actor = actors.get(event.actor_id)
            organisation = organisations.get(event.owner_profile_id)
            entries.append(
                PlatformAuditEntry(
                    id=event.id,
                    created_at=event.created_at,
                    action=event.action,
                    entity_type=event.entity_type,
                    entity_id=event.entity_id,
                    actor=PlatformAuditActor(
                        id=actor.id,
                        email=actor.email,
                        name=f"{actor.first_name} {actor.last_name}".strip(),
                    )
                    if actor
                    else None,
                    organisation=PlatformAuditOrganisation(
                        id=organisation.id,
                        name=organisation.full_name,
                        slug=organisation.slug,
                    )
                    if organisation
                    else None,
                    before=event.before,
                    after=event.after,
                )
            )
        return PlatformAuditPage(
            entries=entries, page=page, per_page=per_page, total=total
        )
