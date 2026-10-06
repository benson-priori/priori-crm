"""Absolute links into the frontend, for emails.

A link about one organisation carries ``org=<slug>`` so a person who
belongs to several organisations lands in the one the email is about
(ADR-0015); the frontend switches to it, or asks them to sign in to it.
"""

from urllib.parse import quote

from sqlalchemy.orm import Session

from app.common import tenancy
from app.lib.config import settings


def frontend_link(
    path: str, organisation_slug: str | None = None, **params: str
) -> str:
    """``FRONTEND_BASE_URL`` + ``path``, with ``params`` and the organisation."""
    if organisation_slug:
        params = {**params, "org": organisation_slug}
    query = "&".join(
        f"{key}={quote(str(value), safe='')}" for key, value in params.items()
    )
    base = f"{settings.FRONTEND_BASE_URL.rstrip('/')}{path}"
    return f"{base}?{query}" if query else base


def organisation_slug(db: Session) -> str | None:
    """The slug of the organisation in scope for ``db``, if any."""
    from app.modules.owner.models import OwnerProfile

    organisation = tenancy.organisation_id(db)
    if organisation is None:
        return None
    profile = db.get(OwnerProfile, organisation)
    return profile.slug if profile is not None else None
