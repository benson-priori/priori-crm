"""Request and response bodies of Sales Desk onboardings.

Requests use camelCase names, responses snake_case. Counts, progress and status
are worked out on the server.
"""

from datetime import date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic.alias_generators import to_camel

from app.constants.enums import OnboardingStatus
from app.constants.settings_defaults import MAX_ONBOARDING_TASK_LABEL_LENGTH
from app.modules.members.schemas import PersonResponse

TaskLabel = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=MAX_ONBOARDING_TASK_LABEL_LENGTH,
    ),
]


class _Request(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel, populate_by_name=True, extra="forbid"
    )


class OnboardingStart(_Request):
    """Start one by hand. Winning a deal starts one by itself."""

    company_id: UUID
    owner_id: UUID = Field(description="Who delivers it")
    start_on: date | None = Field(None, description="Defaults to today")
    target_on: date | None = Field(
        None, description="Go-live date; defaults to 30 days after the start"
    )


class OnboardingUpdate(_Request):
    """Change the fields sent."""

    owner_id: UUID | None = None
    start_on: date | None = None
    target_on: date | None = None
    notes: str | None = Field(None, max_length=10_000)


class OnboardingTaskCreate(_Request):
    label: TaskLabel


class OnboardingTaskUpdate(_Request):
    """Change the fields sent. Ticking a task off ends its waiting."""

    label: TaskLabel | None = None
    done: bool | None = None
    waiting: bool | None = Field(None, description="Waiting on the customer")
    note: str | None = Field(None, max_length=2_000)


class OnboardingTaskResponse(BaseModel):
    id: UUID
    position: int
    label: str
    done: bool
    waiting: bool = Field(description="Waiting on the customer")
    note: str | None
    completed_at: datetime | None

    model_config = {"from_attributes": True}


class OnboardingCompany(BaseModel):
    id: UUID
    name: str
    contact: str | None


class OnboardingDeal(BaseModel):
    id: UUID
    deal_number: str
    name: str


class OnboardingResponse(BaseModel):
    id: UUID
    company: OnboardingCompany
    deal: OnboardingDeal | None = Field(
        description="The won deal it delivers; null when the company has none"
    )
    owner: PersonResponse
    status: OnboardingStatus
    start_on: date
    target_on: date | None = Field(
        description="Go-live date; null only on onboardings from before it was asked"
    )
    is_late: bool = Field(description="Not done, and past the go-live date")
    tasks: list[OnboardingTaskResponse]
    tasks_total: int
    tasks_done: int
    tasks_waiting: int = Field(description="Open tasks waiting on the customer")
    percent_done: int
    can_complete: bool = Field(description="Not done, and no task is open")
    notes: str | None
    template_version: int = Field(
        description="Version of the settings checklist its tasks were copied from"
    )
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    version: int


class OnboardingSummary(BaseModel):
    """Header figures and tab counts, for the same filters as the list."""

    active: int
    waiting: int = Field(description="Active ones with a task waiting on the customer")
    done: int
    all: int
    open_tasks: int = Field(description="Open tasks of the active ones")
    waiting_tasks: int
    late: int = Field(description="Active ones past their go-live date")
