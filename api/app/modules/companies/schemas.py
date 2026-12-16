"""Request and response models for Sales Desk companies."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
    model_validator,
)
from pydantic.alias_generators import to_camel

from app.common.currencies import CurrencyCode
from app.common.validators import empty_str_to_none, normalize_phone
from app.constants.enums import CompanyStatus
from app.modules.members.schemas import PersonResponse


class _Request(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class _CompanyFields(_Request):
    industry: str | None = Field(None, max_length=100)
    contact: str | None = Field(None, max_length=255, description="Main contact person")
    email: EmailStr | None = Field(None, max_length=255)
    phone: str | None = Field(None, max_length=30)
    city: str | None = Field(None, min_length=2, max_length=100)
    tenant_domain: str | None = Field(
        None, max_length=255, description="Microsoft 365 tenant domain"
    )
    owner_id: UUID | None = Field(
        None, description="Sales rep who looks after the company"
    )

    @field_validator(
        "industry",
        "contact",
        "email",
        "phone",
        "city",
        "tenant_domain",
        mode="before",
    )
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return empty_str_to_none(value)

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str | None) -> str | None:
        return None if value is None else normalize_phone(value)

    @field_validator("name", check_fields=False)
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.strip():
            raise ValueError("Enter the company name")
        return value.strip()


class CompanyCreate(_CompanyFields):
    """A new company, optionally one that is already a customer.

    With ``customerId`` whatever is left out is copied from the customer.
    """

    name: str | None = Field(None, max_length=255)
    currency: CurrencyCode | None = Field(
        None,
        description=(
            "Currency its deals start in; defaults to the customer's, else to "
            "the organisation's base currency"
        ),
    )
    customer_id: UUID | None = Field(
        None, description="The customer this company already is"
    )

    @model_validator(mode="after")
    def _needs_a_name(self) -> "CompanyCreate":
        if self.name is None and self.customer_id is None:
            raise ValueError("Enter the company name")
        return self


class CompanyUpdate(_CompanyFields):
    """Change a company. Only the fields sent are changed."""

    name: str | None = Field(None, max_length=255)
    currency: CurrencyCode | None = Field(
        None, description="Cannot change once the company has a deal"
    )


class CompanyCustomerLink(_Request):
    """Link a company to a customer, or remove the link with null."""

    customer_id: UUID | None


class CurrencyTotal(BaseModel):
    """Deals added up in one currency. Currencies are never mixed."""

    currency: str
    value: Decimal
    deal_count: int


class CompanyCustomer(BaseModel):
    """The customer a company is linked to."""

    id: UUID
    customer_code: str | None
    name: str
    status: str


class CompanyResponse(BaseModel):
    id: UUID
    name: str
    industry: str | None
    contact: str | None
    email: str | None
    phone: str | None
    city: str | None
    tenant_domain: str | None
    currency: str
    owner: PersonResponse | None
    customer: CompanyCustomer | None = Field(description="Null: not a customer yet")
    status: CompanyStatus = Field(
        description=(
            "onboarding while any onboarding is open, else customer when linked "
            "or with a won deal, else prospect"
        )
    )
    open_pipeline: list[CurrencyTotal] = Field(
        description="Value of its open deals, one entry per currency"
    )
    created_at: datetime
    updated_at: datetime
    version: int


class CompanyDetailResponse(CompanyResponse):
    won: list[CurrencyTotal] = Field(
        description="Value of its won deals, one entry per currency"
    )
    currency_locked: bool = Field(description="It has deals, so the currency is fixed")
    quote_count: int = Field(description="Sales Desk quotes on its deals")
    quotes_awaiting_reply: int = Field(description="Those sent and not answered yet")


class CompanyCounts(BaseModel):
    """Companies by status, over the search and owner filters."""

    all: int
    prospect: int
    onboarding: int
    customer: int
