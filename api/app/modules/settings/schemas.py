"""Request and response models for organisation settings and the session context."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel


class _Camel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class SettingsSectionState(_Camel):
    """One section as the Settings screen edits it."""

    key: str
    title: str
    value: dict[str, Any] = Field(description="Resolved values, camelCase")
    defaults: dict[str, Any] = Field(description="Built-in defaults, camelCase")
    can_edit: bool


class SettingsResponse(_Camel):
    """Every settings section of the organisation."""

    settings_version: int
    sections: list[SettingsSectionState]
    has_logo: bool
    has_icon: bool


class SettingsSectionUpdate(_Camel):
    """Save one section. ``value`` may hold only the fields being changed."""

    value: dict[str, Any]
    note: str | None = Field(None, max_length=500)


class SettingsActor(_Camel):
    id: uuid.UUID
    name: str


class SettingsHistoryEntry(_Camel):
    id: uuid.UUID
    section: str
    section_title: str
    settings_version: int
    before: dict[str, Any] | None = None
    after: dict[str, Any] | None = None
    note: str | None = None
    actor: SettingsActor | None = None
    created_at: datetime


class SettingsHistoryPage(_Camel):
    items: list[SettingsHistoryEntry]
    page: int
    per_page: int
    has_next: bool


class ContextUser(_Camel):
    id: uuid.UUID
    email: str
    first_name: str
    last_name: str
    role: str
    has_avatar: bool = False
    # Changes whenever the avatar changes, so clients can re-fetch it.
    avatar_revision: str | None = None


class ContextMembership(_Camel):
    """An organisation the person belongs to (the header switcher)."""

    id: uuid.UUID
    slug: str
    name: str
    role: str
    current: bool = False


class ContextOrganisation(_Camel):
    id: uuid.UUID
    slug: str
    name: str
    display_name: str
    has_logo: bool
    has_icon: bool
    # Changes whenever the logo or icon changes, so clients can re-fetch them.
    branding_revision: str | None = None


class PreferenceLocks(_Camel):
    """Which personal overrides the organisation currently ignores."""

    locale: bool
    time_zone: bool


class PreferencesResponse(_Camel):
    value: dict[str, Any] = Field(description="The person's preferences, camelCase")
    defaults: dict[str, Any]
    locked: PreferenceLocks
    organisation: dict[str, Any] = Field(
        description="The organisation's locale and time zone, shown where locked"
    )
    landing_pages: list[str]
    organisations: list[ContextMembership] = Field(
        default_factory=list,
        description="Organisations the person can choose as their default",
    )


class PreferencesUpdate(_Camel):
    """Save preferences. ``value`` may hold only the ones being changed."""

    value: dict[str, Any]


class ProfileUpdate(_Camel):
    """Change your own name."""

    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)

    @field_validator("first_name", "last_name")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter a name")
        if any(ch in value for ch in "<>\r\n"):
            raise ValueError("Names cannot contain angle brackets or line breaks")
        return value


class SessionContext(_Camel):
    """Everything a signed-in screen needs to look and format as the organisation chose."""

    user: ContextUser
    organisation: ContextOrganisation
    # Every organisation the person can switch to (the current one included).
    organisations: list[ContextMembership] = Field(default_factory=list)
    settings_version: int
    branding: dict[str, Any]
    colours: dict[str, Any]
    locale: dict[str, Any]
    # Defaults new documents start with: due days, prefixes, terms, messages.
    documents: dict[str, Any]
    # The dollar rate and the currency reports open in.
    money: dict[str, Any] = Field(default_factory=dict)
    # Every currency set up here, whether it is on, and its shilling rate.
    currencies: dict[str, Any] = Field(default_factory=dict)
    preferences: dict[str, Any]
    # The locale and time zone this person's screen uses: the organisation's,
    # or their own where the organisation allows it.
    screen: dict[str, str]
    enabled_modules: dict[str, bool]
    reporting_date: str
