"""Organisation settings sections.

Each section is a Pydantic model that owns its fields, defaults and
validation. Only the values an organisation changed are stored
(``organisation_settings.value``); everything else resolves to the defaults
below, so a field added later needs no data migration and a never-touched
organisation behaves exactly as the app did before settings existed.

Defaults reproduce today's hard-coded behaviour: the purple/indigo palette,
en-KE, the ``REPORTING_TIMEZONE`` deployment setting, the mixed date and
currency formats each surface already prints (``"default"``), and the seed
constants in ``app.constants.settings_defaults`` (exchange rate, billing
defaults, annual discount, stage probabilities, rep target, onboarding
tasks, purchase order terms) and 30-day terms. The product catalogue is not
an organisation setting.

Stored values and API values are JSON-mode dumps: decimals travel as strings.
"""

import re
import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic.alias_generators import to_camel

from app.common.currencies import CurrencyCode
from app.common.validators import (
    PASSWORD_MIN_LENGTH,
    validate_country_code,
)
from app.constants.enums import (
    BillingPaymentTerms,
    Currency,
    DealStage,
    PurchaseCategory,
    TaxTreatment,
    UserRole,
)
from app.constants.settings_defaults import (
    DEFAULT_ANNUAL_BILLING_DISCOUNT_PCT,
    DEFAULT_BILLING_PROFILE_DEFAULTS,
    DEFAULT_DEAL_STAGE_PROBABILITIES,
    DEFAULT_FX_UNITS_PER_USD,
    DEFAULT_HIGH_VALUE_DEALS,
    DEFAULT_ONBOARDING_TASKS,
    DEFAULT_ORG_JURISDICTION,
    DEFAULT_PURCHASE_ORDER_TERMS,
    DEFAULT_REP_QUOTAS,
    MAX_DEFAULT_SEND_MESSAGE_LENGTH,
    MAX_DEFAULT_TERMS_LENGTH,
    MAX_ONBOARDING_TASK_LABEL_LENGTH,
    MAX_ONBOARDING_TEMPLATE_TASKS,
)
from app.lib.config import settings

DEFAULT_PRIMARY_COLOUR = "#912b90"
DEFAULT_SECONDARY_COLOUR = "#2c1a54"
DEFAULT_ACCENT_COLOUR = "#3ab3e5"

_HEX_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")
_HTTPS_URL = re.compile(r"^https://[^\s/$.?#][^\s<>\"]*$", re.IGNORECASE)
_LOCALE = re.compile(r"^[a-zA-Z]{2,3}(-[a-zA-Z0-9]{2,8})*$")
_DOMAIN = re.compile(
    r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$"
)

# WCAG AA for normal text. Both brand colours carry white text (buttons,
# table headers on documents), so each must reach it against white.
_MIN_CONTRAST_ON_WHITE = 4.5


def _relative_luminance(hex_colour: str) -> float:
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_with_white(hex_colour: str) -> float:
    """WCAG contrast ratio of a colour against white."""
    return 1.05 / (_relative_luminance(hex_colour) + 0.05)


def _hex_colour(value: str) -> str:
    if not isinstance(value, str) or not _HEX_COLOUR.match(value.strip()):
        raise ValueError("Use a six-digit hex colour such as #912b90")
    return value.strip().lower()


def single_line_text(value: str | None) -> str | None:
    """Trimmed one-line text that is safe to print in emails and PDFs.

    Line breaks, quotes and angle brackets are refused rather than escaped:
    these values are printed in email headers and document markup, where
    each of them can change the meaning of what surrounds it.
    """
    if value is None:
        return None
    value = value.strip()
    if any(ch in value for ch in '\r\n<>"'):
        raise ValueError("Names cannot contain line breaks, quotes or angle brackets")
    return value or None


def _text_bearing_colour(value: str) -> str:
    """A colour that white text sits on: it must reach WCAG AA against white."""
    value = _hex_colour(value)
    if contrast_with_white(value) < _MIN_CONTRAST_ON_WHITE:
        raise ValueError(
            "This colour is too light to carry white text; choose a darker shade"
        )
    return value


