"""Schemas for the income statement and the cashflow, and the report period.

Period semantics
----------------
All period presets resolve against the configured organization-local date to a
closed ``[date_from, date_to]`` window (:class:`ResolvedPeriod`).
:class:`ReportPeriod` adds what the window is compared with; all five reports
take it. The dashboard still compares with the equal-length window just
before, which :class:`ResolvedPeriod` carries.
"""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field

from app.common.currencies import CurrencyCode
from app.common.exceptions import BadRequestException
from app.common.report_periods import (
    Comparison,
    Granularity,
    add_months,
    comparison_window,
    period_label,
)
from app.common.reporting_time import (
    fiscal_quarter_start,
    fiscal_year_start,
    reporting_date,
)

#: Upper bound for a custom reporting window. Bounds the cost of the
#: aggregate queries and rejects obviously absurd inputs (e.g. year 0001).
MAX_CUSTOM_RANGE_DAYS = 1830  # ~5 years


class RangePreset(StrEnum):
    """Reporting period presets of the reports and the dashboard."""

    LAST_7_DAYS = "last_7_days"
    THIS_MONTH = "this_month"
    LAST_MONTH = "last_month"
    THIS_QUARTER = "this_quarter"
    LAST_QUARTER = "last_quarter"
    THIS_YEAR = "this_year"
    LAST_YEAR = "last_year"
    LAST_12_MONTHS = "last_12_months"
    CUSTOM = "custom"


class ResolvedPeriod(BaseModel):
    """A closed reporting window plus its equal-length predecessor.

    ``previous_*`` is the window of identical length ending the day
    before ``date_from`` — the baseline for all change percentages.
    """

    range: RangePreset
    date_from: date
    date_to: date
    previous_date_from: date
    previous_date_to: date

    @classmethod
    def resolve(
        cls,
        preset: RangePreset,
        date_from: date | None = None,
        date_to: date | None = None,
        today: date | None = None,
        fiscal_year_start_month: int | None = None,
    ) -> "ResolvedPeriod":
        """Resolve a preset (or custom dates) into concrete accounting windows.

        Quarters and years follow the organisation's financial year (Settings
        > Locale and formats), January unless it says otherwise.

        Raises BadRequestException (400) for invalid custom ranges or for
        dates supplied alongside a non-custom preset, so behaviour is
        explicit rather than silently ignoring input.
        """
        today = today or reporting_date()

        if preset is RangePreset.CUSTOM:
            if date_from is None or date_to is None:
                raise BadRequestException(
                    "range=custom requires both dateFrom and dateTo",
                    field="dateFrom",
                )
            if date_from > date_to:
                raise BadRequestException(
                    "dateFrom must be on or before dateTo", field="dateFrom"
                )
            length_days = (date_to - date_from).days + 1
            if length_days > MAX_CUSTOM_RANGE_DAYS:
                raise BadRequestException(
                    f"Custom range may not exceed {MAX_CUSTOM_RANGE_DAYS} days",
                    field="dateTo",
                )
            start, end = date_from, date_to
        else:
            if date_from is not None or date_to is not None:
                raise BadRequestException(
                    "dateFrom/dateTo are only supported with range=custom",
                    field="range",
                )
            if preset is RangePreset.LAST_7_DAYS:
                start, end = today - timedelta(days=6), today
            elif preset is RangePreset.THIS_MONTH:
                start, end = today.replace(day=1), today
            elif preset is RangePreset.LAST_MONTH:
                end = today.replace(day=1) - timedelta(days=1)
                start = end.replace(day=1)
            elif preset is RangePreset.THIS_QUARTER:
                start = fiscal_quarter_start(today, fiscal_year_start_month)
                end = today
            elif preset is RangePreset.LAST_QUARTER:
                end = fiscal_quarter_start(today, fiscal_year_start_month) - timedelta(
                    days=1
                )
                start = fiscal_quarter_start(end, fiscal_year_start_month)
            elif preset is RangePreset.LAST_YEAR:
                end = fiscal_year_start(today, fiscal_year_start_month) - timedelta(
                    days=1
                )
                start = fiscal_year_start(end, fiscal_year_start_month)
            elif preset is RangePreset.LAST_12_MONTHS:
                start, end = add_months(today, -12) + timedelta(days=1), today
            else:  # RangePreset.THIS_YEAR
                start = fiscal_year_start(today, fiscal_year_start_month)
                end = today

        length = (end - start).days + 1
        prev_to = start - timedelta(days=1)
        prev_from = prev_to - timedelta(days=length - 1)

        return cls(
            range=preset,
            date_from=start,
            date_to=end,
            previous_date_from=prev_from,
            previous_date_to=prev_to,
        )


