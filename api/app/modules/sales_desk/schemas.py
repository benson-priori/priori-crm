"""Responses of the Sales Desk dashboard and its notification counts.

Every amount on a dashboard is in its one currency. Deals in another are left
out, never converted, and counted in ``other_currencies``.
"""

from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from app.constants.enums import DashboardPeriod, DealActivityType, DealLostReason
from app.modules.deals.schemas import DealStageTotal, DealSummaryRow
from app.modules.members.schemas import PersonResponse


class DealFigure(BaseModel):
    """A number of deals and what they are worth together."""

    deal_count: int
    value: Decimal


class OpenPipeline(DealFigure):
    weighted_value: Decimal = Field(
        description="Each value times its chance of winning"
    )


class BookingsMonth(BaseModel):
    month: date = Field(description="First day of the month")
    won: Decimal
    lost: Decimal


class RecentUpdate(BaseModel):
    """A line of a deal's history."""

    deal_id: UUID
    deal_number: str
    deal_name: str
    company_name: str
    type: DealActivityType
    note: str
    activity_date: date
    author: PersonResponse | None


class RepLine(BaseModel):
    rep: PersonResponse
    open: OpenPipeline
    won: DealFigure = Field(description="Won in the period")
    lost_count: int = Field(description="Lost in the period")
    quota: Decimal | None = Field(
        description="Share of the yearly quota for the period; null without one"
    )
    attainment: int | None = Field(
        description="Won value in percent of the quota; null without a quota"
    )


class ActivityCounts(BaseModel):
    """What people logged in the last 30 days."""

    call: int = 0
    email: int = 0
    meeting: int = 0
    note: int = 0


class LostReasonLine(DealFigure):
    reason: DealLostReason


class SalesDeskDashboardResponse(BaseModel):
    currency: str
    period: DashboardPeriod
    period_start: date
    period_end: date
    pipeline: OpenPipeline
    won: DealFigure = Field(description="Won in the period")
    lost: DealFigure = Field(description="Lost in the period")
    win_rate: int | None = Field(
        description="Won deals in percent of those closed; null when none closed"
    )
    stages: list[DealStageTotal]
    bookings: list[BookingsMonth] = Field(
        description="By close date, the last 12 months, whatever the period"
    )
    follow_ups: list[DealSummaryRow] = Field(
        description="Planned for the next 14 days or overdue, soonest first; at most 6"
    )
    recent_updates: list[RecentUpdate] = Field(description="The latest 6")
    reps: list[RepLine]
    activity: ActivityCounts
    lost_by_reason: list[LostReasonLine] = Field(
        description="Lost in the period; reasons nobody gave are left out"
    )
    other_currencies: dict[str, int] = Field(
        description="Open deals left out because they are in another currency"
    )


class SalesDeskNotificationsResponse(BaseModel):
    """Bell badge total and the groups behind the sidebar badges."""

    total: int = Field(description="Sum of the four groups below")
    companies_unsynced: int = Field(
        description="Companies whose customer has an unsynced billing profile"
    )
    future_pipeline_due: int = Field(
        description="Planned deals whose engage date is today or has passed"
    )
    upcoming: int = Field(
        description="Planned deals to engage in the next 14 days, from tomorrow"
    )
    stale_deals: int = Field(
        description="Open deals with no activity for more than 14 days"
    )
