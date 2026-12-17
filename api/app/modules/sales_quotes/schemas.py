"""Request and response models for Sales Desk quotes."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.common.currencies import CurrencyCode
from app.common.email_outbox import EmailStatus
from app.constants.enums import (
    ProductKind,
    SalesQuoteBilling,
    SalesQuoteDisplayStatus,
)
from app.modules.members.schemas import PersonResponse

#: Most lines on one quote.
MAX_LINES = 50


class _Request(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class SalesQuoteLineInput(_Request):
    """A product and how much of it. The server works out every price."""

    product_id: UUID
    quantity: int = Field(
        gt=0, le=1_000_000, description="Seats, or units of a service"
    )
    billing: SalesQuoteBilling = Field(
        SalesQuoteBilling.ANNUAL,
        description="How seats are billed; a service is always billed once",
    )
    discount_pct: Decimal = Field(
        Decimal("0"), ge=0, le=100, decimal_places=2, description="Extra discount"
    )


class SalesQuotePreviewRequest(_Request):
    currency: CurrencyCode
    lines: list[SalesQuoteLineInput] = Field(max_length=MAX_LINES)
    quote_id: UUID | None = Field(
        None,
        description=(
            "The draft being changed. It can keep a product that is no longer for "
            "sale, as when it is saved"
        ),
    )


class SalesQuoteSave(_Request):
    """A draft as a whole: its lines replace the ones it had."""

    currency: CurrencyCode | None = Field(
        None, description="Must be turned on; defaults to the deal's"
    )
    valid_until: date | None = Field(
        None, description="Defaults to the organisation's usual quote validity"
    )
    lines: list[SalesQuoteLineInput] = Field(min_length=1, max_length=MAX_LINES)
    notes: str | None = Field(None, max_length=5000)
    update_deal_value: bool = Field(
        True,
        description=(
            "Make the deal's value the quote's annual total. Has no effect when "
            "the quote is in another currency, or has no annual cost"
        ),
    )


class SalesQuoteCreate(SalesQuoteSave):
    deal_id: UUID


class SalesQuoteLineResponse(BaseModel):
    product_id: UUID
    product_name: str
    kind: ProductKind
    billing: SalesQuoteBilling
    quantity: int
    discount_pct: Decimal
    list_price: Decimal = Field(description="Per user per month, or per unit")
    unit_price: Decimal = Field(description="List price after the discounts")
    list_total: Decimal
    line_total: Decimal = Field(description="For a year, or once for a service")

    model_config = {"from_attributes": True}


class SalesQuoteTotals(BaseModel):
    """What the quote adds up to, without tax."""

    currency: str
    annual_discount_pct: Decimal = Field(description="Taken off for annual billing")
    list_total: Decimal
    discount_total: Decimal = Field(description="List total less the total")
    annual_total: Decimal = Field(description="Seats for a year (ARR)")
    one_off_total: Decimal = Field(description="Services, charged once")
    total: Decimal = Field(description="First year: annual and one-off")


class SalesQuotePreview(SalesQuoteTotals):
    lines: list[SalesQuoteLineResponse]


class SalesQuoteDeal(BaseModel):
    id: UUID
    deal_number: str
    name: str


class SalesQuoteCompany(BaseModel):
    id: UUID
    name: str


class SyncedQuote(BaseModel):
    """The Business Central quote made from this one."""

    id: UUID
    quote_number: str
    quote_reference: str


class SalesQuoteSummary(SalesQuoteTotals):
    id: UUID
    quote_number: str
    deal: SalesQuoteDeal
    company: SalesQuoteCompany
    owner: PersonResponse = Field(description="The deal's sales rep")
    status: SalesQuoteDisplayStatus = Field(
        description="Expired: a draft or sent quote past its valid-until date"
    )
    email_status: EmailStatus | None = Field(
        description="How its last email did. Null when never emailed"
    )
    quote_date: date
    valid_until: date
    synced_quote: SyncedQuote | None
    created_at: datetime
    updated_at: datetime
    version: int


class SalesQuoteResponse(SalesQuoteSummary):
    lines: list[SalesQuoteLineResponse]
    notes: str | None
    sent_at: datetime | None
    answered_at: datetime | None = Field(description="When accepted or declined")
    synced_at: datetime | None
    can_edit: bool
    can_duplicate: bool = Field(description="Its deal is still open")


class SalesQuoteCounts(BaseModel):
    """Quotes by status, over the filters sent."""

    all: int
    draft: int
    sent: int
    expired: int
    accepted: int
    declined: int
    synced: int