class SectionModel(BaseModel):
    """Base for every section: camelCase on the wire, no unknown keys."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


class BrandingSettings(SectionModel):
    """How the organisation is named in the app and in emails.

    The logo and app icon are images with their own endpoints; colours have
    their own section.
    """

    display_name: str | None = Field(
        None,
        max_length=100,
        description=(
            "Name shown in the app, the tab title and email subjects; "
            "empty means the organisation's business name"
        ),
    )
    email_sender_name: str | None = Field(
        None,
        max_length=100,
        description="Sender name on outgoing email; empty means the display name",
    )
    email_footer: str | None = Field(
        None,
        max_length=500,
        description="Text at the foot of every email the organisation sends",
    )
    support_email: EmailStr | None = Field(
        None,
        description="Where emails tell people to write with questions",
    )
    terms_url: str | None = Field(
        None,
        max_length=300,
        description="Link to the organisation's terms, in emails and the app menu",
    )
    privacy_url: str | None = Field(
        None,
        max_length=300,
        description="Link to the organisation's privacy notice, in emails and the app menu",
    )
    document_name: str | None = Field(
        None,
        max_length=60,
        description=(
            "Short name printed beside the logo on documents; empty means "
            "the logo alone (or the business name when there is no logo)"
        ),
    )
    tagline: str | None = Field(
        None,
        max_length=120,
        description="One line printed under the name on documents",
    )

    @field_validator("display_name", "email_sender_name", "document_name", "tagline")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return single_line_text(value)

    @field_validator("email_footer")
    @classmethod
    def _footer(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if "<" in value or ">" in value:
            raise ValueError("The footer is plain text; remove angle brackets")
        return value or None

    @field_validator("support_email", mode="before")
    @classmethod
    def _support_email(cls, value: str | None) -> str | None:
        if value is None or not str(value).strip():
            return None
        return str(value).strip().lower()

    @field_validator("terms_url", "privacy_url")
    @classmethod
    def _https_link(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip()
        if not _HTTPS_URL.match(value):
            raise ValueError(
                "Use a full https:// link, such as https://example.com/terms"
            )
        return value


class ColourSettings(SectionModel):
    """The organisation's colours on screen and on documents."""

    primary: str = Field(
        DEFAULT_PRIMARY_COLOUR,
        description="Buttons, links and the selected menu entry",
    )
    secondary: str = Field(
        DEFAULT_SECONDARY_COLOUR,
        description="Dark brand colour: headings and document table headers",
    )
    accent: str = Field(
        DEFAULT_ACCENT_COLOUR,
        description="Highlights such as the Sent status and charts",
    )
    document_header: str | None = Field(
        None,
        description=(
            "Brand primary on documents: table headers on PDFs; empty means "
            "the secondary colour"
        ),
    )
    document_accent: str | None = Field(
        None,
        description=(
            "Brand accent on documents: summary panels on PDF statements; "
            "empty means the primary colour"
        ),
    )

    @field_validator("primary", "secondary")
    @classmethod
    def _check_text_bearing(cls, value: str) -> str:
        return _text_bearing_colour(value)

    @field_validator("accent")
    @classmethod
    def _check_accent(cls, value: str) -> str:
        # Used for marks and fills, never under text, so no contrast floor.
        return _hex_colour(value)

    @field_validator("document_header", "document_accent")
    @classmethod
    def _check_document_colour(cls, value: str | None) -> str | None:
        if value is None or not str(value).strip():
            return None
        return _text_bearing_colour(value)

    @property
    def printed_header(self) -> str:
        """The brand primary as documents print it."""
        return self.document_header or self.secondary

    @property
    def printed_accent(self) -> str:
        """The brand accent as documents print it."""
        return self.document_accent or self.primary


_PAYBILL = re.compile(r"^\d{5,7}$")
_PAYMENT_ACCOUNT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 -]{0,33}$")


def _payment_account(value: str) -> str:
    value = " ".join((value or "").split())
    if not _PAYMENT_ACCOUNT.match(value):
        raise ValueError("Use letters, digits, spaces and hyphens only (up to 34)")
    return value


