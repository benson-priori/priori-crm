"""Pydantic schemas for the owner / document-header module.

Reuses the shared validators (normalize_phone, empty_str_to_none, website
normaliser) rather than re-implementing them.
"""

import re
import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.common.validators import empty_str_to_none, normalize_phone
from app.constants.enums import ProductKind

_URL_SCHEME_RE = re.compile(r"^https?://", re.IGNORECASE)


def _normalise_website(v: str | None) -> str | None:
    """Prefix https:// when no scheme present; blank/None -> None."""
    cleaned = empty_str_to_none(v)
    if cleaned is None:
        return None
    stripped = cleaned.strip()
    if not _URL_SCHEME_RE.match(stripped):
        return f"https://{stripped}"
    return stripped


class OwnerProfileUpdate(BaseModel):
    """Editable owner-profile fields (the PUT body)."""

    full_name: str = Field(..., min_length=1, max_length=255, alias="fullName")
    location_watermark: str | None = Field(
        None, max_length=255, alias="locationWatermark"
    )
    address: str | None = Field(None, max_length=5000)
    city: str | None = Field(None, max_length=100)
    email: EmailStr | None = Field(None, max_length=255)
    phone: str | None = Field(None, max_length=30)
    vat_enabled: bool = Field(False, alias="vatEnabled")
    # A fraction, as on every document: 0.16 is 16%.
    vat_rate: float | None = Field(None, ge=0, le=1, alias="vatRate")
    tax_pin: str | None = Field(None, max_length=50, alias="taxPin")
    website: str | None = Field(None, max_length=255)

    model_config = {"populate_by_name": True}

    @field_validator(
        "full_name",
        "location_watermark",
        "address",
        "city",
        "vat_enabled",
        "vat_rate",
        "tax_pin",
        mode="before",
    )
    @classmethod
    def _blank_to_none(cls, v: str | None) -> str | None:
        return empty_str_to_none(v)

    @field_validator("email", mode="before")
    @classmethod
    def _normalise_email(cls, v: str | None) -> str | None:
        cleaned = empty_str_to_none(v)
        return cleaned.lower() if cleaned else None

    @field_validator("phone", mode="before")
    @classmethod
    def _normalise_phone(cls, v: str | None) -> str | None:
        cleaned = empty_str_to_none(v)
        if cleaned is None:
            return None
        return normalize_phone(cleaned)

    @field_validator("website", mode="before")
    @classmethod
    def _normalise_website(cls, v: str | None) -> str | None:
        return _normalise_website(v)


class OwnerProfileResponse(BaseModel):
    """The organisation's profile returned by GET/PUT.

    Document defaults and the Sales Desk settings are settings sections
    (``/settings``).
    """

    id: uuid.UUID
    slug: str
    status: str
    full_name: str = Field(..., alias="fullName")
    location_watermark: str | None = Field(None, alias="locationWatermark")
    address: str | None = None
    city: str | None = None
    email: str | None = None
    phone: str | None = None
    vat_enabled: bool = Field(False, alias="vatEnabled")
    vat_rate: float | None = Field(None, alias="vatRate")
    tax_pin: str | None = Field(None, alias="taxPin")
    website: str | None = None
    # True when a logo is set; the binary is served from a dedicated endpoint
    # so the JSON never carries a path.
    has_logo: bool = Field(False, alias="hasLogo")
    # Per-owner module entitlements: module_key -> effective enabled state
    # (missing owner_module_settings row = enabled). The UI bootstrap reads
    # this map to hide nav entries and gate routes for disabled modules.
    enabled_modules: dict[str, bool] = Field(
        default_factory=dict, alias="enabledModules"
    )
    updated_at: datetime | None = Field(None, alias="updatedAt")
    reporting_timezone: str = Field(alias="reportingTimezone")
    reporting_date: str = Field(alias="reportingDate")

    model_config = {"populate_by_name": True, "from_attributes": True}


class ModuleSettingState(BaseModel):
    """Effective entitlement state of one application module.

    ``enabled`` is the RESOLVED state (explicit override, or the default-on
    when no ``owner_module_settings`` row exists). ``essential`` marks core
    modules that can never be disabled (the UI renders them locked).
    """

    module_key: str = Field(alias="moduleKey")
    enabled: bool
    essential: bool

    model_config = {"populate_by_name": True}


class ModuleSettingsResponse(BaseModel):
    """Every module key with its effective state (GET /owner/modules)."""

    modules: list[ModuleSettingState]


class ModuleSettingUpdate(BaseModel):
    """PATCH /platform/owners/{owner_id}/modules/{module_key} body."""

    enabled: bool


class PlatformOwnerSummary(BaseModel):
    """One organisation as listed on the platform-operator (super admin) surface.

    Identity and counts only: the operator manages organisations and their
    entitlements, never their business data (ADR-0011).
    """

    id: uuid.UUID
    full_name: str = Field(alias="fullName")
    slug: str
    status: str
    members: int = 0
    admins: int = 0
    created_at: datetime | None = Field(None, alias="createdAt")

    model_config = {"populate_by_name": True, "from_attributes": True}


