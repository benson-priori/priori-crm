from fastapi import APIRouter, Depends

from app.common.dependencies import DbSession, verify_internal_secret
from app.common.routing import CommitOnSuccessRoute
from app.modules.auth.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    OrganisationOptionResponse,
    RefreshResponse,
    RefreshTokenRequest,
    ResendOTPRequest,
    ResetPasswordRequest,
    SelectOrganisationRequest,
    SignInResponse,
    SwitchOrganisationRequest,
    TokenResponse,
    UserResponse,
    VerifyOTPRequest,
)
from app.modules.auth.service import AuthService, OrganisationOption, SignIn
from app.modules.auth.session_cookie import SessionCookie, SessionCookieDep

router = APIRouter(route_class=CommitOnSuccessRoute)


def _option(option: OrganisationOption) -> OrganisationOptionResponse:
    return OrganisationOptionResponse(
        id=option.id, slug=option.slug, name=option.name, role=option.role
    )


def _user(result: SignIn) -> UserResponse:
    """The person, with the role they hold in the organisation signed in to."""
    user = UserResponse.model_validate(result.user)
    if result.organisation is not None:
        user = user.model_copy(update={"role": result.organisation.role})
    return user


def _tokens(result: SignIn, cookie: SessionCookie) -> TokenResponse:
    return TokenResponse(
        access_token=result.access_token,
        refresh_token=cookie.deliver(result.refresh_token),
        user=_user(result),
        organisation=_option(result.organisation) if result.organisation else None,
        organisations=[_option(o) for o in result.organisations],
    )


@router.post("/login", response_model=MessageResponse)
def login(body: LoginRequest, db: DbSession):
    """Step 1: Validate credentials and send OTP to user's email.

    Returns a generic confirmation that never reveals whether the account
    exists, so the endpoint cannot be used to enumerate users.
    """
    auth_service = AuthService(db)
    auth_service.login(body.email, body.password)
    return MessageResponse(
        message="If the credentials are valid, a verification code has been sent."
    )


@router.post("/verify-otp", response_model=SignInResponse)
def verify_otp(body: VerifyOTPRequest, db: DbSession, cookie: SessionCookieDep):
    """Step 2: Verify OTP and sign in to an organisation.

    Returns tokens for the organisation named by ``organisation`` (a link's
    ``?org=``) when the person belongs to it, else their only or default
    organisation. With several and no default it returns a ``choice_token``
    and the ``organisations`` instead; spend it at ``/select-organisation``.
    """
    result = AuthService(db).verify_otp(
        body.email, body.code, body.organisation, remember=body.remember_me
    )
    return SignInResponse(
        access_token=result.access_token,
        refresh_token=cookie.deliver(result.refresh_token),
        user=_user(result),
        organisation=_option(result.organisation) if result.organisation else None,
        organisations=[_option(o) for o in result.organisations],
        choice_token=result.choice_token,
    )


@router.post("/select-organisation", response_model=TokenResponse)
def select_organisation(
    body: SelectOrganisationRequest, db: DbSession, cookie: SessionCookieDep
):
    """Step 3 (several organisations): choose one and receive tokens for it.

    The choice token works once. ``make_default`` saves the organisation as
    the person's default so the next sign-in skips this step.
    """
    result = AuthService(db).select_organisation(
        body.choice_token,
        body.organisation_id,
        make_default=body.make_default,
        remember=body.remember_me,
    )
    return _tokens(result, cookie)


@router.post("/switch-organisation", response_model=TokenResponse)
def switch_organisation(
    body: SwitchOrganisationRequest, db: DbSession, cookie: SessionCookieDep
):
    """Move the session to another of the person's organisations.

    Spends the presented refresh token (like ``/refresh``) and returns a pair
    for the target. The original sign-in time carries over, so the target's
    maximum session length still counts from it.
    """
    with cookie.cleared_when_refused():
        result = AuthService(db).switch_organisation(
            cookie.required(body.refresh_token),
            body.organisation_id,
            same_browser=cookie.wanted,
        )
    return _tokens(result, cookie)


@router.post("/resend-otp", response_model=MessageResponse)
def resend_otp(body: ResendOTPRequest, db: DbSession):
    """Resend OTP to user's email."""
    auth_service = AuthService(db)
    auth_service.resend_otp(body.email)
    return MessageResponse(
        message="If the account exists, a new verification code has been sent."
    )


@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(body: ForgotPasswordRequest, db: DbSession):
    """Request a password-reset link.

    Always returns the same generic confirmation regardless of whether the
    account exists, so the endpoint cannot be used to enumerate users.
    """
    auth_service = AuthService(db)
    auth_service.request_password_reset(body.email)
    return MessageResponse(
        message=(
            "If an account exists for that email, a password reset link has been sent."
        )
    )


@router.post("/reset-password", response_model=MessageResponse)
def reset_password(body: ResetPasswordRequest, db: DbSession):
    """Complete a password reset with the emailed token and a new password.

    An invalid / expired / used token surfaces a single generic 401. On
    success the password is changed and all existing sessions are revoked;
    the user signs in again normally (this endpoint does not issue tokens).
    """
    auth_service = AuthService(db)
    auth_service.reset_password(body.token, body.new_password)
    return MessageResponse(message="Your password has been reset. You can now sign in.")


@router.post("/refresh", response_model=RefreshResponse)
def refresh_token(body: RefreshTokenRequest, db: DbSession, cookie: SessionCookieDep):
    """Rotate tokens: issue a new access + refresh pair.

    The presented refresh token is revoked, so the client must store and use
    the returned refresh token for its next refresh. With ``X-Session-Cookie``
    the cookie is read and replaced instead.
    """
    with cookie.cleared_when_refused():
        access_token, refresh_token = AuthService(db).refresh_access_token(
            cookie.required(body.refresh_token), same_browser=cookie.wanted
        )
    return RefreshResponse(
        access_token=access_token, refresh_token=cookie.deliver(refresh_token)
    )


@router.post("/logout", response_model=MessageResponse)
def logout(body: LogoutRequest, db: DbSession, cookie: SessionCookieDep):
    """Revoke the presented refresh token.

    Idempotent: a missing/invalid/expired token still returns the same generic
    confirmation, so logout never leaks token state and never errors.
    """
    presented = cookie.presented(body.refresh_token)
    if presented:
        AuthService(db).logout(presented)
    cookie.clear()
    return MessageResponse(message="Logged out.")


@router.post(
    "/internal/purge-otps",
    response_model=MessageResponse,
    include_in_schema=False,
    dependencies=[Depends(verify_internal_secret)],
)
def purge_otps(db: DbSession):
    """Internal: delete used/expired OTP rows .

    Protected by the internal machine-to-machine secret; intended to be
    called by a scheduler.
    """
    auth_service = AuthService(db)
    deleted = auth_service.purge_expired_otps()
    return MessageResponse(message=f"Purged {deleted} expired/used OTP rows.")