class ReportPeriod(BaseModel):
    """The days a report covers, and the days it is compared with."""

    range: RangePreset
    date_from: date
    date_to: date
    label: str = Field(description="The period in words, such as Nov 2026")
    comparison: Comparison
    compare_from: date | None = None
    compare_to: date | None = None
    compare_label: str | None = None

    @classmethod
    def resolve(
        cls,
        preset: RangePreset,
        date_from: date | None = None,
        date_to: date | None = None,
        comparison: Comparison = Comparison.PREVIOUS,
        *,
        today: date | None = None,
    ) -> Self:
        """Dates for a preset (or custom dates) and its comparison.

        Raises BadRequestException as :meth:`ResolvedPeriod.resolve` does.
        """
        window = ResolvedPeriod.resolve(preset, date_from, date_to, today=today)
        start, end = window.date_from, window.date_to
        compared = comparison_window(start, end, comparison)
        return cls(
            range=preset,
            date_from=start,
            date_to=end,
            label=period_label(start, end),
            comparison=comparison,
            compare_from=compared[0] if compared else None,
            compare_to=compared[1] if compared else None,
            compare_label=period_label(*compared) if compared else None,
        )

    @property
    def window(self) -> tuple[date, date]:
        return self.date_from, self.date_to

    @property
    def compare_window(self) -> tuple[date, date] | None:
        if self.compare_from is None or self.compare_to is None:
            return None
        return self.compare_from, self.compare_to


# Dashboard figures


class OverviewMetric(BaseModel):
    """A money metric with its previous-period baseline and delta."""

    amount: Decimal
    previous_amount: Decimal
    change_percent: float | None = Field(
        default=None,
        description=(
            "Percent change vs the previous period. Null when the previous "
            "period is zero (a 0 -> x jump has no meaningful percentage)."
        ),
    )


# Report figures