class OrganisationSelfCreate(BaseModel):
    """POST /owner/organisations: a new organisation the caller will run."""

    name: str = Field(..., min_length=1, max_length=255)
    slug: str | None = Field(
        None,
        max_length=40,
        description="Short name used in links; derived from the name when empty",
    )

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        from app.modules.platform.schemas import _check_name

        return _check_name(value)

    @field_validator("slug")
    @classmethod
    def _slug(cls, value: str | None) -> str | None:
        from app.modules.platform.schemas import _check_slug

        return _check_slug(value) if value and value.strip() else None


class OrganisationSummary(BaseModel):
    """An organisation the caller belongs to, with their role there."""

    id: uuid.UUID
    slug: str
    name: str
    role: str


class OrganisationDetails(OrganisationSummary):
    """An organisation the caller runs, as the Settings list shows it."""

    address: str | None = None
    city: str | None = None
    email: str | None = None
    phone: str | None = None
    tax_pin: str | None = Field(None, alias="taxPin")
    primary_colour: str = Field(
        alias="primaryColour", description="Brand primary on documents"
    )
    accent_colour: str = Field(
        alias="accentColour", description="Brand accent on documents"
    )
    has_logo: bool = Field(False, alias="hasLogo")
    # Changes whenever the logo changes, so clients can re-fetch it.
    updated_at: datetime | None = Field(None, alias="updatedAt")

    model_config = {"populate_by_name": True}


class PlatformOwnersResponse(BaseModel):
    """Every owner profile (GET /platform/owners)."""

    owners: list[PlatformOwnerSummary]


class OwnerInfo(BaseModel):
    """DTO passed into PDF/email rendering .

    Built from either the live profile or an immutable snapshot, so the
    renderer never depends on the global ``settings`` singleton for branding.
    """

    full_name: str = Field(..., alias="fullName")
    location_watermark: str | None = Field(None, alias="locationWatermark")
    address: str | None = None
    city: str | None = None
    email: str | None = None
    phone: str | None = None
    vat_enabled: bool = Field(False, alias="vatEnabled")
    vat_rate: float | None = Field(None, alias="vatRate")
    tax_pin: str | None = Field(None, alias="taxPin")
    website: str | None = None
    logo_storage_key: str | None = None
    # Jurisdiction (frozen on the snapshot at issue time) so the renderer can
    # resolve the jurisdiction-aware compliance-reference label (PO-10)
    # without reading the live profile.
    jurisdiction: str | None = None
    # Brand line and payment details (Settings > Branding / Payment
    # details), frozen on the snapshot for issued documents.
    document_name: str | None = None
    tagline: str | None = None
    payment_details: dict | None = None

    model_config = {"populate_by_name": True, "from_attributes": True}


class PurchaseOrderSettingsDefaults(BaseModel):
    """Resolved org-scoped defaults applied when creating a Purchase Order.

    Built by the owner service from the live profile, with the built-in
    constants substituted whenever a field was never set. Consumed by
    ``PurchaseOrderService.create`` to fill omitted fields at create time only.
    """

    terms_and_conditions: str
    send_message: str | None = None
    jurisdiction: str


class SalesPriceListEntry(BaseModel):
    """One product row of the Sales Desk price list, worked out on the server."""

    id: uuid.UUID = Field(description="Catalogue product id")
    name: str
    category: str
    kind: ProductKind
    usd_price: Decimal = Field(
        description="List price in USD, per user per month or per unit"
    )
    usd_per_seat_year: Decimal | None = Field(
        description="Annual / seat column: monthly price x 12; null for a service"
    )
    usd_ten_seat_arr: Decimal | None = Field(
        description="10-seat ARR column: monthly price x 12 x 10; null for a service"
    )
    prices: dict[str, Decimal] = Field(
        description="List price by currency, for every currency that is on"
    )


class SalesPricingSettings(BaseModel):
    """Org sales pricing settings + derived price list (issue #44).

    This settings read IS the documented price-list source for the Quotes
    & pricing UI (#49): the organisation's active products (Products catalogue) with the derived
    Annual/seat and 10-seat ARR columns, the annual billing discount
    applied by the quote builder, and the display-only FX conventions
    (units of currency per 1 USD) used for the USD-equivalent column and
    the reference-currency conversions row.
    """

    catalog: list[SalesPriceListEntry]
    annual_billing_discount_pct: str = Field(
        description=(
            "Discount (percentage points) applied to the per-user/month "
            "price when a quote line is billed annually"
        )
    )
    fx_units_per_usd: dict[str, str] = Field(
        description=(
            "Display-only FX convention: units of each currency set up here per 1 USD."
        )
    )
    rates_as_of: date | None = Field(
        None, description="When the organisation last checked the rates"
    )
