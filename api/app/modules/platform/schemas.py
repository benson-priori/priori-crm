"""Request and response models for the platform (super admin) console."""

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from pydantic.alias_generators import to_camel

from app.modules.owner.models import SLUG_PATTERN

_SLUG = re.compile(SLUG_PATTERN)


def _check_slug(value: str) -> str:
    value = (value or "").strip().lower()
    if not _SLUG.match(value):
        raise ValueError(
            "Use 2 to 40 lower-case letters, digits and hyphens, "
            "starting and ending with a letter or digit"
        )
    return value


def _check_name(value: str) -> str:
    value = (value or "").strip()
    if not value:
        raise ValueError("Enter a name")
    return value


class _Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class OrganisationCreate(_Camel):
    """A new organisation and the person who will administer it."""

    name: str = Field(..., min_length=1, max_length=255)
    slug: str = Field(
        ...,
        max_length=40,
        description="Short name used in links (?org=), e.g. acme-kenya",
    )
    admin_email: EmailStr = Field(..., max_length=255)
    admin_first_name: str = Field(..., min_length=1, max_length=100)
    admin_last_name: str = Field(..., min_length=1, max_length=100)

    @field_validator("name", "admin_first_name", "admin_last_name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _check_name(value)

    @field_validator("slug")
    @classmethod
    def _slug(cls, value: str) -> str:
        return _check_slug(value)


class OrganisationUpdate(_Camel):
    """Rename an organisation, change its slug, or suspend or reactivate it."""

    name: str | None = Field(None, min_length=1, max_length=255)
    slug: str | None = Field(None, max_length=40)
    status: Literal["active", "suspended"] | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return None if value is None else _check_name(value)

    @field_validator("slug")
    @classmethod
    def _slug(cls, value: str | None) -> str | None:
        return None if value is None else _check_slug(value)


class PlatformAuditActor(_Camel):
    id: uuid.UUID
    email: str
    name: str


class PlatformAuditOrganisation(_Camel):
    id: uuid.UUID
    name: str
    slug: str


class PlatformAuditEntry(_Camel):
    """One audited action, as the super admin sees it."""

    id: uuid.UUID
    created_at: datetime
    action: str
    entity_type: str
    entity_id: uuid.UUID
    actor: PlatformAuditActor | None = None
    organisation: PlatformAuditOrganisation | None = None
    before: dict | None = None
    after: dict | None = None


class PlatformAuditPage(_Camel):
    entries: list[PlatformAuditEntry]
    page: int
    per_page: int
    total: int
