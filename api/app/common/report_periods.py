"""Calendar rules every report shares: comparisons, labels and chart buckets.

Pure date arithmetic. Which days a preset covers is decided by
``app.modules.statements.schemas.ResolvedPeriod``.
"""

from calendar import monthrange
from datetime import date, timedelta
from enum import StrEnum

_MONTHS = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]

#: A chart shows weeks up to this many days, and months beyond.
WEEKLY_BUCKET_MAX_DAYS = 62


class Comparison(StrEnum):
    """What a report is compared with."""

    NONE = "none"
    PREVIOUS = "previous"
    LAST_YEAR = "last_year"


class Granularity(StrEnum):
    """Bucket size of a chart."""

    DAY = "day"
    WEEK = "week"
    MONTH = "month"


def is_month_end(day: date) -> bool:
    return day.day == monthrange(day.year, day.month)[1]


def add_months(day: date, months: int) -> date:
    """``day`` moved by whole months, cut to the last day of a shorter one."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def _end_of_month(day: date) -> date:
    return day.replace(day=monthrange(day.year, day.month)[1])


def comparison_window(
    start: date, end: date, comparison: Comparison
) -> tuple[date, date] | None:
    """The days ``start`` to ``end`` is compared with (handoff §5.5).

    A period that starts on the 1st is compared by calendar months, so
    1 Jan - 15 Dec goes with 1 Jan - 15 Dec of the year before and November
    with October. Any other period goes with as many days just before it.
    """
    if comparison is Comparison.NONE:
        return None
    if comparison is Comparison.LAST_YEAR:
        last = add_months(end, -12)
        return add_months(start, -12), (
            _end_of_month(last) if is_month_end(end) else last
        )
    day_before = start - timedelta(days=1)
    if start.day == 1:
        months = (end.year - start.year) * 12 + end.month - start.month + 1
        return add_months(start, -months), (
            day_before if is_month_end(end) else add_months(end, -months)
        )
    return day_before - (end - start), day_before


def period_label(start: date, end: date) -> str:
    """``Nov 2026``, ``2026``, or ``1 Jan - 15 Dec 2026``."""
    whole_months = start.day == 1 and is_month_end(end)
    if whole_months and (start.year, start.month) == (end.year, end.month):
        return f"{_MONTHS[start.month - 1]} {start.year}"
    if whole_months and (start.month, end.month) == (1, 12) and start.year == end.year:
        return str(start.year)
    last = f"{end.day} {_MONTHS[end.month - 1]} {end.year}"
    if start == end:
        return last
    first = f"{start.day} {_MONTHS[start.month - 1]}"
    if start.year != end.year:
        first = f"{first} {start.year}"
    return f"{first} - {last}"


def build_buckets(
    date_from: date, date_to: date, granularity: Granularity
) -> list[tuple[date, date]]:
    """Split a closed window into contiguous closed bucket windows.

    Buckets are non-overlapping, cover the window exactly, and are
    deterministic: week buckets are 7-day chunks anchored on
    ``date_from``; month buckets follow calendar months, with the first
    and last bucket clipped to the window.
    """
    buckets: list[tuple[date, date]] = []
    start = date_from
    while start <= date_to:
        if granularity is Granularity.DAY:
            end = start
        elif granularity is Granularity.WEEK:
            end = min(start + timedelta(days=6), date_to)
        else:
            end = min(_end_of_month(start), date_to)
        buckets.append((start, end))
        start = end + timedelta(days=1)
    return buckets


def report_granularity(start: date, end: date) -> Granularity:
    """Weeks for a short period, months for a long one (handoff §5.5)."""
    short = (end - start).days <= WEEKLY_BUCKET_MAX_DAYS
    return Granularity.WEEK if short else Granularity.MONTH
