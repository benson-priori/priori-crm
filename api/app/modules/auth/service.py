import hashlib
import logging
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import NoReturn

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.common.exceptions import (
    BadRequestException,
    OrganisationUnavailableException,
    RateLimitException,
    SessionRefreshedException,
    UnauthorizedException,
    ValidationException,
)
from app.common.rate_limit_store import RateLimitStore, build_rate_limit_store
from app.common.security import (
    create_access_token,
    create_choice_token,
    create_refresh_token,
    decode_choice_token,
    decode_refresh_token,
    hash_password,
    verify_password,
)
from app.common.token_denylist import TokenDenylist, build_token_denylist
from app.constants.enums import OwnerStatus, UserRole
from app.lib.config import settings
from app.lib.email import email_service
from app.modules.auth.models import OTPCode, PasswordResetToken, User

logger = logging.getLogger(__name__)

OTP_EXPIRY_MINUTES = 5

# Single generic auth-failure message. Login and OTP verification all surface
# the same text so the API never reveals whether an email exists, a password
# was wrong, or an OTP was wrong/expired/exhausted.
_GENERIC_AUTH_ERROR = "Invalid email or code."

# Single generic password-reset failure message. Unknown / wrong / expired /
# already-used tokens all surface this same text so the endpoint never reveals
# token or account state.
_GENERIC_RESET_ERROR = "This password reset link is invalid or has expired."

PASSWORD_RESET_TOKEN_BYTES = 32

# How long after a refresh the same browser may present the spent cookie
# without it counting as theft (a second tab, or a reload that cut off the
# response). It is refused either way; nothing is ever issued for it.
_REFRESH_RACE_SECONDS = 10


@lru_cache(maxsize=1)
def _auth_throttle_store() -> RateLimitStore:
    """Shared counter store for auth-attempt throttling.

    Reuses the same pluggable backend as the request rate limiter so a
    multi-worker / multi-instance deployment shares one window (Redis) and
    local/dev stays in-process. Cached so all AuthService instances within a
    process share a single counter.
    """
    return build_rate_limit_store(
        backend=settings.RATE_LIMIT_BACKEND,
        redis_url=settings.REDIS_URL,
    )


@lru_cache(maxsize=1)
def _refresh_token_denylist() -> TokenDenylist:
    """Shared denylist store for revoked refresh tokens.

    Mirrors the throttle store: a pluggable backend (in-memory for dev /
    single-worker, Redis for a shared multi-instance denylist) built from the
    TOKEN_DENYLIST_BACKEND / REDIS_URL settings. Cached so all AuthService
    instances within a process share one denylist.
    """
    return build_token_denylist(
        backend=settings.TOKEN_DENYLIST_BACKEND,
        redis_url=settings.REDIS_URL,
    )


@dataclass(frozen=True)
class OrganisationOption:
    """An organisation the person can work in, as sign-in and the switcher list it."""

    id: uuid.UUID
    slug: str
    name: str
    role: str


@dataclass(frozen=True)
class SignIn:
    """The outcome of a sign-in step.

    Either a token pair for one organisation, or (several organisations and
    no default) a short-lived choice token and the organisations to pick
    from. Platform operators get tokens with no organisation.
    """

    user: User
    access_token: str | None = None
    refresh_token: str | None = None
    organisation: OrganisationOption | None = None
    choice_token: str | None = None
    organisations: list[OrganisationOption] = field(default_factory=list)


def organisation_options(db: Session, user_id) -> list[OrganisationOption]:
    """Active memberships of active organisations, by name."""
    from app.modules.members.models import OrganisationMembership
    from app.modules.owner.models import OwnerProfile

    rows = (
        db.query(OwnerProfile, OrganisationMembership.role)
        .join(
            OrganisationMembership,
            OrganisationMembership.owner_profile_id == OwnerProfile.id,
        )
        .filter(
            OrganisationMembership.user_id == user_id,
            OrganisationMembership.status == "active",
            OwnerProfile.status == OwnerStatus.ACTIVE.value,
        )
        .order_by(func.lower(OwnerProfile.full_name))
        .all()
    )
    return [
        OrganisationOption(
            id=profile.id, slug=profile.slug, name=profile.full_name, role=role
        )
        for profile, role in rows
    ]