def _percent(part: Decimal, whole: Decimal) -> float | None:
    """``part`` as a percentage of ``whole``; None when ``whole`` is zero."""
    if whole == 0:
        return None
    share = part / abs(whole) * Decimal(100)
    return float(share.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def change_percent(current: Decimal, previous: Decimal | None) -> float | None:
    """Change against ``previous``, in percent.

    None when there is nothing to compare with, or the baseline is zero (a
    0 -> x jump has no meaningful percentage).
    """
    return None if previous is None else _percent(current - previous, previous)


class Figure(BaseModel):
    """An amount, beside the same amount in the comparison period."""

    amount: Decimal
    previous_amount: Decimal | None = Field(
        None, description="Null without a comparison period"
    )
    change_percent: float | None = Field(
        None,
        description=(
            "Percent change against the comparison period; null without one, or "
            "when its amount is zero"
        ),
    )

    @classmethod
    def of(cls, amount: Decimal, previous: Decimal | None = None, **extra) -> Self:
        return cls(
            amount=amount,
            previous_amount=previous,
            change_percent=change_percent(amount, previous),
            **extra,
        )


class Margin(BaseModel):
    """A profit as a percentage of revenue."""

    percent: float | None = Field(None, description="Null when revenue is zero")
    previous_percent: float | None = None
    change_points: float | None = Field(
        None, description="Percentage points gained; null when either is undefined"
    )

    @classmethod
    def of(cls, profit: Figure, revenue: Figure) -> Self:
        now = _percent(profit.amount, revenue.amount)
        before = (
            None
            if profit.previous_amount is None or revenue.previous_amount is None
            else _percent(profit.previous_amount, revenue.previous_amount)
        )
        return cls(
            percent=now,
            previous_percent=before,
            change_points=(
                None if now is None or before is None else round(now - before, 1)
            ),
        )


class StatementOverviewResponse(BaseModel):
    """The four figures above the income statement and the cashflow.

    Accrual and excluding VAT: the same amounts as the income statement.
    """

    period: ReportPeriod
    currency: CurrencyCode
    total_revenue: Figure
    total_expenses: Figure = Field(description="Cost of sales plus operating expenses")
    net_profit: Figure
    profit_margin: Margin


class StatementLine(Figure):
    """One group of a statement: an item, a category or a customer."""

    key: str = Field(
        description="Identifies the group; pass it to the transactions endpoint"
    )
    label: str
    transaction_count: int = Field(description="Transactions in the period")


class StatementSection(BaseModel):
    """Some lines and their total; the total always equals their sum."""

    lines: list[StatementLine]
    total: Figure


# Income statement


class IncomeSection(StrEnum):
    """The parts of an income statement."""

    REVENUE = "revenue"
    COST_OF_SALES = "cost_of_sales"
    OPERATING_EXPENSES = "operating_expenses"

    @property
    def label(self) -> str:
        return self.value.replace("_", " ").capitalize()


class IncomeStatementResponse(BaseModel):
    """Accrual, excluding VAT, after document discounts."""

    period: ReportPeriod
    currency: CurrencyCode
    revenue: StatementSection = Field(description="By item")
    cost_of_sales: StatementSection = Field(description="By expense category")
    gross_profit: Figure
    gross_margin: Margin
    operating_expenses: StatementSection = Field(description="By expense category")
    net_profit: Figure
    net_margin: Margin
    cost_of_sales_categories: list[str] = Field(
        description="Expense categories that count as cost of sales (Settings > Reports)"
    )


class IncomeStatementTransaction(BaseModel):
    """What one document adds to one line of the statement."""

    section: IncomeSection
    line: str
    date: date
    reference: str
    party_name: str
    amount: Decimal = Field(description="Excluding VAT, after the discount")
    source_type: Literal["invoice", "expense"]
    source_id: UUID


# Cashflow


class CashBucket(BaseModel):
    """Cash received and paid in one week or month of the chart."""

    bucket_start: date
    bucket_end: date
    cash_in: Decimal
    cash_out: Decimal


class CashflowResponse(BaseModel):
    """Cash basis: payments received and paid, whatever document they settle."""

    period: ReportPeriod
    currency: CurrencyCode
    starting_cash: Decimal = Field(
        description="Cash held before the first recorded payment (Settings > Reports)"
    )
    opening_cash: Figure
    cash_in: StatementSection = Field(description="By customer")
    cash_out: StatementSection = Field(description="By expense category")
    net_cashflow: Figure
    closing_cash: Figure
    granularity: Granularity
    buckets: list[CashBucket]


class CashflowEntry(BaseModel):
    """One payment received or paid."""

    id: str = Field(description="Stable key: '<source_type>:<payment id>'")
    source_id: UUID = Field(description="The invoice or expense it settles")
    source_type: Literal["invoice", "expense"]
    direction: Literal["in", "out"]
    date: date
    reference: str = Field(description="Payment number")
    group: str = Field(description="The customer, or the expense category")
    party_name: str
    document_reference: str
    payment_method: str
    amount: Decimal = Field(description="Signed: received positive, paid negative")


class CashflowCounts(BaseModel):
    """Payment counts for the filter tabs."""

    all: int
    cash_in: int
    cash_out: int
