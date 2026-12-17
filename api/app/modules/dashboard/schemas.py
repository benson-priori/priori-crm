"""Schemas for the dashboard (handoff §5.6).

Every figure is for one period and one currency, and comes from the same
calculation as the report it opens.
"""

from datetime import date
from decimal import Decimal
from typing import Any, Self

from pydantic import BaseModel, Field

from app.common.currencies import CurrencyCode
from app.modules.statements.schemas import Margin, ReportPeriod, percent_of


def _whole_percent(part: Decimal, whole: Decimal | None) -> int | None:
    share = None if whole is None else percent_of(part, whole)
    return None if share is None else int(share)


class KeyFigure(BaseModel):
    """An amount and how it changed."""

    amount: Decimal
    previous_amount: Decimal | None = Field(
        None, description="Null without a comparison period"
    )
    change_percent: int | None = Field(
        None, description="In whole percent; null when there is no percentage"
    )
    is_new: bool = Field(
        False,
        description=(
            "There was nothing in the comparison period and there is now: show "
            '"New" in place of a percentage'
        ),
    )

    @classmethod
    def of(cls, amount: Decimal, previous: Decimal | None, **extra: Any) -> Self:
        return cls(
            amount=amount,
            previous_amount=previous,
            change_percent=(
                None
                if previous is None
                else _whole_percent(amount - previous, previous)
            ),
            is_new=previous == 0 and amount != 0,
            **extra,
        )


class OpenBalance(KeyFigure):
    """What is owed as of today, whatever period is shown.

    The previous amount is what was owed at the end of the comparison period.
    """

    overdue: Decimal
    open_count: int = Field(description="Documents with something left to pay")


class Performance(BaseModel):
    """One amount as a share of another; the bar of a dashboard section."""

    percent: int | None = Field(
        None, description="Null when there is nothing to measure against"
    )
    amount: Decimal
    target: Decimal | None = Field(description="What ``amount`` is measured against")

    @classmethod
    def of(cls, amount: Decimal, target: Decimal | None) -> Self:
        return cls(percent=_whole_percent(amount, target), amount=amount, target=target)


class AttentionItem(BaseModel):
    """Some documents to look at.

    Their list shows the same ones, given ``statuses``, ``dueDateTo`` and the
    dashboard's ``currency``.
    """

    count: int
    amount: Decimal = Field(
        description="What is left to pay on them; for orders, their total"
    )
    statuses: list[str]
    due_date_to: date | None = None


class NeedsAttention(BaseModel):
    """As of today, whatever period is shown. All zero means all clear."""

    overdue_invoices: AttentionItem
    overdue_bills: AttentionItem
    orders_awaiting_action: AttentionItem
    invoices_due_soon: AttentionItem
    bills_due_soon: AttentionItem


class DashboardFinancials(BaseModel):
    """What comes from the income statement and the cashflow."""

    revenue: KeyFigure = Field(description="Excluding VAT, after discounts")
    expenses: KeyFigure = Field(description="Cost of sales plus operating expenses")
    net_profit: KeyFigure
    net_margin: Margin
    cash_balance: KeyFigure = Field(description="Closing cash of the cashflow")
    revenue_achieved: Performance = Field(
        description="Revenue against the comparison period's"
    )
    expense_utilisation: Performance = Field(description="Expenses against revenue")


class DashboardResponse(BaseModel):
    period: ReportPeriod
    currency: CurrencyCode
    as_of: date = Field(description="Today, which balances and counts are as of")
    financials: DashboardFinancials | None = Field(
        description="Null for those who may not view the financial reports"
    )
    receivables: OpenBalance
    payables: OpenBalance
    collection_performance: Performance = Field(
        description=(
            "Paid to date on the period's invoices, against their total including VAT"
        )
    )
    bills_paid: Performance = Field(
        description=(
            "Paid to date on the period's expenses, against their total including VAT"
        )
    )
    attention: NeedsAttention