class MpesaDetails(SectionModel):
    """The M-Pesa paybill a customer pays an invoice into."""

    paybill: str = Field(description="Paybill (business) number, 5 to 7 digits")
    account: str = Field(description="Account number the customer enters")
    name: str | None = Field(None, max_length=100, description="Name shown on M-Pesa")

    @field_validator("paybill")
    @classmethod
    def _check_paybill(cls, value: str) -> str:
        value = (value or "").strip()
        if not _PAYBILL.match(value):
            raise ValueError("A paybill number is 5 to 7 digits")
        return value

    @field_validator("account")
    @classmethod
    def _check_account(cls, value: str) -> str:
        return _payment_account(value)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str | None) -> str | None:
        return single_line_text(value)


class BankDetails(SectionModel):
    """The bank account a customer pays an invoice into."""

    account_name: str = Field(max_length=100, description="Name on the account")
    account_number: str = Field(description="Account number or IBAN")
    currency: CurrencyCode = Field(description="Currency of the account")
    bank_name: str = Field(max_length=100, description="Bank")
    branch: str | None = Field(None, max_length=100, description="Branch")
    swift_code: str | None = Field(
        None, description="SWIFT/BIC, for payments from abroad"
    )

    @field_validator("account_name", "bank_name", "branch")
    @classmethod
    def _check_text(cls, value: str | None) -> str | None:
        return single_line_text(value)

    @field_validator("account_name", "bank_name")
    @classmethod
    def _required(cls, value: str | None) -> str:
        if not value:
            raise ValueError("This is required")
        return value

    @field_validator("account_number")
    @classmethod
    def _check_number(cls, value: str) -> str:
        return _payment_account(value)

    @field_validator("swift_code")
    @classmethod
    def _check_swift(cls, value: str | None) -> str | None:
        value = (value or "").strip().upper()
        if not value:
            return None
        if not re.fullmatch(r"[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?", value):
            raise ValueError("A SWIFT code is 8 or 11 letters and digits")
        return value


class PaymentSettings(SectionModel):
    """How customers pay: printed on every invoice, never on quotes.

    Admin-only, recorded in the settings history, and frozen onto each
    invoice when it is issued, so changing the account here can never
    redirect payment of an invoice already sent.
    """

    mpesa: MpesaDetails | None = Field(None, description="M-Pesa paybill details")
    bank: BankDetails | None = Field(None, description="Bank transfer details")


DateStyle = Literal["default", "day_month_year", "month_day_year", "numeric", "iso"]
CurrencyDisplay = Literal["default", "symbol", "code"]


class LocaleSettings(SectionModel):
    """Language, time zone and how dates and amounts are written."""

    locale: str = Field(
        "en-KE",
        description="BCP 47 locale for amounts and dates on screen",
    )
    time_zone: str = Field(
        default_factory=lambda: settings.REPORTING_TIMEZONE,
        description="IANA time zone that decides the organisation's 'today'",
    )
    date_style: DateStyle = Field(
        "default",
        description=(
            "default keeps each surface's current format; the others apply "
            "one format everywhere"
        ),
    )
    currency_display: CurrencyDisplay = Field(
        "default",
        description=(
            "default keeps each surface's current labels; symbol writes "
            "Ksh/$; code writes KES/USD"
        ),
    )
    allow_locale_override: bool = Field(
        True,
        description="Members may pick their own locale for the screen",
    )
    allow_time_zone_override: bool = Field(
        False,
        description="Members may pick their own time zone for times on screen",
    )
    clock: Literal["locale", "12h", "24h"] = Field(
        "locale",
        description="How times are written; locale follows the locale's custom",
    )
    # Sunday: what the calendars showed before this setting existed.
    first_day_of_week: Literal["monday", "sunday", "saturday"] = Field(
        "sunday",
        description="The first column of every calendar",
    )
    fiscal_year_start_month: int = Field(
        1,
        ge=1,
        le=12,
        description=(
            "Month the financial year starts; 'This year' and 'This quarter' "
            "in reports follow it"
        ),
    )

    @field_validator("locale")
    @classmethod
    def _check_locale(cls, value: str) -> str:
        value = (value or "").strip()
        if not _LOCALE.match(value):
            raise ValueError("Use a locale such as en-KE or en-GB")
        return value

    @field_validator("time_zone")
    @classmethod
    def _check_time_zone(cls, value: str) -> str:
        value = (value or "").strip()
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Use a time zone such as Africa/Nairobi") from exc
        return value


