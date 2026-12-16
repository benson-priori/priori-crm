"""Request and response models for Sales Desk deals."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)
from pydantic.alias_generators import to_camel

from app.common.currencies import CurrencyCode
from app.constants.enums import (
    BillingPeriod,
    DealActivityType,
    DealCloseWindow,
    DealFocus,
    DealLostReason,
    DealStage,
    DealStatus,
    FollowUpType,
    LoggedActivityType,
    QuoteDisplayStatus,
    QuoteStatus,
)
from app.modules.members.schemas import PersonResponse


class _Request(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


def _text(value: str) -> str:
    if not value.strip():
        raise ValueError("Write a short note")
    return value.strip()


class FollowUp(_Request):
    """The next contact planned on a deal."""

    date: date
    type: FollowUpType = FollowUpType.CALL
    note: str | None = Field(None, max_length=500, description="What needs to happen")


class _DealFields(_Request):
    description: str | None = Field(None, max_length=5000)
    probability: int | None = Field(
        None,
        ge=0,
        le=100,
        strict=True,
        description="Chance of winning in percent; null uses the stage's",
    )

    @field_validator("name", check_fields=False)
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.strip():
            raise ValueError("Give the opportunity a name")
        return value.strip()


class DealCreate(_DealFields):
    """A new deal. It starts open."""

    company_id: UUID
    owner_id: UUID = Field(description="Sales rep")
    name: str = Field(max_length=255, description="What is being sold")
    value: Decimal = Field(
        Decimal("0"),
        ge=0,
        max_digits=15,
        decimal_places=2,
        description="Annual value in the deal's currency; 0 when not priced yet",
    )
    currency: CurrencyCode | None = Field(
        None,
        description=(
            "Defaults to the company's. Must be turned on. A company that is a "
            "customer gets a billing profile in it if they have none"
        ),
    )
    expected_close: date
    stage: DealStage = DealStage.ACTIVATION
    follow_up: FollowUp | None = None


class DealUpdate(_DealFields):
    """Change a deal. Only the fields sent are changed."""

    company_id: UUID | None = Field(None, description="Locked once it has a quote")
    owner_id: UUID | None = None
    name: str | None = Field(None, max_length=255)
    value: Decimal | None = Field(None, ge=0, max_digits=15, decimal_places=2)
    currency: CurrencyCode | None = Field(
        None, description="Locked once the deal has a quote"
    )
    expected_close: date | None = None
    stage: DealStage | None = None


class DealStageRequest(_Request):
    stage: DealStage


class DealActivityCreate(_Request):
    """Something that happened on the deal, today or earlier."""

    type: LoggedActivityType = LoggedActivityType.NOTE
    note: str = Field(max_length=5000, description="What happened")
    activity_date: date | None = Field(None, description="Defaults to today")
    follow_up: FollowUp | None = Field(
        None,
        description=(
            "The next follow-up: a new one, or null when there is none left. "
            "Leave it out to keep the one planned"
        ),
    )

    _note = field_validator("note")(_text)


class DealCloseRequest(_Request):
    """Win or lose a deal. Losing one needs a reason."""

    result: Literal["won", "lost"]
    reason: DealLostReason | None = Field(None, description="Why it was lost")
    note: str | None = Field(None, max_length=5000)

    @model_validator(mode="after")
    def _reason_when_lost(self) -> "DealCloseRequest":
        if self.result == "lost" and self.reason is None:
            raise ValueError("Choose why the deal was lost")
        if self.result == "won" and self.reason is not None:
            raise ValueError("Only a lost deal has a reason")
        return self


class DealParkRequest(_Request):
    """Move a deal to the future pipeline until a later date."""

    parked_until: date = Field(description="Day to pick it up again, after today")
    note: str = Field(max_length=5000, description="Why it waits")

    _note = field_validator("note")(_text)


class DealFilterParams(BaseModel):
    """What narrows the pipeline list, its counts, its totals and its export."""

    owner_id: UUID | None = None
    company_id: UUID | None = None
    stage: DealStage | None = None
    currency: str | None = None
    close: DealCloseWindow | None = None
    focus: DealFocus | None = None
    search: str | None = None


# Responses


class DealBillingProfileResponse(BaseModel):
    """Drawer billing line, joined from the customer's billing profile

    matching the deal currency (e.g. "Billing to NDG-KES · 14 days ·
    VAT 16% · Not synced").
    """

    code: str
    payment_terms: str
    tax_treatment: str
    synced: bool

    model_config = {"from_attributes": True}


class DealActivityResponse(BaseModel):
    """One line of the deal's history."""

    id: UUID
    type: DealActivityType
    stage_label: str = Field(description="Where the deal stood at the time")
    note: str
    activity_date: date
    author: PersonResponse | None = Field(description="Null: written by the system")
    created_at: datetime


class DealCompany(BaseModel):
    id: UUID
    name: str
    contact: str | None
    customer_id: UUID | None = Field(description="Null: not a customer yet")


class FollowUpResponse(BaseModel):
    date: date
    type: FollowUpType
    note: str | None
    overdue: bool


class DealSummaryRow(BaseModel):
    """A deal as the pipeline lists it. Every derived value is worked out here."""

    id: UUID
    deal_number: str
    name: str
    company: DealCompany
    owner: PersonResponse
    value: Decimal
    currency: str
    stage: DealStage
    stage_label: str
    status: DealStatus
    probability: Decimal = Field(
        description="Chance of winning in percent: 100 won, 0 lost"
    )
    probability_override: int | None = Field(
        description="Set by hand; null when the stage's is used"
    )
    weighted_value: Decimal = Field(description="Value times the probability")
    expected_close: date | None = Field(
        description="Null only on deals from before a close date was asked for"
    )
    close_overdue: bool
    follow_up: FollowUpResponse | None
    last_activity_on: date
    last_activity_type: DealActivityType | None
    idle_days: int = Field(description="Days since it was last worked on")
    is_stalled: bool = Field(description="Open and untouched for over 14 days")
    is_high_value: bool
    needs_attention: bool = Field(
        description="Stalled, or past its close or follow-up date"
    )
    closed_on: date | None
    close_reason: str | None
    close_note: str | None
    parked_until: date | None
    resume_stage: DealStage | None
    created_at: datetime
    updated_at: datetime
    version: int


class DealResponse(DealSummaryRow):
    """A deal in full."""

    description: str | None
    activities: list[DealActivityResponse] = Field(description="Newest first")
    has_quotes: bool = Field(
        description="It has a quote, so its company and currency are fixed"
    )
    billing_profile: DealBillingProfileResponse | None = Field(
        description="How the customer is billed in this currency, once it is one"
    )
    quotes: list["DealQuoteSummary"] = Field(
        description="Business Central quotes of this deal, newest first"
    )


class DealStageTotal(BaseModel):
    stage: DealStage
    stage_label: str
    deal_count: int
    value: Decimal
    weighted_value: Decimal


class DealAttentionCounts(BaseModel):
    """How many open deals each focus filter would show."""

    attention: int
    high_value: int
    follow_up_overdue: int
    closing_soon: int
    stalled: int


class DealPipelineSummary(BaseModel):
    """The pipeline header, in one currency and over the filters sent."""

    currency: str
    all: int
    open: int
    won: int
    lost: int
    parked: int
    open_value: Decimal
    weighted_value: Decimal
    stages: list[DealStageTotal]
    attention: DealAttentionCounts = Field(
        description="Ignores the focus filter, so its choices keep their counts"
    )
    open_by_currency: dict[str, int] = Field(
        description="Open deals in each currency, whatever currency was asked for"
    )


# QUOTES INTEGRATION (issue #44) — Sales Desk front-end over the EXISTING
# quotes module. No parallel quote entity: these schemas only shape the
# prefill request and the screen-contract projections of existing quotes.


class DealQuoteLineInput(BaseModel):
    """One quote-builder line: product + seats + billing period + discount.

    The server derives all prices (catalog list price, FX conversion,
    annual/extra discounts); the client never sends an amount.
    """

    product: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Product name (must match an active product in the organisation's products catalogue)",
    )
    product_id: UUID | None = Field(
        None,
        alias="productId",
        description=(
            "Catalog product id. When sent it wins over the name, so a "
            "product renamed since the builder loaded still resolves."
        ),
    )
    seats: int = Field(..., gt=0, description="Number of seats/licences")
    billing_period: BillingPeriod = Field(
        BillingPeriod.MONTHLY,
        alias="billingPeriod",
        description="monthly (list price x 1 month) or annual (-15%, x 12 months)",
    )
    extra_discount_pct: Decimal = Field(
        Decimal("0"),
        ge=0,
        lt=100,
        decimal_places=2,
        alias="extraDiscountPct",
        description="Extra discount % applied on top of the billing-period price",
    )

    model_config = {"populate_by_name": True}


class DealQuoteCreateRequest(BaseModel):
    """Request body for POST /deals/{id}/quotes (prefill flow).

    Customer, reference and totals are server-derived; the currency
    defaults to the deal currency and picks the customer's matching
    billing profile.
    """

    lines: list[DealQuoteLineInput] = Field(
        ..., min_length=1, description="Quote-builder lines (at least one)"
    )
    currency: CurrencyCode | None = Field(
        None,
        description=("Billing currency; defaults to the deal currency."),
    )
    due_date: date | None = Field(
        None,
        alias="dueDate",
        description="Quote expiry date; defaults to 30 days from today",
    )
    notes: str | None = Field(
        None, max_length=5000, description="Customer-facing notes/terms"
    )

    model_config = {"populate_by_name": True}


class DealQuoteLinePreview(BaseModel):
    """Builder support fields for one line (all server-computed)."""

    product: str
    product_id: UUID | None = None
    seats: int
    billing_period: BillingPeriod
    extra_discount_pct: Decimal
    list_price_per_user_month: Decimal = Field(
        description="Catalog list price per user/month in the quote currency"
    )
    discounted_price_per_user_month: Decimal = Field(
        description=(
            "Per user/month after the annual billing discount (annual "
            "lines) and the extra discount"
        )
    )
    months: int = Field(description="Months billed: 1 (monthly) or 12 (annual)")
    unit_price: Decimal = Field(
        description="Per-seat price for the billing period (discounted x months)"
    )
    line_total: Decimal = Field(
        description="seats x unit_price, computed by the quotes service"
    )
    period_label: str = Field(description='"per month" or "per year"')
    tax_type: str = Field(
        description="Line tax treatment derived from the billing profile"
    )


class DealQuoteConversionsRow(BaseModel):
    """The total in both currencies, for the totals block.

    Display-only FX convention; nothing here is persisted
    (design: "~= $1,489.44").
    """

    usd: Decimal
    kes: Decimal


class DealQuotePreviewResponse(BaseModel):
    """Builder support payload: per-line prices + totals + profile banner.

    Totals are produced exclusively by the existing
    BaseDocumentService.calculate_totals delegation — this response only
    projects them for the screen.
    """

    currency: str
    lines: list[DealQuoteLinePreview]
    subtotal: Decimal
    tax_label: str = Field(
        description='VAT line label from the billing profile (e.g. "VAT 16%")'
    )
    tax_total: Decimal
    total_due: Decimal
    conversions: DealQuoteConversionsRow
    billing_profile: DealBillingProfileResponse = Field(
        description=(
            'Profile banner data ("Posts to {code} * {terms} * {tax} * synced")'
        )
    )


class DealQuoteSummary(BaseModel):
    """A linked quote as the deal detail / quotes rail renders it.

    Projection of an EXISTING quote row: reference, company,
    billing-profile code, currency chip, total in the quote currency AND
    its server-computed USD equivalent, date and status.
    """

    id: UUID
    quote_number: str
    quote_reference: str = Field(description='User-facing reference ("Q-2031" style)')
    deal_id: UUID | None
    customer_id: UUID
    company_name: str
    billing_profile_code: str | None = Field(
        description=(
            "Accounting code of the billing profile matching the quote "
            "currency; null when the customer has none in that currency"
        )
    )
    currency: str
    total_due: Decimal
    total_usd_equivalent: Decimal = Field(
        description=(
            "Server-computed USD equivalent of total_due per the org FX "
            "display conventions"
        )
    )
    transaction_date: date
    due_date: date
    status: QuoteStatus
    display_status: QuoteDisplayStatus = Field(
        description=(
            "Sales Desk display state: Draft <- draft|expired, Pending <- "
            "sent|approved, Synced <- invoiced. Display-only; `status` "
            "remains the source of truth."
        )
    )
    created_at: datetime
