"""Pydantic schemas for the Sales Desk analytics module (issue #45).

The dashboard payload maps 1:1 to the panels of the FINAL design
(``docs/sales-desk-designs/Dashboard.svg``, branch ``sales-desk-designs``):
KPI row, Bookings — 12 months, Active pipeline by stage, Rep pipeline vs.
quota, Recently added companies — plus the close-reason bars (issue #57,
QA finding 05: designed, previously never built). The remaining prototype
panels (funnel conversions, currency exposure, hygiene panel,
largest-open/needs-attention tables) are deliberately NOT modelled here.

Conventions (matching the consuming screens):
- flat snake_case objects;
- every monetary value is server-converted into the requested reporting
  currency (``app.common.fx`` conventions; USD unless the caller asks
  otherwise), 2 dp;
- ratio fields (``share``, ``percent``, ``win_rate``) are 0..1 fractions
  driving bar widths; ``percent`` may exceed 1 when a rep beats quota.
"""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field

from app.constants.enums import DealLostReason, DealStage
from app.modules.members.schemas import PersonResponse

# Dashboard (Dashboard.svg)


class PipelineWeightedKpi(BaseModel):
    """PIPELINE (WEIGHTED): sum of open value x stage probability + open count."""

    value: Decimal = Field(
        description="Weighted open pipeline, reporting-currency equivalent"
    )
    open_deal_count: int = Field(description="Open deals (parked excluded)")


class TotalArrPipelineKpi(BaseModel):
    """TOTAL ARR PIPELINE: unweighted sum of open deal values."""

    value: Decimal = Field(
        description="Unweighted open pipeline, reporting-currency equivalent"
    )


class ClosedPeriodKpi(BaseModel):
    """WON/LOST THIS PERIOD: closed value + count for the current quarter."""

    value: Decimal = Field(
        description="Closed value this period, reporting-currency equivalent"
    )
    deal_count: int = Field(description="Deals closed this period")


class DashboardKpis(BaseModel):
    """The four KPI cards across the top of the dashboard."""

    pipeline_weighted: PipelineWeightedKpi
    total_arr_pipeline: TotalArrPipelineKpi
    won_this_period: ClosedPeriodKpi
    lost_this_period: ClosedPeriodKpi


class BookingsMonth(BaseModel):
    """One month of the Bookings — 12 months chart (rolling window)."""

    label: str = Field(description="Month label as rendered (e.g. 'Sep')")
    won_value: Decimal = Field(
        description="Won value closed this month, reporting currency"
    )
    lost_value: Decimal = Field(
        description="Lost value closed this month, reporting currency"
    )


class StagePipelineLine(BaseModel):
    """One row of Active pipeline by stage (open stages only)."""

    stage: DealStage
    stage_label: str = Field(description="Display label (design vocabulary)")
    value: Decimal = Field(
        description="Open value at this stage, reporting-currency equivalent"
    )
    deal_count: int
    share: float = Field(
        description="Share of the total open pipeline, 0..1 (drives bar width)"
    )


class RepQuotaLine(BaseModel):
    """One row of Rep pipeline vs. quota: won value against quarterly target."""

    user: PersonResponse
    won_value: Decimal = Field(
        description="Value won by this rep in the current quarter, reporting-currency equivalent"
    )
    quota: Decimal = Field(
        description="Quarterly won-value target (owner setting), reporting currency"
    )
    percent: float = Field(
        description=(
            "won_value as a share of quota, 0..1 (drives bar width; may "
            "exceed 1). 0 when the quota is 0."
        )
    )


class CloseReasonLine(BaseModel):
    """One bar of the close-reason breakdown over LOST deals (#57).

    Every ``DealLostReason`` member is always present (zero-count bars
    included), in enum order, so the bars keep a stable layout.
    """

    reason: DealLostReason
    count: int = Field(description="Lost deals closed with this reason")
    share: float = Field(
        description="Share of all lost deals in scope, 0..1 (drives bar width)"
    )


class RecentCompany(BaseModel):
    """One row of Recently added companies (newest first)."""

    id: str = Field(description="Company id")
    name: str
    industry: str | None
    contact: str = Field(description="Contact person full name")
    currency: str = Field(description="The company's primary billing currency")
    created_date: date = Field(description="Org-local date the company was added")


class SalesDeskDashboardResponse(BaseModel):
    """Everything Dashboard.svg renders, computed under ONE read snapshot."""

    currency: str = Field(
        description="Reporting currency every monetary value is converted into"
    )
    kpis: DashboardKpis
    bookings_12_months: list[BookingsMonth] = Field(
        description="Rolling 12 org-local months ending with the current month"
    )
    pipeline_by_stage: list[StagePipelineLine]
    close_reasons: list[CloseReasonLine] = Field(
        description=(
            "All-time lost-deal counts per close reason (owner-scoped), one "
            "line per DealLostReason member in enum order"
        )
    )
    rep_quota: list[RepQuotaLine]
    recent_companies: list[RecentCompany]


# Notifications (bell + sidebar badges, #52)


class SalesDeskNotificationsResponse(BaseModel):
    """Bell badge total + the grouped counts feeding the sidebar badges.

    ``total`` is ALWAYS the sum of the four groups — the single source of
    truth for the shared-chrome badges.
    """

    total: int = Field(description="Bell badge: sum of the four groups below")
    companies_unsynced: int = Field(
        description="Companies with at least one unsynced billing profile (#43)"
    )
    future_pipeline_due: int = Field(
        description="Due nurture prospects + due parked deals (#40)"
    )
    upcoming: int = Field(
        description=(
            "Nurture prospects and parked deals due within the next 14 days "
            "(exclusive of today — those are already due)"
        )
    )
    stale_deals: int = Field(
        description="Open deals with no activity for more than 14 days"
    )