class BillingDefaults(SectionModel):
    """What a new customer's billing profile starts with in one currency."""

    payment_terms: BillingPaymentTerms
    tax_treatment: TaxTreatment
    credit_limit: Decimal = Field(
        ge=0,
        max_digits=15,
        decimal_places=2,
        description="In the profile's own currency",
    )


def _seed_billing(currency: str) -> BillingDefaults:
    seed = DEFAULT_BILLING_PROFILE_DEFAULTS[currency]
    return BillingDefaults(
        payment_terms=seed["payment_terms"],
        tax_treatment=seed["tax_treatment"],
        credit_limit=Decimal(seed["credit_limit"]),
    )


def _seed_rate(currency: str) -> Decimal:
    return Decimal(DEFAULT_FX_UNITS_PER_USD[currency])


class MoneySettings(SectionModel):
    """The exchange rate, and the billing profile defaults for new customers.

    The rate is Kenyan shillings per 1 US dollar. It converts amounts for
    display (USD equivalents, the quote builder's conversions row) and
    prices the catalogue in shillings; no stored amount is ever converted.
    Tax rates are statutory and stay outside settings.
    """

    kes_per_usd: Decimal = Field(
        default_factory=lambda: _seed_rate("KES"),
        gt=0,
        max_digits=14,
        decimal_places=6,
        description="Kenyan shillings per US dollar",
    )
    rates_as_of: date | None = Field(
        None,
        description="When the rate was last checked; shown beside conversions",
    )
    usd_billing: BillingDefaults = Field(
        default_factory=lambda: _seed_billing("USD"),
        description="A new customer's USD billing profile",
    )
    kes_billing: BillingDefaults = Field(
        default_factory=lambda: _seed_billing("KES"),
        description="A new customer's KES billing profile",
    )
    reporting_currency: CurrencyCode = Field(
        "KES",
        description=(
            "Currency reports, statements and the dashboard open in; must be "
            "turned on in Currencies"
        ),
    )


class CurrencyEntry(SectionModel):
    """One currency the organisation has set up."""

    code: CurrencyCode = Field(description="ISO 4217 code, e.g. EUR")
    enabled: bool = Field(
        True,
        description=(
            "Off: nothing new can use it; what already does can still be "
            "edited, issued, paid and reported"
        ),
    )
    kes_rate: Decimal | None = Field(
        None,
        gt=0,
        max_digits=14,
        decimal_places=6,
        description=(
            "Kenyan shillings for one unit. Empty for KES, and for USD, whose "
            "rate is kesPerUsd in Money and tax"
        ),
    )
    billing: BillingDefaults | None = Field(
        None,
        description=(
            "What a customer's billing profile in this currency starts with. "
            "Empty: the USD terms and tax treatment, with the USD credit limit "
            "converted. KES and USD have theirs in Money and tax"
        ),
    )

    @model_validator(mode="after")
    def _rate_in_one_place(self) -> "CurrencyEntry":
        if self.code in tuple(Currency):
            if self.kes_rate is not None or self.billing is not None:
                raise ValueError(
                    f"The {self.code} rate and billing defaults are set in "
                    "Money and tax"
                )
        elif self.kes_rate is None:
            raise ValueError(
                f"Enter how many Kenyan shillings one {self.code} is worth"
            )
        return self


