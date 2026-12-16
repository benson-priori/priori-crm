"""Organisation members: list, invite, change role, deactivate, remove, resend.

Everything here acts on the memberships of the organisation in scope. A
person's account (``users``) is shared by every organisation they belong
to, so nothing here changes it: deactivating or removing someone ends
their access to this organisation only.
"""

import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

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
from app.common.links import frontend_link, organisation_slug
from app.common.security import hash_password
from app.constants.enums import UserRole
from app.lib.config import settings
from app.modules.auth.models import User
from app.modules.members.models import MEMBER_ROLES, OrganisationMembership
from app.modules.members.schemas import (
    Member,
    MemberInvite,
    MembersResponse,
    MemberUpdate,
)

logger = logging.getLogger(__name__)

#: How long an invitation link stays valid.
INVITATION_EXPIRE_DAYS = 7


def activate_invited_memberships(db: Session, user_id: uuid.UUID) -> None:
    """Mark a person's pending invitations as accepted.

    Called when they set a password from an invitation (or reset) link, and
    when an existing account signs in after being added to an organisation.
    """
    db.query(OrganisationMembership).filter(
        OrganisationMembership.user_id == user_id,
        OrganisationMembership.status == "invited",
    ).update({"status": "active"}, synchronize_session="fetch")


def organisation_member(db: Session, user_id: uuid.UUID) -> User | None:
    """The person when they belong to the organisation in scope, else None.

    Accounts are shared by every organisation, so anything assigned to a
    person (a deal, a prospect, a target) must check the membership, not
    just that the account exists.
    """
    return _members(db).filter(User.id == user_id).first()


def organisation_members(db: Session) -> list[User]:
    """Everyone work can be assigned to in the organisation in scope, by name."""
    return _members(db).order_by(User.first_name, User.last_name, User.id).all()


def _members(db: Session) -> Query[User]:
    return (
        db.query(User)
        .join(OrganisationMembership, OrganisationMembership.user_id == User.id)
        .filter(
            OrganisationMembership.owner_profile_id
            == tenancy.require_organisation_id(db),
            OrganisationMembership.status.in_(("active", "invited")),
        )
    )


def require_member(db: Session, user_id: uuid.UUID) -> User:
    """:func:`organisation_member`, or 404."""
    member = organisation_member(db, user_id)
    if member is None:
        raise NotFoundException(
            detail=f"User with ID '{user_id}' not found", resource="user"
        )
    return member


