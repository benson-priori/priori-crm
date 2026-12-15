"""Schemas for the dashboard read model.

The dashboard takes the same period presets as the reports and compares with
the equal-length window just before (``ResolvedPeriod``).

Series semantics
----------------
The cashflow chart splits the closed reporting window into contiguous,
non-overlapping buckets. Bucket size is auto-selected from the window
length (day / week / month) unless the caller pins it explicitly, and
buckets are zero-filled server-side so charts always receive a complete,
stable series.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.common.currencies import CurrencyCode
from app.common.report_periods import Granularity
from app.modules.statements.schemas import OverviewMetric, ResolvedPeriod

#: Server-side caps for dashboard widget list sizes.
MAX_TOP_SALES_LIMIT = 20
MAX_TRANSACTIONS_LIMIT = 50

#: Auto-granularity thresholds (inclusive window length in days).
AUTO_DAY_MAX_DAYS = 31
AUTO_WEEK_MAX_DAYS = 182


def resolve_granularity(period: ResolvedPeriod) -> Granularity:
    """Pick the bucket size that keeps the chart series readable.

    Deterministic: <= 31 days -> day, <= 182 days -> week, else month.
    Combined with the statements module's ``MAX_CUSTOM_RANGE_DAYS`` cap
    this bounds the series to a small, UI-friendly number of buckets for
    any allowed window.
    """
    length_days = (period.date_to - period.date_from).days + 1
    if length_days <= AUTO_DAY_MAX_DAYS:
        return Granularity.DAY
    if length_days <= AUTO_WEEK_MAX_DAYS:
        return Granularity.WEEK
    return Granularity.MONTH


# Summary cards


class CountMetric(BaseModel):
    """A count metric with its previous-period baseline and delta."""

    count: int
    previous_count: int
    change_percent: float | None = Field(
        default=None,
        description=(
            "Percent change vs the previous period. Null when the previous "
            "period count is zero (a 0 -> x jump has no meaningful "
            "percentage)."
        ),
    )


class DashboardSummaryResponse(BaseModel):
    """Metric cards for the dashboard header row.

    ``income`` and ``expenses`` include VAT, by document date.
    """

    period: ResolvedPeriod
    currency: CurrencyCode
    balance: OverviewMetric = Field(
        description=(
            "Outstanding receivables: SUM(balance_due) over recognized "
            "invoices issued in the window."
        )
    )
    income: OverviewMetric = Field(
        description=("Tax-inclusive recognized revenue, amount + VAT (including VAT).")
    )
    expenses: OverviewMetric = Field(
        description=("Tax-inclusive recognized expenses, amount + VAT (including VAT).")
    )
    new_customers: CountMetric = Field(
        description=(
            "Customers created in the window (UTC), excluding soft-deleted "
            "customers. Currency-agnostic by design."
        )
    )


# Cashflow chart series


class CashflowBucket(BaseModel):
    """One zero-filled chart bucket (closed date sub-window)."""

    bucket_start: date
    bucket_end: date
    income: Decimal = Field(description="Tax-inclusive money in (>= 0)")
    expense: Decimal = Field(
        description="Tax-inclusive money out as a positive magnitude (>= 0)"
    )
    net: Decimal = Field(description="income - expense (signed)")


class CashflowSeriesResponse(BaseModel):
    """Complete, zero-filled bucket series for the cashflow chart.

    Measured at tax-inclusive ``total_due``, by document date.
    """

    period: ResolvedPeriod
    currency: CurrencyCode
    granularity: Granularity
    total_income: Decimal
    total_expense: Decimal
    net_total: Decimal
    buckets: list[CashflowBucket]


# Top sales


class TopSaleLine(BaseModel):
    """One top-selling item (invoice line items grouped by name)."""

    item_name: str
    units_sold: Decimal = Field(description="SUM(quantity) across recognized invoices")
    document_count: int = Field(
        description="Distinct recognized invoices containing the item"
    )
    amount: Decimal = Field(
        description=(
            "Pre-tax SUM(line_total) — the same measurement as the income "
            "statement's revenue lines."
        )
    )


class TopSalesResponse(BaseModel):
    period: ResolvedPeriod
    currency: CurrencyCode
    items: list[TopSaleLine]


# Recent transactions


class DashboardTransaction(BaseModel):
    """One recent recognized document in the signed ledger convention."""

    id: str = Field(description="Stable ledger key: '<source_type>:<source_id>'")
    source_id: UUID
    source_type: Literal["quote_invoice", "expense"]
    ref_no: str
    entity_name: str
    website: str | None = Field(
        default=None, description="Counterparty website, when on file"
    )
    item_name: str | None = Field(
        default=None,
        description="First line item of the source document (by line number)",
    )
    category: Literal["income", "expense"]
    date: date
    recorded_at: datetime = Field(description="When the document was recorded (UTC)")
    amount: Decimal = Field(
        description=("Signed, tax-inclusive total: income positive, expense negative")
    )


class DashboardTransactionsResponse(BaseModel):
    period: ResolvedPeriod
    currency: CurrencyCode
    items: list[DashboardTransaction]