class CurrencySettings(SectionModel):
    """The currencies an organisation uses, and what each is worth in shillings.

    KES is always on, because VAT is declared in it. USD is always listed,
    because list prices and Sales Desk totals are kept in it, but can be off.
    """

    currencies: list[CurrencyEntry] = Field(
        default_factory=lambda: [CurrencyEntry(code=code) for code in Currency],
        description="Every currency set up here, in the order screens list them",
    )
    rates_as_of: date | None = Field(
        None, description="When these rates were last checked"
    )

    @field_validator("currencies")
    @classmethod
    def _check_list(cls, value: list[CurrencyEntry]) -> list[CurrencyEntry]:
        by_code = {entry.code: entry for entry in value}
        if len(by_code) != len(value):
            raise ValueError("Each currency can be listed only once")
        if Currency.USD not in by_code:
            raise ValueError("USD cannot be removed. Turn it off instead")
        if Currency.KES not in by_code or not by_code[Currency.KES].enabled:
            raise ValueError("KES is always on: VAT is declared in it")
        return value

    @property
    def codes(self) -> list[str]:
        return [entry.code for entry in self.currencies]

    @property
    def enabled_codes(self) -> list[str]:
        return [entry.code for entry in self.currencies if entry.enabled]

    def entry(self, code: str) -> CurrencyEntry:
        """The currency set up as ``code``; ``ValueError`` for an unknown one."""
        for entry in self.currencies:
            if entry.code == code:
                return entry
        raise ValueError(f"No exchange rate for currency: {code!r}")


_PREFIX = re.compile(r"^[A-Z][A-Z0-9]{0,7}$")


def _terms_field(description: str, default: str | None = None) -> Any:
    return Field(default, max_length=MAX_DEFAULT_TERMS_LENGTH, description=description)


def _message_field(description: str) -> Any:
    return Field(
        None, max_length=MAX_DEFAULT_SEND_MESSAGE_LENGTH, description=description
    )


class DocumentSettings(SectionModel):
    """Defaults for new documents; documents already created keep theirs.

    Numbers continue across a prefix change: IN-0101 is followed by
    INV-0102, never by a reused number.
    """

    invoice_due_days: int = Field(
        30, ge=0, le=365, description="Days from the invoice date to its due date"
    )
    quote_valid_days: int = Field(
        30, ge=0, le=365, description="Days from the quote date to its expiry"
    )
    expense_due_days: int = Field(
        30, ge=0, le=365, description="Days from the expense date to its due date"
    )
    invoice_prefix: str = Field("INV", description="Invoice references, as in INV-0101")
    quote_prefix: str = Field("QT", description="Quote references, as in QT-0101")
    expense_prefix: str = Field("EXP", description="Expense references, as in EXP-0101")
    purchase_order_prefix: str = Field(
        "PO", description="Purchase order references, as in PO-000101"
    )
    invoice_terms: str | None = _terms_field("Terms printed on new invoices")
    quote_terms: str | None = _terms_field("Terms printed on new quotes")
    purchase_order_terms: str | None = _terms_field(
        "Terms printed on new purchase orders", DEFAULT_PURCHASE_ORDER_TERMS
    )
    invoice_message: str | None = _message_field("Email text when sending an invoice")
    quote_message: str | None = _message_field("Email text when sending a quote")
    purchase_order_message: str | None = _message_field(
        "Email text when sending a purchase order"
    )
    jurisdiction: str = Field(
        DEFAULT_ORG_JURISDICTION,
        description=(
            "Country (ISO 3166-1 alpha-2) whose tax reference label documents use"
        ),
    )

    @field_validator(
        "invoice_prefix", "quote_prefix", "expense_prefix", "purchase_order_prefix"
    )
    @classmethod
    def _check_prefix(cls, value: str) -> str:
        value = (value or "").strip().upper()
        if not _PREFIX.match(value):
            raise ValueError(
                "Use 1 to 8 capital letters or digits, starting with a letter"
            )
        return value

    @field_validator(
        "invoice_terms",
        "quote_terms",
        "purchase_order_terms",
        "invoice_message",
        "quote_message",
        "purchase_order_message",
    )
    @classmethod
    def _blank_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return value.strip() or None

    @field_validator("jurisdiction", mode="before")
    @classmethod
    def _check_jurisdiction(cls, value: str | None) -> str:
        return validate_country_code(value) or DEFAULT_ORG_JURISDICTION

    def reference_prefix(self, document: str) -> str:
        """The reference prefix of ``invoice``, ``quote``, ``expense`` or ``purchase_order``."""
        return getattr(self, f"{document}_prefix")