class MembersService:
    """Members of the organisation in scope. Admin only (router)."""

    def __init__(self, db: Session, current_user=None) -> None:
        self._db = db
        self._current_user = current_user

    # Helpers

    def _owner_id(self) -> uuid.UUID:
        return tenancy.require_organisation_id(self._db)

    def _to_member(self, membership: OrganisationMembership, user: User) -> Member:
        return Member(
            user_id=user.id,
            email=user.email,
            first_name=user.first_name,
            last_name=user.last_name,
            role=membership.role,
            status=membership.status,
            invited_at=membership.invited_at,
            joined_at=membership.created_at,
            is_you=user.id == getattr(self._current_user, "id", None),
        )

    def _membership(
        self, owner_id: uuid.UUID, user_id: uuid.UUID
    ) -> tuple[OrganisationMembership, User]:
        row = (
            self._db.query(OrganisationMembership, User)
            .join(User, User.id == OrganisationMembership.user_id)
            .filter(
                OrganisationMembership.owner_profile_id == owner_id,
                OrganisationMembership.user_id == user_id,
            )
            .first()
        )
        if row is None:
            raise NotFoundException(detail="Member not found", resource="member")
        return row

    def _record(
        self, action: str, user_id: uuid.UUID, before: dict | None, after: dict | None
    ) -> None:
        """Audit the change and add it to the settings history (Members)."""
        from app.modules.settings.service import SettingsService

        actor_id = getattr(self._current_user, "id", None)
        record_audit_event(
            self._db,
            actor_id=actor_id,
            entity_type="organisation_member",
            entity_id=user_id,
            action=action,
            before=before,
            after=after,
        )
        SettingsService(self._db, current_user=self._current_user).record_changes(
            [("members", before, after)]
        )

    def _active_admin_count(self, owner_id: uuid.UUID) -> int:
        return (
            self._db.query(func.count())
            .select_from(OrganisationMembership)
            .filter(
                OrganisationMembership.owner_profile_id == owner_id,
                OrganisationMembership.role == UserRole.ADMIN.value,
                OrganisationMembership.status == "active",
            )
            .scalar()
        )

    def _refuse_self(self, user: User, detail: str) -> None:
        if user.id == getattr(self._current_user, "id", None):
            raise ForbiddenException(detail=detail, required_permission="another admin")

    def _has_account_elsewhere(self, owner_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Whether the person already signs in (an active membership elsewhere)."""
        return (
            self._db.query(OrganisationMembership)
            .filter(
                OrganisationMembership.user_id == user_id,
                OrganisationMembership.owner_profile_id != owner_id,
                OrganisationMembership.status == "active",
            )
            .first()
            is not None
        )

    # Reading

    def list_members(self) -> MembersResponse:
        owner_id = self._owner_id()
        rows = (
            self._db.query(OrganisationMembership, User)
            .join(User, User.id == OrganisationMembership.user_id)
            .filter(OrganisationMembership.owner_profile_id == owner_id)
            .order_by(User.first_name, User.last_name, User.email)
            .all()
        )
        return MembersResponse(
            members=[self._to_member(m, u) for m, u in rows],
            roles=list(MEMBER_ROLES),
        )

    # Inviting

    def invite(self, data: MemberInvite) -> Member:
        """Invite someone to the organisation.

        Someone new gets an account and an email with a link to set their
        password. Someone who already signs in to another organisation is
        added and told so by email; they join at their next sign-in. The
        admin sees the same result either way, so inviting an address never
        reveals whether it has an account.
        """
        from app.modules.settings import cache

        owner_id = self._owner_id()
        email = data.email.strip().lower()
        if not cache.load(self._db, owner_id).security.allows_email(email):
            message = "Invite people with an email address from an allowed domain."
            raise ValidationException(
                detail=message,
                errors=[
                    {
                        "field": "email",
                        "reason": "domain_not_allowed",
                        "message": message,
                    }
                ],
            )
        user = self._db.query(User).filter(func.lower(User.email) == email).first()

        if user is not None:
            if user.role == UserRole.PLATFORM_OPERATOR.value:
                raise ConflictException(
                    detail="This email cannot be added to an organisation."
                )
            if self._db.get(OrganisationMembership, (owner_id, user.id)) is not None:
                raise ConflictException(
                    detail=f"{email} is already a member of this organisation."
                )
        else:
            user = User(
                email=email,
                first_name=data.first_name,
                last_name=data.last_name,
                role=data.role,
                # Unusable until they set their own from the invitation link.
                password_hash=hash_password(secrets.token_urlsafe(32)),
                is_active=True,
            )
            self._db.add(user)
            self._db.flush()
        membership = OrganisationMembership(
            owner_profile_id=owner_id,
            user_id=user.id,
            role=data.role,
            status="invited",
            invited_by=getattr(self._current_user, "id", None),
            invited_at=datetime.now(UTC),
        )
        self._db.add(membership)
        self._db.flush()

        self._send_invitation(owner_id, user)
        self._record(
            "member_invited",
            user.id,
            None,
            {"email": user.email, "role": membership.role, "status": membership.status},
        )
        logger.info("Member invited", extra={"role": membership.role})
        return self._to_member(membership, user)

    def resend_invitation(self, user_id: uuid.UUID) -> Member:
        owner_id = self._owner_id()
        membership, user = self._membership(owner_id, user_id)
        if membership.status != "invited":
            raise ValidationException(
                detail="Only people who have not signed in yet can be sent a new invitation.",
                errors=[{"field": "status", "reason": "not_invited"}],
            )
        membership.invited_at = datetime.now(UTC)
        self._send_invitation(owner_id, user)
        self._db.flush()
        return self._to_member(membership, user)

    def _send_invitation(self, owner_id: uuid.UUID, user: User) -> None:
        """Email the invitation (log-only in development without SES).

        A new account gets a link to set its password; an account that
        already signs in elsewhere gets a sign-in link to this organisation.
        """
        from app.lib.email import email_service
        from app.modules.auth.service import AuthService
        from app.modules.settings import cache

        existing_account = self._has_account_elsewhere(owner_id, user.id)
        with tenancy.organisation_scope(owner_id, self._db):
            slug = organisation_slug(self._db)
            if existing_account:
                link = frontend_link("/login", slug)
            else:
                raw_token = AuthService(self._db).issue_set_password_token(
                    user, timedelta(days=INVITATION_EXPIRE_DAYS)
                )
                link = frontend_link(
                    "/reset-password", slug, token=raw_token, invite="1"
                )
            organisation = cache.load(self._db, owner_id).display_name
            inviter = self._current_user
            inviter_name = (
                f"{inviter.first_name} {inviter.last_name}".strip()
                if inviter is not None
                else None
            )
            if settings.ENVIRONMENT == "development" and not settings.AWS_ACCESS_KEY_ID:
                logger.warning(
                    "DEV MODE - invitation link for %s: %s (email not sent, SES not configured)",
                    user.email,
                    link,
                )
                return
            try:
                if existing_account:
                    email_service.send_added_to_organisation(
                        user.email, link, organisation, inviter_name
                    )
                else:
                    email_service.send_invitation(
                        user.email,
                        link,
                        organisation,
                        inviter_name,
                        INVITATION_EXPIRE_DAYS,
                    )
            except Exception:
                # The invitation stands; the admin can resend it from the list.
                logger.error("Failed to send invitation email", exc_info=True)

    # Changing a member

    def update(self, user_id: uuid.UUID, data: MemberUpdate) -> Member:
        """Change a member's role or status, keeping at least one active admin.

        Deactivating ends the person's access to this organisation at their
        next request; their account and other organisations are untouched.
        """
        owner_id = self._owner_id()
        membership, user = self._membership(owner_id, user_id)
        self._refuse_self(
            user, "You cannot change your own role or deactivate yourself."
        )

        new_role = data.role or membership.role
        new_status = data.status
        if new_status == "active" and membership.status == "invited":
            new_status = None  # reactivating someone who never joined: still invited
        before = {"role": membership.role, "status": membership.status}

        removes_admin = (
            membership.role == UserRole.ADMIN.value
            and membership.status == "active"
            and (new_role != UserRole.ADMIN.value or new_status == "deactivated")
        )
        if removes_admin and self._active_admin_count(owner_id) <= 1:
            raise ValidationException(
                detail="The organisation needs at least one active admin.",
                errors=[{"field": "role", "reason": "last_admin"}],
            )

        membership.role = new_role
        if new_status == "deactivated" and membership.status != "deactivated":
            membership.status = "deactivated"
        elif new_status == "active" and membership.status == "deactivated":
            membership.status = "active"
        self._db.flush()

        after = {"role": membership.role, "status": membership.status}
        if after != before:
            self._record(
                "member_updated",
                user.id,
                {"email": user.email, **before},
                {"email": user.email, **after},
            )
        return self._to_member(membership, user)

    def remove(self, user_id: uuid.UUID) -> None:
        """Take someone out of the organisation, keeping at least one active admin.

        Their account stays (it may belong to other organisations, and the
        records they created keep their name).
        """
        owner_id = self._owner_id()
        membership, user = self._membership(owner_id, user_id)
        self._refuse_self(user, "You cannot remove yourself from the organisation.")
        if (
            membership.role == UserRole.ADMIN.value
            and membership.status == "active"
            and self._active_admin_count(owner_id) <= 1
        ):
            raise ValidationException(
                detail="The organisation needs at least one active admin.",
                errors=[{"field": "role", "reason": "last_admin"}],
            )
        before = {
            "email": user.email,
            "role": membership.role,
            "status": membership.status,
        }
        self._db.delete(membership)
        self._db.flush()
        self._record("member_removed", user.id, before, None)
        logger.info("Member removed", extra={"role": before["role"]})
