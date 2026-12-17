from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.common.validators import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    validate_password_strength,
)

_REMEMBER_ME = (
    "Stay signed in after the browser closes. Only for clients that keep the "
    "session in a cookie (X-Session-Cookie header)."
)
_REFRESH_FIELD = "The refresh token. Leave out when the session is in a cookie."


# Request Schemas
class LoginRequest(BaseModel):
    """Login request with email and password."""

    email: EmailStr
    password: str = Field(
        ..., min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH
    )

    @field_validator("password")
    @classmethod
    def _check_password_policy(cls, v: str) -> str:
        """Enforce the shared password policy."""
        return validate_password_strength(v)


class VerifyOTPRequest(BaseModel):
    """OTP verification request."""

    email: EmailStr
    code: str = Field(..., min_length=6, max_length=6, pattern=r"^\d{6}$")
    organisation: str | None = Field(
        None,
        max_length=40,
        description=(
            "Slug of the organisation to land in (from a link's ``?org=``); "
            "ignored when the person is not a member."
        ),
    )
    remember_me: bool = Field(False, description=_REMEMBER_ME)


class SelectOrganisationRequest(BaseModel):
    """Spend the sign-in choice token on one of the person's organisations."""

    choice_token: str = Field(..., min_length=1, max_length=4096)
    organisation_id: UUID
    make_default: bool = False
    remember_me: bool = Field(False, description=_REMEMBER_ME)


class SwitchOrganisationRequest(BaseModel):
    """Move the signed-in session to another of the person's organisations."""

    organisation_id: UUID
    refresh_token: str | None = Field(
        None, min_length=1, max_length=4096, description=_REFRESH_FIELD
    )


class ResendOTPRequest(BaseModel):
    """OTP resend request."""

    email: EmailStr


class RefreshTokenRequest(BaseModel):
    """Token refresh request."""

    refresh_token: str | None = Field(None, description=_REFRESH_FIELD)


class LogoutRequest(BaseModel):
    """Logout request: the refresh token to revoke."""

    refresh_token: str | None = Field(None, description=_REFRESH_FIELD)


class ForgotPasswordRequest(BaseModel):
    """Request a password-reset link.

    Carries only the email. The endpoint always responds generically so it
    cannot be used to discover which addresses have accounts.
    """

    email: EmailStr


class ResetPasswordRequest(BaseModel):
    """Complete a password reset with the emailed token and a new password."""

    token: str = Field(..., min_length=1, max_length=512)
    new_password: str = Field(
        ...,
        min_length=PASSWORD_MIN_LENGTH,
        max_length=PASSWORD_MAX_LENGTH,
        alias="newPassword",
    )

    model_config = {"populate_by_name": True}

    @field_validator("new_password")
    @classmethod
    def _check_password_policy(cls, v: str) -> str:
        """Enforce the shared password policy on the new password."""
        return validate_password_strength(v)


# Response Schemas
class MessageResponse(BaseModel):
    """Generic message response."""

    message: str


class UserResponse(BaseModel):
    """Public user data returned in API responses."""

    id: str
    email: str
    first_name: str
    last_name: str
    role: str
    avatar_url: str | None = None
    is_active: bool

    model_config = {"from_attributes": True}

    @field_validator("id", mode="before")
    @classmethod
    def _coerce_id(cls, v: str | UUID) -> str:
        """Accept a uuid.UUID (as returned by Postgres) and serialize as str."""
        return str(v) if isinstance(v, UUID) else v


class OrganisationOptionResponse(BaseModel):
    """An organisation the person can work in, with their role there."""

    id: UUID
    slug: str
    name: str
    role: str


class TokenResponse(BaseModel):
    """A token pair for one organisation (none for a platform operator).

    ``refresh_token`` is null when the session is in a cookie.
    """

    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"  # noqa: S105 — OAuth token_type label, not a secret
    user: UserResponse
    organisation: OrganisationOptionResponse | None = None
    organisations: list[OrganisationOptionResponse] = Field(default_factory=list)


class SignInResponse(BaseModel):
    """The outcome of OTP verification.

    Tokens for one organisation; or, when the person belongs to several and
    has no default, no tokens but a ``choice_token`` (valid ten minutes, used
    once) and the ``organisations`` to choose from.
    """

    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str = "bearer"  # noqa: S105 — OAuth token_type label, not a secret
    user: UserResponse
    organisation: OrganisationOptionResponse | None = None
    organisations: list[OrganisationOptionResponse] = Field(default_factory=list)
    choice_token: str | None = None


class RefreshResponse(BaseModel):
    """Response for token refresh.

    Returns a rotated token pair: the presented refresh token is
    revoked server-side, so the new refresh token must be persisted by the
    client and used for the next refresh. It is null when the session is in a
    cookie, which the response has already replaced.
    """

    access_token: str
    refresh_token: str | None = None
    token_type: str = "bearer"  # noqa: S105 — OAuth token_type label, not a secret