def _seed_probabilities() -> dict[str, Decimal]:
    return {
        stage: Decimal(value).normalize()
        for stage, value in DEFAULT_DEAL_STAGE_PROBABILITIES.items()
    }


#: Highest yearly quota that can be entered.
MAX_REP_QUOTA = Decimal("999999999999.99")


class SalesDeskSettings(SectionModel):
    """Pipeline weighting, rep quotas, the annual discount and the onboarding
    checklist.

    The onboarding tasks are copied onto each new checklist; the version
    moves every time they change, and each checklist records the version it
    was created from. Existing checklists are never changed.
    """

    stage_probabilities: dict[str, Decimal] = Field(
        default_factory=_seed_probabilities,
        description="Chance of winning a deal at each open stage, 0 to 1",
    )
    high_value: dict[CurrencyCode, Decimal] = Field(
        default_factory=lambda: {
            currency: Decimal(amount)
            for currency, amount in DEFAULT_HIGH_VALUE_DEALS.items()
        },
        description=(
            "Value from which an open deal counts as high value, per currency; "
            "a currency left out has no such deals"
        ),
    )
    default_rep_quota: dict[CurrencyCode, Decimal] = Field(
        default_factory=lambda: {
            currency: Decimal(quota) for currency, quota in DEFAULT_REP_QUOTAS.items()
        },
        description=(
            "Value a rep without a quota of their own should win in a year, per "
            "currency; a currency left out has no quota"
        ),
    )
    rep_quotas: dict[str, dict[CurrencyCode, Decimal]] = Field(
        default_factory=dict,
        description=(
            "Yearly quotas per rep (user id) and currency; a currency left out "
            "takes the default"
        ),
    )
    annual_billing_discount_pct: Decimal = Field(
        default_factory=lambda: Decimal(DEFAULT_ANNUAL_BILLING_DISCOUNT_PCT),
        ge=0,
        lt=100,
        max_digits=5,
        decimal_places=2,
        description="Percentage off the monthly price when a line is billed annually",
    )
    onboarding_tasks: list[str] = Field(
        default_factory=lambda: list(DEFAULT_ONBOARDING_TASKS),
        min_length=1,
        max_length=MAX_ONBOARDING_TEMPLATE_TASKS,
        description="Tasks every new onboarding checklist starts with, in order",
    )
    onboarding_template_version: int = Field(
        2,
        ge=1,
        description="Moves when the tasks change; set by the server",
    )

    @field_validator("stage_probabilities")
    @classmethod
    def _check_probabilities(cls, value: dict[str, Decimal]) -> dict[str, Decimal]:
        expected = {stage.value for stage in DealStage}
        if set(value) != expected:
            raise ValueError("Give a probability for every open stage")
        for stage, probability in value.items():
            if not Decimal("0") <= probability <= Decimal("1"):
                raise ValueError(f"The {stage} probability must be between 0 and 1")
        # Normalised, so 0.1 and 0.10 are the same value (no false change).
        return {stage: value[stage].normalize() for stage in sorted(value)}

    @field_validator("high_value")
    @classmethod
    def _check_high_value(cls, value: dict[str, Decimal]) -> dict[str, Decimal]:
        if any(amount <= 0 for amount in value.values()):
            raise ValueError("High-value amounts must be more than zero")
        return {
            currency: value[currency].quantize(Decimal("0.01"))
            for currency in sorted(value)
        }

    @field_validator("default_rep_quota")
    @classmethod
    def _check_default_quota(cls, value: dict[str, Decimal]) -> dict[str, Decimal]:
        return _checked_quotas(value)

    @field_validator("rep_quotas")
    @classmethod
    def _check_quotas(
        cls, value: dict[str, dict[str, Decimal]]
    ) -> dict[str, dict[str, Decimal]]:
        cleaned: dict[str, dict[str, Decimal]] = {}
        for key, quotas in value.items():
            try:
                rep = str(uuid.UUID(str(key)))
            except ValueError as exc:
                raise ValueError("Each quota must belong to a person") from exc
            if quotas:
                cleaned[rep] = _checked_quotas(quotas)
        return cleaned

    @field_validator("onboarding_tasks")
    @classmethod
    def _check_tasks(cls, value: list[str]) -> list[str]:
        cleaned = []
        for label in value:
            label = (label or "").strip()
            if not label:
                raise ValueError("Tasks cannot be blank")
            if len(label) > MAX_ONBOARDING_TASK_LABEL_LENGTH:
                raise ValueError(
                    f"Tasks must be at most {MAX_ONBOARDING_TASK_LABEL_LENGTH} characters"
                )
            cleaned.append(label)
        return cleaned

    def probability(self, stage: str) -> Decimal:
        return self.stage_probabilities.get(
            str(stage), Decimal(DEFAULT_DEAL_STAGE_PROBABILITIES[str(stage)])
        )

    def yearly_quota(self, rep_id: uuid.UUID, currency: str) -> Decimal | None:
        """The rep's own quota in the currency, else the default, else none."""
        own = self.rep_quotas.get(str(rep_id), {})
        return own.get(currency, self.default_rep_quota.get(currency))


