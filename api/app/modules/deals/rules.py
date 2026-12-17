"""What a deal is worth, how likely it is and whether it needs attention.

Each rule is written once, as SQL the filters and totals run over. A deal's own
response reads the same values through :func:`figures`, so a list, its totals
and a deal's page cannot disagree.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import (
    ColumnElement,
    Numeric,
    and_,
    case,
    cast,
    false,
    func,
    literal,
    or_,
    select,
)
from sqlalchemy.orm import Session

from app.common.report_periods import add_months
from app.common.reporting_time import (
    fiscal_quarter_start,
    reporting_date,
    reporting_timezone,
)
from app.constants.enums import DealCloseWindow, DealFocus, DealStage, DealStatus
from app.modules.deals.models import Deal, DealActivity
from app.modules.settings import cache

#: An open deal nobody touched for more than this many days has stalled.
STALLED_AFTER_DAYS = 14

#: An open deal expected to close within this many days is closing soon.
CLOSING_SOON_DAYS = 14

IS_OPEN = Deal.status == DealStatus.OPEN.value
IS_WON = Deal.status == DealStatus.WON.value
IS_LOST = Deal.status == DealStatus.LOST.value
IS_CLOSED = or_(IS_WON, IS_LOST)


def last_activity_on() -> ColumnElement[date]:
    """The day the deal was last worked on."""
    return func.coalesce(
        select(func.max(DealActivity.activity_date))
        .where(DealActivity.deal_id == Deal.id)
        .correlate(Deal)
        .scalar_subquery(),
        func.date(func.timezone(str(reporting_timezone()), Deal.created_at)),
    )


def closed_on() -> ColumnElement[date]:
    """The day the deal was won or lost, in the organisation's time zone."""
    return func.date(func.timezone(str(reporting_timezone()), Deal.closed_at))


def probability(db: Session) -> ColumnElement[Decimal]:
    """Chance of winning in percent: what was set by hand, else the stage's."""
    settings = cache.load(db).sales_desk
    percent = case(
        (IS_WON, literal(Decimal(100))),
        (IS_LOST, literal(Decimal(0))),
        (Deal.probability.isnot(None), Deal.probability),
        *(
            (Deal.stage == stage.value, literal(settings.probability(stage) * 100))
            for stage in DealStage
        ),
        else_=literal(Decimal(0)),
    )
    return cast(percent, Numeric(5, 2))


def weighted_value(db: Session) -> ColumnElement[Decimal]:
    """Value times the chance of winning, rounded on each deal."""
    return func.round(Deal.value * probability(db) / 100, 2)


def is_high_value(db: Session) -> ColumnElement[bool]:
    """Open, and at or above the threshold set for its currency."""
    thresholds = cache.load(db).sales_desk.high_value
    return and_(
        IS_OPEN,
        or_(
            false(),
            *(
                and_(Deal.currency == currency, Deal.value >= threshold)
                for currency, threshold in thresholds.items()
            ),
        ),
    )


def is_stalled(today: date) -> ColumnElement[bool]:
    return and_(
        IS_OPEN, last_activity_on() < today - timedelta(days=STALLED_AFTER_DAYS)
    )


def follow_up_overdue(today: date) -> ColumnElement[bool]:
    return and_(IS_OPEN, Deal.follow_up_on.isnot(None), Deal.follow_up_on < today)


def close_overdue(today: date) -> ColumnElement[bool]:
    return and_(IS_OPEN, Deal.expected_close.isnot(None), Deal.expected_close < today)


def closing_soon(today: date) -> ColumnElement[bool]:
    return and_(
        IS_OPEN,
        Deal.expected_close >= today,
        Deal.expected_close <= today + timedelta(days=CLOSING_SOON_DAYS),
    )


def needs_attention(today: date) -> ColumnElement[bool]:
    return or_(follow_up_overdue(today), is_stalled(today), close_overdue(today))


def focus_filter(db: Session, focus: DealFocus, today: date) -> ColumnElement[bool]:
    return {
        DealFocus.ATTENTION: lambda: needs_attention(today),
        DealFocus.HIGH_VALUE: lambda: is_high_value(db),
        DealFocus.FOLLOW_UP_OVERDUE: lambda: follow_up_overdue(today),
        DealFocus.CLOSING_SOON: lambda: closing_soon(today),
        DealFocus.STALLED: lambda: is_stalled(today),
    }[focus]()


def close_window_filter(window: DealCloseWindow, today: date) -> ColumnElement[bool]:
    """Deals closing in the window: the day a closed one closed, else the
    expected day. Quarters follow the financial year."""
    if window == DealCloseWindow.OVERDUE:
        return close_overdue(today)
    month = today.replace(day=1)
    quarter = fiscal_quarter_start(today)
    start, end = {
        DealCloseWindow.NEXT_30_DAYS: (today, today + timedelta(days=31)),
        DealCloseWindow.THIS_MONTH: (month, add_months(month, 1)),
        DealCloseWindow.THIS_QUARTER: (quarter, add_months(quarter, 3)),
        DealCloseWindow.NEXT_QUARTER: (
            add_months(quarter, 3),
            add_months(quarter, 6),
        ),
    }[window]
    return or_(
        and_(IS_CLOSED, closed_between(start, end)),
        and_(
            ~IS_CLOSED,
            Deal.expected_close >= start,
            Deal.expected_close < end,
        ),
    )


def closed_between(start: date, end: date) -> ColumnElement[bool]:
    """Won or lost from ``start`` up to, not including, ``end``."""
    return and_(Deal.closed_at >= _midnight(start), Deal.closed_at < _midnight(end))


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=reporting_timezone())


@dataclass(frozen=True)
class DealFigures:
    """The derived values of one deal."""

    probability: Decimal
    weighted_value: Decimal
    last_activity_on: date
    closed_on: date | None
    is_high_value: bool
    is_stalled: bool
    follow_up_overdue: bool
    close_overdue: bool

    @property
    def needs_attention(self) -> bool:
        return self.follow_up_overdue or self.is_stalled or self.close_overdue


def figures(db: Session, deals: Iterable[Deal]) -> dict[uuid.UUID, DealFigures]:
    """The derived values of ``deals``, in one query."""
    ids = [deal.id for deal in deals]
    if not ids:
        return {}
    today = reporting_date()
    rows = db.query(
        Deal.id,
        probability(db),
        weighted_value(db),
        last_activity_on(),
        closed_on(),
        is_high_value(db),
        is_stalled(today),
        follow_up_overdue(today),
        close_overdue(today),
    ).filter(Deal.id.in_(ids))
    return {row[0]: DealFigures(*row[1:]) for row in rows}
