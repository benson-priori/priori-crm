import uuid
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWTError

from app.common.exceptions import UnauthorizedException
from app.lib.config import settings

# auto_error=False so a missing/malformed Authorization header surfaces as our
# own UnauthorizedException (401 in the app envelope) instead of FastAPI's bare
# HTTPException 403.
bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against its bcrypt hash."""
    return bcrypt.checkpw(
        plain_password.encode("utf-8"), hashed_password.encode("utf-8")
    )


def create_access_token(
    subject: str, extra: dict | None = None, not_after: datetime | None = None
) -> str:
    """Create a JWT access token.

    ``not_after`` caps the expiry (the end of an organisation's maximum
    session length) below the configured access lifetime.
    """
    expire = datetime.now(UTC) + timedelta(
        minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES
    )
    if not_after is not None:
        expire = min(expire, not_after)
    payload = {"sub": subject, "exp": expire, "type": "access"}
    if extra:
        payload.update(extra)
    return jwt.encode(
        payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM
    )


def create_refresh_token(
    subject: str,
    *,
    organisation_id: str | None = None,
    auth_time: datetime | None = None,
    lifetime: timedelta | None = None,
    remember: bool = False,
) -> tuple[str, str, datetime]:
    """Create a JWT refresh token.

    Returns ``(token, jti, expires_at)``. The ``jti`` (unique token id) lets
    the auth service revoke this exact token via the denylist, and
    ``expires_at`` lets the caller size the denylist entry's TTL to the token's
    remaining lifetime so revoked ids expire themselves.

    ``organisation_id`` is the organisation the session is in (the ``org``
    claim), so a refresh stays in it. ``auth_time`` is when the person
    signed in, carried across refreshes so an organisation's maximum
    session length can end the session; ``lifetime`` defaults to the
    configured refresh lifetime. ``remember`` records that the person asked to
    stay signed in, so a rotated token keeps the same kind of cookie.
    """
    now = datetime.now(UTC)
    expire = now + (
        lifetime
        if lifetime is not None
        else timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS)
    )
    jti = str(uuid.uuid4())
    payload = {
        "sub": subject,
        "exp": expire,
        "iat": now,
        "type": "refresh",
        "jti": jti,
        "auth_time": int((auth_time or now).timestamp()),
    }
    if organisation_id:
        payload["org"] = organisation_id
    if remember:
        payload["remember"] = True
    token = jwt.encode(
        payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM
    )
    return token, jti, expire


#: How long the choose-organisation step may take after the emailed code.
CHOICE_TOKEN_MINUTES = 10


def create_choice_token(subject: str, auth_time: datetime) -> str:
    """A short-lived token allowing one choice of organisation after sign-in.

    Issued by verify-otp when the person belongs to several organisations
    and none is their default; spent by select-organisation.
    """
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "exp": now + timedelta(minutes=CHOICE_TOKEN_MINUTES),
        "iat": now,
        "type": "organisation_choice",
        "jti": str(uuid.uuid4()),
        "auth_time": int(auth_time.timestamp()),
    }
    return jwt.encode(
        payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM
    )


def decode_choice_token(token: str) -> dict:
    """Decode and validate a choose-organisation token."""
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]
        )
    except PyJWTError as e:
        raise UnauthorizedException(
            "Your sign-in has expired. Sign in again to choose an organisation."
        ) from e
    if payload.get("type") != "organisation_choice":
        raise UnauthorizedException("Invalid token type.")
    return payload


def decode_access_token(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    """Decode and validate a JWT access token from the Authorization header."""
    if credentials is None or not credentials.credentials:
        raise UnauthorizedException("Authentication required.")
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
        if payload.get("type") != "access":
            raise UnauthorizedException("Invalid token type.")
        return payload
    except PyJWTError as e:
        raise UnauthorizedException("Invalid or expired token.") from e


def decode_refresh_token(token: str) -> dict:
    """Decode and validate a JWT refresh token."""
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]
        )
        if payload.get("type") != "refresh":
            raise UnauthorizedException("Invalid token type.")
        return payload
    except PyJWTError as e:
        raise UnauthorizedException("Invalid or expired refresh token.") from e