class AuthService:
    """Handles authentication business logic"""

    def __init__(self, db: Session) -> None:
        self._db = db

    # Login (Step 1)

    def login(self, email: str, password: str) -> None:
        """Validate credentials and send an OTP code.

        Returns nothing: the masked email is intentionally not surfaced to the
        caller. All failure modes raise the same generic 401 so the
        endpoint cannot be used to enumerate accounts.
        """
        self._enforce_attempt_throttle(email)

        user = self._get_user_by_email(email)
        if user is None:
            raise UnauthorizedException(_GENERIC_AUTH_ERROR)

        if not verify_password(password, user.password_hash):
            raise UnauthorizedException(_GENERIC_AUTH_ERROR)

        if not user.is_active:
            raise UnauthorizedException(_GENERIC_AUTH_ERROR)

        otp_code = self._create_otp(user)
        self._send_otp_email(user.email, otp_code)

    def resend_otp(self, email: str) -> None:
        """Resend an OTP code, but only once the previous one has expired.

        A resend may only mint and email a new code after the full
        OTP_EXPIRY_MINUTES window has elapsed since the last code was sent.
        While a live (unexpired, unused) code still exists the request is a
        silent no-op: the existing code stays valid and no new email is sent.
        This stops a caller from spamming OTP emails and from invalidating
        their own in-flight code by resending early. It mirrors the
        enumeration-safe contract of the rest of the flow — every outcome is
        indistinguishable to the caller (the router always returns the same
        generic message), so it never reveals account or code state.
        """
        self._enforce_attempt_throttle(email)

        user = self._get_user_by_email(email)
        if user is None:
            raise UnauthorizedException(_GENERIC_AUTH_ERROR)

        if not user.is_active:
            raise UnauthorizedException(_GENERIC_AUTH_ERROR)

        # Find the latest live (unused) code. If it has not yet expired, the
        # 5-minute window has not elapsed since it was sent, so honour the
        # gate and send nothing rather than re-issuing early.
        latest_otp = (
            self._db.query(OTPCode)
            .filter(
                OTPCode.user_id == user.id,
                OTPCode.is_used.is_(False),
            )
            .order_by(OTPCode.created_at.desc())
            .first()
        )
        if latest_otp is not None and not latest_otp.is_expired:
            logger.info(
                "Resend OTP suppressed for user %s: live code not yet expired",
                user.email,
            )
            return

        otp_code = self._create_otp(user)
        self._send_otp_email(user.email, otp_code)

    # Verify OTP (Step 2)

    def verify_otp(
        self,
        email: str,
        code: str,
        organisation_slug: str | None = None,
        *,
        remember: bool = False,
    ) -> SignIn:
        """Verify the emailed code and sign in to an organisation.

        Lands in the organisation named by ``organisation_slug`` (a link
        with ``?org=``) when the person belongs to it, else their only
        organisation, else their default one; with several and no default
        it returns a choice token instead of tokens.
        """
        self._enforce_attempt_throttle(email)

        user = self._get_user_by_email(email)
        if user is None:
            raise UnauthorizedException(_GENERIC_AUTH_ERROR)

        # Find the latest live OTP for the user regardless of the submitted
        # code, so a wrong guess is counted against that code's attempt budget
        # rather than silently ignored.
        otp = (
            self._db.query(OTPCode)
            .filter(
                OTPCode.user_id == user.id,
                OTPCode.is_used.is_(False),
            )
            .order_by(OTPCode.created_at.desc())
            .first()
        )

        # Uniform failure for both "no live code" and "expired" so neither the
        # account state nor the code state leaks
        if otp is None or otp.is_expired:
            raise UnauthorizedException(_GENERIC_AUTH_ERROR)

        if otp.code != self._hash_otp(code):
            # Count the failed attempt against this code's budget; consume the
            # code once the cap is reached so it can no longer be brute-forced
            # . This path must COMMIT explicitly (not just flush):
            # the verify then raises a 401, and get_db() rolls back the
            # request-scoped transaction on a propagating exception,
            # which would otherwise discard the increment and make the cap
            # un-enforceable. The success path below only flush()es and lets
            # CommitOnSuccessRoute (app/common/routing.py) own the commit;
            # get_db()'s teardown commit is a safety net only.
            otp.attempt_count += 1
            if otp.attempt_count >= settings.AUTH_MAX_OTP_ATTEMPTS:
                otp.is_used = True
            self._db.commit()
            raise UnauthorizedException(_GENERIC_AUTH_ERROR)

        # Mark OTP as used and invalidate all other unused OTPs for this user.
        # Both writes flush within the request-scoped transaction; the commit
        # is owned by CommitOnSuccessRoute (app/common/routing.py), which
        # commits before the response is sent; get_db()'s teardown commit
        # is a safety net only.
        otp.is_used = True
        self._db.flush()

        self._invalidate_pending_otps(user.id, exclude_id=otp.id)

        now = datetime.now(UTC)
        if user.role == UserRole.PLATFORM_OPERATOR.value:
            access_token, refresh_token = self.issue_session(
                user, None, now, remember=remember
            )
            return SignIn(
                user=user, access_token=access_token, refresh_token=refresh_token
            )

        # Signing in accepts any invitation from an organisation this
        # existing account was added to.
        from app.modules.members.service import activate_invited_memberships

        activate_invited_memberships(self._db, user.id)
        self._db.flush()

        options = organisation_options(self._db, user.id)
        if not options:
            raise OrganisationUnavailableException(
                "You are not a member of any active organisation. Ask an "
                "administrator to invite you."
            )
        chosen = self._landing_organisation(user, options, organisation_slug)
        if chosen is None:
            return SignIn(
                user=user,
                choice_token=create_choice_token(str(user.id), now),
                organisations=options,
            )
        access_token, refresh_token = self.issue_session(
            user, chosen.id, now, remember=remember
        )
        return SignIn(
            user=user,
            access_token=access_token,
            refresh_token=refresh_token,
            organisation=chosen,
            organisations=options,
        )

    def _landing_organisation(
        self,
        user: User,
        options: list[OrganisationOption],
        organisation_slug: str | None,
    ) -> OrganisationOption | None:
        if organisation_slug:
            wanted = organisation_slug.strip().lower()
            for option in options:
                if option.slug == wanted:
                    return option
        if len(options) == 1:
            return options[0]
        default_id = self._default_organisation_id(user.id)
        return next((o for o in options if o.id == default_id), None)

    def _default_organisation_id(self, user_id) -> uuid.UUID | None:
        from app.modules.settings.models import UserPreference

        row = self._db.get(UserPreference, user_id)
        raw = (row.value if row else {}).get("default_organisation_id")
        try:
            return uuid.UUID(str(raw)) if raw else None
        except ValueError:
            return None

    # Choosing and switching organisation

    def select_organisation(
        self,
        choice_token: str,
        organisation_id: uuid.UUID,
        make_default: bool = False,
        *,
        remember: bool = False,
    ) -> SignIn:
        """Spend a choice token for tokens in the chosen organisation."""
        payload = decode_choice_token(choice_token)
        if not self._revoke_refresh_payload(payload):
            raise UnauthorizedException(
                "This sign-in was already used. Sign in again to choose an organisation."
            )
        user = self._db.query(User).filter(User.id == payload.get("sub")).first()
        if user is None or not user.is_active:
            raise UnauthorizedException("Invalid or inactive user.")
        options = organisation_options(self._db, user.id)
        chosen = next((o for o in options if o.id == organisation_id), None)
        if chosen is None:
            raise OrganisationUnavailableException(
                "You are not a member of this organisation."
            )
        if make_default:
            self._set_default_organisation(user.id, chosen.id)
        auth_time = datetime.fromtimestamp(int(payload["auth_time"]), UTC)
        access_token, refresh_token = self.issue_session(
            user, chosen.id, auth_time, remember=remember
        )
        return SignIn(
            user=user,
            access_token=access_token,
            refresh_token=refresh_token,
            organisation=chosen,
            organisations=options,
        )

    def switch_organisation(
        self,
        refresh_token: str,
        organisation_id: uuid.UUID,
        *,
        same_browser: bool = False,
    ) -> SignIn:
        """Move the session to another organisation the person belongs to.

        Authenticated by the refresh token alone, like a refresh, so a person
        whose current organisation was suspended can still move on. The
        token is spent and a new pair is issued for the target, keeping the
        original sign-in time so the target's maximum session length still
        counts from it. Audited on both sides.
        """
        from app.common import tenancy
        from app.common.audit import record_audit_event

        payload = decode_refresh_token(refresh_token)
        self._require_live_refresh(payload, same_browser=same_browser)
        user = self._db.query(User).filter(User.id == payload.get("sub")).first()
        if user is None or not user.is_active:
            raise UnauthorizedException("Invalid or inactive user.")
        if user.role == UserRole.PLATFORM_OPERATOR.value:
            raise BadRequestException("Platform operators work outside organisations.")
        try:
            current_organisation_id = (
                uuid.UUID(str(payload["org"])) if payload.get("org") else None
            )
        except ValueError as exc:
            raise UnauthorizedException("Invalid or expired refresh token.") from exc
        options = organisation_options(self._db, user.id)
        target = next((o for o in options if o.id == organisation_id), None)
        if target is None:
            raise OrganisationUnavailableException(
                "You are not a member of this organisation."
            )
        self._spend_refresh(payload, same_browser=same_browser)

        auth_time = datetime.fromtimestamp(
            int(payload.get("auth_time") or payload.get("iat")), UTC
        )
        access_token, new_refresh = self.issue_session(
            user, target.id, auth_time, remember=bool(payload.get("remember"))
        )
        for organisation in {current_organisation_id, target.id} - {None}:
            with tenancy.organisation_scope(organisation, self._db):
                record_audit_event(
                    self._db,
                    actor_id=user.id,
                    entity_type="organisation",
                    entity_id=organisation,
                    action="auth.organisation_switched",
                    before={"organisation_id": str(current_organisation_id)},
                    after={"organisation_id": str(target.id)},
                )
        logger.info(
            "Organisation switched",
            extra={
                "user_id": str(user.id),
                "from": str(current_organisation_id),
                "to": str(target.id),
            },
        )
        return SignIn(
            user=user,
            access_token=access_token,
            refresh_token=new_refresh,
            organisation=target,
            organisations=options,
        )

    def _set_default_organisation(self, user_id, organisation_id: uuid.UUID) -> None:
        from app.modules.settings.models import UserPreference

        row = self._db.get(UserPreference, user_id)
        value = dict(row.value) if row else {}
        value["default_organisation_id"] = str(organisation_id)
        if row is None:
            self._db.add(UserPreference(user_id=user_id, value=value))
        else:
            row.value = value
        self._db.flush()

    # Tokens

    def issue_session(
        self,
        user: User,
        organisation_id: uuid.UUID | None,
        auth_time: datetime,
        *,
        remember: bool = False,
    ) -> tuple[str, str]:
        """A token pair in one organisation, within its session limits.

        The organisation's Security settings cap how long a sign-in lasts
        (from ``auth_time``) and how long it survives without use (the
        refresh token's lifetime, renewed by every refresh).
        """
        now = datetime.now(UTC)
        lifetime = timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS)
        deadline = auth_time + lifetime
        if organisation_id is not None:
            from app.modules.settings import cache

            security = cache.load(self._db, organisation_id).security
            deadline = min(
                deadline, auth_time + timedelta(hours=security.session_max_hours)
            )
            if security.idle_timeout_minutes:
                lifetime = min(
                    lifetime, timedelta(minutes=security.idle_timeout_minutes)
                )
        if now >= deadline:
            raise UnauthorizedException("Your session has ended. Sign in again.")
        lifetime = min(lifetime, deadline - now)
        claims = {"org": str(organisation_id)} if organisation_id else None
        access_token = create_access_token(
            subject=str(user.id), extra=claims, not_after=deadline
        )
        refresh_token, _jti, _exp = create_refresh_token(
            subject=str(user.id),
            organisation_id=str(organisation_id) if organisation_id else None,
            auth_time=auth_time,
            lifetime=lifetime,
            remember=remember,
        )
        return access_token, refresh_token

    # Password reset (forgot-password flow)

    def request_password_reset(self, email: str) -> None:
        """Issue a password-reset token and email a reset link.

        Enumeration-safe: returns None in every case. A non-existent or
        inactive account simply does no work; the router responds with the
        same generic message either way, so this endpoint can never reveal
        whether an address has an account.

        For a valid, active account it invalidates any pending reset tokens,
        creates a fresh single-use token (only the SHA-256 digest is stored)
        and emails the reset link. The plaintext token exists only in the
        outgoing email.
        """
        self._enforce_attempt_throttle(email)

        user = self._get_user_by_email(email)
        if user is None or not user.is_active:
            # No such (active) account: do nothing, reveal nothing.
            return

        raw_token = self._create_password_reset_token(user)
        self._send_password_reset_email(user.email, raw_token)

    def reset_password(self, raw_token: str, new_password: str) -> None:
        """Complete a password reset given a token and a new password.

        The token is matched by its SHA-256 digest. Wrong / expired / used /
        unknown tokens all fail with the same generic error so nothing about
        the token or account state leaks. Brute-force resistance comes from the
        token's 256-bit entropy (secrets.token_urlsafe(32)) — a wrong guess
        simply matches no row — backed by the per-token-digest attempt
        throttle; unlike the 6-digit OTP, there is no low-entropy secret to
        attempt-count per row.

        On success: the new bcrypt password hash is stored, the token is
        marked used, any other pending reset tokens are invalidated, and the
        user's entire refresh-token family is revoked so a password reset
        terminates every existing session (defence against an attacker who
        already holds a session for the account).
        """
        token_hash = self._hash_token(raw_token)

        # Throttle by the token digest so a stolen-link brute force is bounded
        # without needing the (unknown) email here.
        self._enforce_attempt_throttle(token_hash)

        # Resolve the token row directly from its digest. A matching row is
        # required even to know which user this is, so an unknown token is
        # indistinguishable from a wrong one.
        reset = (
            self._db.query(PasswordResetToken)
            .filter(PasswordResetToken.token == token_hash)
            .order_by(PasswordResetToken.created_at.desc())
            .first()
        )

        if reset is None or reset.is_used or reset.is_expired:
            raise UnauthorizedException(_GENERIC_RESET_ERROR)

        user = self._db.query(User).filter(User.id == reset.user_id).first()
        if user is None or not user.is_active:
            raise UnauthorizedException(_GENERIC_RESET_ERROR)

        required = self.required_password_length(user.id)
        if len(new_password) < required:
            raise ValidationException(
                detail=f"Password must be at least {required} characters long.",
                errors=[
                    {
                        "field": "newPassword",
                        "reason": "too_short",
                        "message": f"Password must be at least {required} characters long.",
                    }
                ],
            )

        # Apply the new password and burn the token, all within the
        # request-scoped transaction; CommitOnSuccessRoute
        # (app/common/routing.py) owns the commit on success — get_db()'s
        # teardown commit is a safety net only.
        user.password_hash = hash_password(new_password)
        reset.is_used = True
        self._db.flush()

        self._invalidate_pending_reset_tokens(user.id, exclude_id=reset.id)

        # Setting a password from an invitation link accepts the invitation.
        from app.modules.members.service import activate_invited_memberships

        activate_invited_memberships(self._db, user.id)

        # A password reset must terminate every existing session: fence the
        # user's whole refresh-token family so any outstanding refresh token
        # (including an attacker's) is rejected. The user signs in afresh.
        self._revoke_token_family(str(user.id))

        logger.info("Password reset completed for user %s", user.email)

    def required_password_length(self, user_id) -> int:
        """The longest minimum length among the person's organisations."""
        from app.common.validators import PASSWORD_MIN_LENGTH
        from app.modules.members.models import OrganisationMembership
        from app.modules.settings import cache

        organisations = [
            row.owner_profile_id
            for row in self._db.query(OrganisationMembership.owner_profile_id).filter(
                OrganisationMembership.user_id == user_id,
                OrganisationMembership.status.in_(("active", "invited")),
            )
        ]
        return max(
            [PASSWORD_MIN_LENGTH]
            + [
                cache.load(self._db, organisation).security.min_password_length
                for organisation in organisations
            ]
        )

    # Refresh Token

    def refresh_access_token(
        self, refresh_token: str, *, same_browser: bool = False
    ) -> tuple[str, str]:
        """Validate a refresh token and rotate it.

        Returns ``(access_token, new_refresh_token)``. The presented refresh
        token is revoked (added to the denylist for its remaining lifetime) and
        a fresh refresh token is issued, so a leaked/stolen token is usable at
        most once before rotation invalidates it.
        """
        payload = decode_refresh_token(refresh_token)
        user_id = payload.get("sub")
        self._require_live_refresh(payload, same_browser=same_browser)

        user = self._db.query(User).filter(User.id == user_id).first()
        if user is None or not user.is_active:
            raise UnauthorizedException("Invalid or inactive user.")

        # The session stays in its organisation, and only while the person
        # is still an active member of an active organisation.
        organisation_id = None
        if user.role != UserRole.PLATFORM_OPERATOR.value:
            from app.common.dependencies import resolve_membership

            try:
                organisation, _membership = resolve_membership(
                    self._db, user, payload.get("org")
                )
            except OrganisationUnavailableException as exc:
                raise UnauthorizedException(exc.detail) from exc
            organisation_id = organisation.id

        self._spend_refresh(payload, same_browser=same_browser)

        auth_time = datetime.fromtimestamp(
            int(payload.get("auth_time") or payload.get("iat")), UTC
        )
        return self.issue_session(
            user, organisation_id, auth_time, remember=bool(payload.get("remember"))
        )

    def _require_live_refresh(self, payload: dict, *, same_browser: bool) -> None:
        """Refuse a refresh token that was spent, or issued before a fence.

        Every endpoint that accepts a refresh token calls this first, so a
        token ended by a password reset or a removed sign-in is refused
        everywhere.
        """
        user_id = payload.get("sub")
        jti = payload.get("jti")
        if jti is not None and _refresh_token_denylist().is_revoked(jti):
            self._refuse_reuse(payload, same_browser=same_browser)

        # Family fence: reject tokens minted at or before the most recent
        # reuse event, regardless of their individual jti.
        iat = payload.get("iat")
        fence = _refresh_token_denylist().get_fence(f"user:{user_id}")
        if fence is not None and iat is not None and float(iat) <= fence:
            raise UnauthorizedException("Refresh token has been revoked.")

    def _spend_refresh(self, payload: dict, *, same_browser: bool) -> None:
        """Atomically spend a refresh token BEFORE a new pair is minted.

        revoke_if_new is a single revoke-and-report operation, so exactly one
        concurrent presenter of a jti can win. Any other presenter passed the
        check above too and lands here: the same theft evidence, so the same
        family fence + 401, and no second descendant chain is minted.

        The moment of spending is recorded first, so a presenter that loses
        the race always finds it.
        """
        _refresh_token_denylist().revoke(self._race_key(payload), _REFRESH_RACE_SECONDS)
        if not self._revoke_refresh_payload(payload):
            self._refuse_reuse(payload, same_browser=same_browser)

    @staticmethod
    def _race_key(payload: dict) -> str:
        return f"just-spent:{payload.get('jti')}"

    def _refuse_reuse(self, payload: dict, *, same_browser: bool) -> NoReturn:
        """Fence the family of a refresh token presented twice.

        The thief and the victim each hold a copy and one of them is
        presenting a token that has already been spent. Fencing kills the
        attacker's descendant chain too; the legitimate user signs in again
        and mints a post-fence token.

        ``same_browser``: the token came from the httpOnly cookie. Spent in
        the last few seconds, it is two tabs or a reload, so it is refused
        without ending the session.
        """
        if same_browser and _refresh_token_denylist().is_revoked(
            self._race_key(payload)
        ):
            raise SessionRefreshedException
        user_id = payload.get("sub")
        self._revoke_token_family(user_id)
        logger.warning(
            "Refresh-token reuse detected; revoked token family",
            extra={"user_id": str(user_id)},
        )
        raise UnauthorizedException("Refresh token has been revoked.")

    # Logout

    def logout(self, refresh_token: str) -> None:
        """Revoke a refresh token on logout.

        Idempotent and tolerant of a missing/invalid token: an unparseable or
        already-expired token is simply a no-op so logout never errors.
        """
        try:
            payload = decode_refresh_token(refresh_token)
        except UnauthorizedException:
            return

        self._revoke_refresh_payload(payload)

    # Maintenance

    def purge_expired_otps(self, retention_minutes: int = OTP_EXPIRY_MINUTES) -> int:
        """Delete used or expired OTP rows past the retention window.

        Keeps the otp_codes table bounded. Rows are eligible once they are
        either used or expired *and* older than ``retention_minutes`` (a small
        grace period so an in-flight verify is never raced). Returns the number
        of rows deleted.

        This commits explicitly because it is invoked outside a request (by the
        scheduler/internal endpoint) and is the sole owner of its transaction.
        """
        cutoff = datetime.now(UTC) - timedelta(minutes=retention_minutes)
        deleted = (
            self._db.query(OTPCode)
            .filter(
                OTPCode.created_at < cutoff,
                or_(
                    OTPCode.is_used.is_(True),
                    OTPCode.expires_at < datetime.now(UTC),
                ),
            )
            .delete(synchronize_session=False)
        )
        reset_deleted = (
            self._db.query(PasswordResetToken)
            .filter(
                PasswordResetToken.created_at < cutoff,
                or_(
                    PasswordResetToken.is_used.is_(True),
                    PasswordResetToken.expires_at < datetime.now(UTC),
                ),
            )
            .delete(synchronize_session=False)
        )
        self._db.commit()
        logger.info(
            "Purged %d expired/used OTP rows and %d reset-token rows",
            deleted,
            reset_deleted,
        )
        return deleted + reset_deleted

    # Private Helpers

    @staticmethod
    def _revoke_token_family(user_id: str | None) -> None:
        """Fence every outstanding refresh token for a user.

        Writes a per-user fence timestamp with a TTL equal to the refresh
        lifetime, so all tokens minted up to now are rejected while tokens
        from a subsequent fresh login (later ``iat``) pass. The entry
        self-expires once every pre-fence token would be expired anyway.
        """
        if user_id is None:
            return
        import time

        ttl = settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60
        _refresh_token_denylist().set_fence(f"user:{user_id}", time.time(), ttl)

    @staticmethod
    def _hash_otp(code: str) -> str:
        """SHA-256 digest of an OTP code (codes are never stored plaintext)."""
        return hashlib.sha256(code.encode("utf-8")).hexdigest()

    @staticmethod
    def _hash_token(raw_token: str) -> str:
        """SHA-256 digest of a reset token (tokens are never stored plaintext).

        The token is a high-entropy URL-safe random string, so a fast hash
        (SHA-256) is appropriate: there is nothing to brute force the way
        there is for a human password.
        """
        return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    def _create_password_reset_token(self, user: User) -> str:
        """Generate a single-use reset token, persist its digest, return the raw."""
        raw_token = self.issue_set_password_token(
            user, timedelta(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES)
        )
        logger.info("Password reset token created for user %s", user.email)
        return raw_token

    def issue_set_password_token(self, user: User, lifetime: timedelta) -> str:
        """Create a single-use set-password token and return its plaintext.

        Shared by the reset flow and member invitations (a longer lifetime).
        Any pending token for the user is invalidated first so only the
        newest link is ever live. Only the SHA-256 digest is stored; the
        plaintext goes solely into the outgoing email link.
        """
        self._invalidate_pending_reset_tokens(user.id)

        raw_token = secrets.token_urlsafe(PASSWORD_RESET_TOKEN_BYTES)
        self._db.add(
            PasswordResetToken(
                user_id=user.id,
                token=self._hash_token(raw_token),
                expires_at=datetime.now(UTC) + lifetime,
            )
        )
        self._db.flush()
        return raw_token

    @classmethod
    def end_sessions(cls, user_id) -> None:
        """Revoke every refresh token the user holds (deactivation, reset)."""
        cls._revoke_token_family(str(user_id))

    def _invalidate_pending_reset_tokens(self, user_id, exclude_id=None) -> None:
        """Mark all unused reset tokens for a user as used."""
        query = self._db.query(PasswordResetToken).filter(
            PasswordResetToken.user_id == user_id,
            PasswordResetToken.is_used.is_(False),
        )
        if exclude_id:
            query = query.filter(PasswordResetToken.id != exclude_id)
        query.update({"is_used": True}, synchronize_session="fetch")
        self._db.flush()

    def _send_password_reset_email(self, recipient: str, raw_token: str) -> None:
        """Email the password-reset link. Log-only in development."""
        from urllib.parse import quote

        reset_link = (
            f"{settings.FRONTEND_BASE_URL.rstrip('/')}"
            f"/reset-password?token={quote(raw_token, safe='')}"
        )

        if settings.is_development:
            logger.warning(
                "DEV MODE - password reset link for %s: %s (email not sent)",
                recipient,
                reset_link,
            )
            return

        try:
            email_service.send_password_reset(recipient, reset_link)
        except Exception as exc:  # delivery failures must not leak account state
            # Log, but do not surface a different response: the caller already
            # returns the generic message, so a send failure cannot be used to
            # probe which addresses exist.
            logger.error(
                "Failed to send password reset email",
                exc_info=exc,
                extra={"recipient": recipient},
            )

    @staticmethod
    def _revoke_refresh_payload(payload: dict) -> bool:
        """Atomically spend (revoke) a refresh token's jti.

        Single atomic revoke-and-report via ``TokenDenylist.revoke_if_new``:
        returns True when this call newly revoked the jti, False when it was
        already revoked — i.e. an earlier or concurrent presenter spent it
        first and the caller must treat the token as reused. ``logout``
        ignores the return value (revocation is idempotent);
        ``refresh_access_token`` branches on it to close the concurrent
        rotation window.

        Sizing the TTL to the token's own ``exp`` means the denylist entry
        expires itself once the token would have expired anyway, so the store
        stays bounded by the live-token window. A payload without a jti
        (legacy token) or already past expiry has nothing to spend and
        reports True — exp validation owns rejecting expired tokens.
        """
        jti = payload.get("jti")
        if jti is None:
            return True
        exp = payload.get("exp")

        now = int(datetime.now(UTC).timestamp())
        ttl = int(exp) - now if exp is not None else 0
        if ttl <= 0:
            return True
        return _refresh_token_denylist().revoke_if_new(jti, ttl)

    def _enforce_attempt_throttle(self, email: str) -> None:
        """Throttle login/verify attempts per identifier.

        Keyed by a hash of the lowercased email so the raw address is never
        used as a cache key. Counting is delegated to the shared store, which
        fails open on backend errors, so a cache outage degrades to "no
        throttle" rather than locking everyone out.
        """
        identifier = hashlib.sha256(email.strip().lower().encode()).hexdigest()
        result = _auth_throttle_store().hit(
            f"auth:{identifier}",
            settings.AUTH_LOGIN_MAX_ATTEMPTS,
            settings.AUTH_LOGIN_WINDOW_SECONDS,
        )
        if not result.allowed:
            logger.warning("Auth attempt throttled for identifier %s", identifier)
            raise RateLimitException(
                detail="Too many attempts. Please try again later.",
                retry_after=result.retry_after,
            )

    def _get_user_by_email(self, email: str) -> User | None:
        """Look up a user by email address."""
        return self._db.query(User).filter(User.email == email).first()

    def _create_otp(self, user: User) -> str:
        """Generate a 6-digit OTP, persist it, and return the code string."""
        # Invalidate any pending OTPs first
        self._invalidate_pending_otps(user.id)

        code = "".join(secrets.choice("0123456789") for _ in range(6))
        # Store only the digest: a DB read must never yield a
        # live login code. The plaintext exists only in the outgoing email.
        otp = OTPCode(
            user_id=user.id,
            code=self._hash_otp(code),
            expires_at=datetime.now(UTC) + timedelta(minutes=OTP_EXPIRY_MINUTES),
        )
        self._db.add(otp)
        self._db.flush()
        logger.info("OTP created for user %s", user.email)
        return code

    def _invalidate_pending_otps(self, user_id, exclude_id=None) -> None:
        """Mark all unused OTPs for a user as used."""
        query = self._db.query(OTPCode).filter(
            OTPCode.user_id == user_id,
            OTPCode.is_used.is_(False),
        )
        if exclude_id:
            query = query.filter(OTPCode.id != exclude_id)
        query.update({"is_used": True}, synchronize_session="fetch")
        self._db.flush()

    def _send_otp_email(self, recipient: str, otp_code: str) -> None:
        """Send OTP via email. Log-only in development."""
        if settings.is_development:
            logger.warning(
                "DEV MODE - OTP for %s: %s (email not sent)",
                recipient,
                otp_code,
            )
            return

        sent = email_service.send_otp(recipient, otp_code)
        if not sent:
            raise BadRequestException("Failed to send verification email. Try again.")