def _checked_quotas(value: dict[str, Decimal]) -> dict[str, Decimal]:
    if any(quota < 0 or quota > MAX_REP_QUOTA for quota in value.values()):
        raise ValueError("Quotas must be zero or more, and below a trillion")
    return {
        currency: value[currency].quantize(Decimal("0.01"))
        for currency in sorted(value)
    }


def _no_starting_cash() -> dict[str, Decimal]:
    return {currency.value: Decimal("0.00") for currency in Currency}


class ReportSettings(SectionModel):
    """What the income statement and the cashflow need to be told."""

    cost_of_sales_categories: list[PurchaseCategory] = Field(
        default_factory=lambda: [
            PurchaseCategory.SOFTWARE_LICENCES,
            PurchaseCategory.HARDWARE,
        ],
        description=(
            "Expense categories that count as cost of sales; the others are "
            "operating expenses"
        ),
    )
    starting_cash: dict[
        CurrencyCode, Annotated[Decimal, Field(max_digits=15, decimal_places=2)]
    ] = Field(
        default_factory=_no_starting_cash,
        description=(
            "Cash held before the first recorded payment, per currency. Added "
            "to every opening balance; negative for an overdraft"
        ),
    )

    @field_validator("cost_of_sales_categories")
    @classmethod
    def _in_list_order(cls, value: list[PurchaseCategory]) -> list[PurchaseCategory]:
        """Each category once, in the order the app lists them."""
        return [category for category in PurchaseCategory if category in value]

    @field_validator("starting_cash")
    @classmethod
    def _every_currency(cls, value: dict[str, Decimal]) -> dict[str, Decimal]:
        return {**_no_starting_cash(), **value}

    def starting_cash_in(self, currency: str) -> Decimal:
        return self.starting_cash.get(currency, Decimal("0.00"))


