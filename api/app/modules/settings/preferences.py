"""Personal preferences: how the app looks and behaves for one person.

Preferences belong to the person and follow them into every organisation.
They only ever change the screen: documents, exports, emails and reports use
the organisation's settings, so a document looks the same whoever prints it.

Locale and time zone are overrides the organisation can lock (Settings >
Locale and formats); a locked override is kept but has no effect until the
organisation allows it again.
"""

import uuid
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from app.modules.settings.sections import _LOCALE, LocaleSettings, SectionModel

# Where "Landing page" may send someone after sign-in. Paths, not labels, so
# the list stays in step with the router; unknown values fall back to the
# dashboard.
LANDING_PAGES: tuple[str, ...] = (
    "/dashboard",
    "/sales-desk",
    "/customers",
    "/quotes",
    "/invoices",
    "/vendors",
    "/expenses",
    "/purchase-orders",
    "/reports",
)


class UserPreferences(SectionModel):
    """Every personal preference, with its default."""

    locale: str | None = Field(
        None, description="Own locale for the screen; empty follows the organisation"
    )
    time_zone: str | None = Field(
        None,
        description="Own time zone for times on screen; empty follows the organisation",
    )
    text_size: int = Field(
        100, ge=100, le=150, description="Percent of the normal text size"
    )
    reduced_motion: bool = Field(
        False, description="Turn off animations and transitions"
    )
    density: Literal["comfortable", "compact"] = Field(
        "comfortable", description="Row height in tables and lists"
    )
    # The page sizes the list pages already offer (PAGINATION_DEFAULTS).
    rows_per_page: Literal[10, 20, 50, 100] = Field(
        10, description="How many rows lists show per page"
    )
    landing_page: str = Field("/dashboard", description="Where sign-in lands")
    default_organisation_id: uuid.UUID | None = Field(
        None,
        description=(
            "Organisation sign-in opens when you belong to several; empty asks each time"
        ),
    )
    clock: Literal["organisation", "12h", "24h"] = Field(
        "organisation", description="How times are written on your screen"
    )
    sidebar_collapsed: bool = Field(
        False, description="Start with the menu collapsed to icons"
    )
    notify_deal_assigned: bool = Field(
        True, description="Email me when someone assigns a deal to me"
    )
    notify_invoice_overdue: bool = Field(
        False,
        description="Email me a daily list of invoices that became overdue (admins and managers)",
    )

    @field_validator("locale")
    @classmethod
    def _check_locale(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip()
        if not _LOCALE.match(value):
            raise ValueError("Use a locale such as en-KE or en-GB")
        return value

    @field_validator("time_zone")
    @classmethod
    def _check_time_zone(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip()
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Use a time zone such as Africa/Nairobi") from exc
        return value

    @field_validator("landing_page")
    @classmethod
    def _check_landing_page(cls, value: str) -> str:
        if value not in LANDING_PAGES:
            raise ValueError("Choose one of the listed pages")
        return value


def screen_formats(
    org_locale: LocaleSettings, prefs: UserPreferences
) -> dict[str, str]:
    """The locale, time zone and clock the person's screen uses.

    A personal locale or time zone applies only where the organisation
    allows overriding it; the clock is always the person's choice.
    """
    clock = org_locale.clock if prefs.clock == "organisation" else prefs.clock
    locale = (
        prefs.locale
        if (org_locale.allow_locale_override and prefs.locale)
        else org_locale.locale
    )
    time_zone = (
        prefs.time_zone
        if (org_locale.allow_time_zone_override and prefs.time_zone)
        else org_locale.time_zone
    )
    return {
        "locale": locale,
        "timeZone": time_zone,
        "clock": clock,
        "firstDayOfWeek": org_locale.first_day_of_week,
    }
