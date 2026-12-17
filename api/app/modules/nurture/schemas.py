"""Request and response bodies of the future pipeline.

Requests use camelCase names, responses snake_case.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic.alias_generators import to_camel

from app.constants.enums import DealStatus, PlannedDealType
from app.modules.members.schemas import PersonResponse


class PlannedDealInput(BaseModel):
    """A planned deal, whole: saving replaces every field.

    It is in its company's currency. One that holds a parked deal shares the
    title, owner and value with that deal.
    """

    company_id: UUID
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
    ] = Field(description="What we would sell them")
    type: PlannedDealType = PlannedDealType.NURTURE
    owner_id: UUID
    engage_on: date = Field(description="When to pick it up")
    est_value: Decimal | None = Field(
        None,
        ge=0,
        max_digits=15,
        decimal_places=2,
        description="Estimated annual value",
    )
    why: str | None = Field(None, max_length=5_000, description="Why we are waiting")
    next_step: str | None = Field(None, max_length=500)

    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="forbid"
    )


class DueState(BaseModel):
    """How far off the engage date is, in the organisation's time zone."""

    state: Literal["overdue", "today", "in_days"]
    days: int = Field(description="Days until the date; negative once it has passed")
    label: str = Field(description="'Overdue', 'Today' or '45d'")


class PlannedDealCompany(BaseModel):
    id: UUID
    name: str
    contact: str | None


class LinkedDeal(BaseModel):
    id: UUID
    deal_number: str
    name: str
    status: DealStatus


class PlannedDealResponse(BaseModel):
    id: UUID
    company: PlannedDealCompany
    title: str
    type: PlannedDealType
    owner: PersonResponse | None = Field(
        description="Null only on ones added before an owner was asked"
    )
    engage_on: date
    due: DueState
    est_value: Decimal | None
    currency: str
    why: str | None
    next_step: str | None
    is_moved: bool = Field(description="Moved to the pipeline")
    moved_at: datetime | None
    deal: LinkedDeal | None = Field(
        description=(
            "Once moved, the deal it became. Before that, the parked deal it holds."
        )
    )
    created_at: datetime
    updated_at: datetime
    version: int


class PlannedValue(BaseModel):
    currency: str
    count: int
    est_value: Decimal


class PlannedDealSummary(BaseModel):
    """Tab counts and header figures, for the same filters as the list."""

    all: int = Field(description="Not moved yet")
    parked: int
    nurture: int
    moved: int
    due: int = Field(description="Engage date is today or has passed")
    due_soon: int = Field(description="Engage date is within 14 days, or has passed")
    values: list[PlannedValue] = Field(
        description="Estimates of the ones not moved yet, per currency; never added up"
    )