class SecuritySettings(SectionModel):
    """Sign-in rules for everyone in the organisation."""

    session_max_hours: int = Field(
        default_factory=lambda: settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 24,
        ge=1,
        description="Longest a sign-in lasts before signing in again",
    )
    idle_timeout_minutes: int | None = Field(
        None,
        ge=30,
        le=10080,
        description="Sign out after this long without using the app; empty turns it off",
    )
    min_password_length: int = Field(
        PASSWORD_MIN_LENGTH,
        ge=PASSWORD_MIN_LENGTH,
        le=64,
        description="Shortest password a member can set",
    )
    invitation_domains: list[str] = Field(
        default_factory=list,
        max_length=20,
        description="Email domains admins may invite; empty allows any",
    )

    @field_validator("session_max_hours")
    @classmethod
    def _within_deployment(cls, value: int) -> int:
        limit = settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 24
        if value > limit:
            raise ValueError(f"Sessions can last at most {limit} hours on this server")
        return value

    @field_validator("invitation_domains")
    @classmethod
    def _check_domains(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for raw in value:
            domain = (raw or "").strip().lower().lstrip("@")
            if not domain:
                continue
            if not _DOMAIN.match(domain):
                raise ValueError(f"'{raw}' is not a domain such as example.com")
            if domain not in cleaned:
                cleaned.append(domain)
        return cleaned

    def allows_email(self, email: str) -> bool:
        if not self.invitation_domains:
            return True
        return email.rsplit("@", 1)[-1].lower() in self.invitation_domains


@dataclass(frozen=True)
class SectionSpec:
    """A registered section: its model and who may change it."""

    key: str
    title: str
    model: type[SectionModel]
    write_roles: frozenset[UserRole]


SECTIONS: dict[str, SectionSpec] = {
    spec.key: spec
    for spec in (
        SectionSpec(
            key="branding",
            title="Branding",
            model=BrandingSettings,
            write_roles=frozenset({UserRole.ADMIN}),
        ),
        SectionSpec(
            key="colours",
            title="Colours",
            model=ColourSettings,
            write_roles=frozenset({UserRole.ADMIN}),
        ),
        SectionSpec(
            key="payments",
            title="Payment details",
            model=PaymentSettings,
            # Changing where money is paid is the classic invoice-fraud
            # move, so only admins may do it.
            write_roles=frozenset({UserRole.ADMIN}),
        ),
        SectionSpec(
            key="locale",
            title="Locale and formats",
            model=LocaleSettings,
            write_roles=frozenset({UserRole.ADMIN}),
        ),
        SectionSpec(
            key="money",
            title="Money and tax",
            model=MoneySettings,
            write_roles=frozenset({UserRole.ADMIN, UserRole.MANAGER}),
        ),
        SectionSpec(
            key="currencies",
            title="Currencies",
            model=CurrencySettings,
            write_roles=frozenset({UserRole.ADMIN}),
        ),
        SectionSpec(
            key="documents",
            title="Documents",
            model=DocumentSettings,
            write_roles=frozenset({UserRole.ADMIN, UserRole.MANAGER}),
        ),
        SectionSpec(
            key="reports",
            title="Reports",
            model=ReportSettings,
            write_roles=frozenset({UserRole.ADMIN, UserRole.MANAGER}),
        ),
        SectionSpec(
            key="sales_desk",
            title="Sales Desk",
            model=SalesDeskSettings,
            write_roles=frozenset({UserRole.ADMIN, UserRole.MANAGER}),
        ),
        SectionSpec(
            key="security",
            title="Security",
            model=SecuritySettings,
            write_roles=frozenset({UserRole.ADMIN}),
        ),
    )
}


def resolve_model[M: SectionModel](model: type[M], stored: dict[str, Any] | None) -> M:
    """Defaults overlaid with the stored overrides.

    Degrades per field: a stored value that no longer validates (a colour
    that fails a tightened rule, a removed option) falls back to its default
    instead of breaking every screen that reads settings.
    """
    values = model().model_dump(mode="json")
    for field, value in (stored or {}).items():
        if field not in values:
            continue
        candidate = {**values, field: value}
        try:
            model.model_validate(candidate)
        except ValidationError:
            continue
        values = candidate
    return model.model_validate(values)


def model_overrides(resolved: SectionModel) -> dict[str, Any]:
    """The fields of ``resolved`` that differ from its defaults, as JSON values."""
    defaults = type(resolved)().model_dump(mode="json")
    return {
        field: value
        for field, value in resolved.model_dump(mode="json").items()
        if defaults.get(field) != value
    }


def resolve_section(key: str, stored: dict[str, Any] | None) -> SectionModel:
    """One registered section, resolved (see ``resolve_model``)."""
    return resolve_model(SECTIONS[key].model, stored)


def overrides_for(key: str, resolved: SectionModel) -> dict[str, Any]:
    """The fields of a section that differ from its defaults."""
    return model_overrides(resolved)
