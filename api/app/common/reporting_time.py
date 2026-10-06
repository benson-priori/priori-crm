"""Organization-local accounting date helpers.

Accounting cutoffs must not depend on the API host, worker, or database session
timezone. Resolve the date once from the organisation's time zone (Settings >
Locale and formats; ``REPORTING_TIMEZONE`` until it is changed there) and pass
that concrete date through the complete reporting call chain.
"""

from datetime import UTC, date, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo


@lru_cache(maxsize=16)
def _zone(name: str) -> ZoneInfo:
    return ZoneInfo(name)


def reporting_timezone() -> ZoneInfo:
    """Return the organisation's reporting time zone."""
    from app.modules.settings import cache

    return _zone(cache.current().locale.time_zone)


def reporting_date(now: datetime | None = None) -> date:
    """Return the organization-local calendar date for ``now``.

    Naive injected datetimes are interpreted as UTC so tests and callers never
    accidentally inherit the process-local timezone.
    """
    instant = now or datetime.now(UTC)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=UTC)
    return instant.astimezone(reporting_timezone()).date()


def fiscal_year_start_month() -> int:
    """First month of the organisation's financial year (1 = January)."""
    from app.modules.settings import cache

    return cache.current().locale.fiscal_year_start_month


def fiscal_year_start(day: date, first_month: int | None = None) -> date:
    """First day of the financial year that contains ``day``."""
    first_month = first_month or fiscal_year_start_month()
    year = day.year if day.month >= first_month else day.year - 1
    return date(year, first_month, 1)


def fiscal_quarter_start(day: date, first_month: int | None = None) -> date:
    """First day of the financial quarter that contains ``day``.

    Quarters are counted from the financial year's first month, so with a
    July year the quarters start in July, October, January and April.
    """
    first_month = first_month or fiscal_year_start_month()
    into_year = (day.month - first_month) % 12
    month = (first_month - 1 + into_year - into_year % 3) % 12 + 1
    year = day.year if month <= day.month else day.year - 1
    return date(year, month, 1)


# Overdue Status Calculation


# Single source of truth for which statuses can never be overdue/expired.
DEFAULT_TERMINAL_STATUSES: frozenset[str] = frozenset({"paid", "canceled"})


def check_is_overdue(
    status: str,
    due_date: date,
    terminal_statuses: frozenset[str] | set[str] = DEFAULT_TERMINAL_STATUSES,
    *,
    as_of_date: date | None = None,
) -> bool:
    """
    Check if a record is overdue/expired based on status and due date.

    The single definition of "past due": the status is not terminal and the
    due date is in the past. ``terminal_statuses`` lets each document type
    supply the statuses that can't be overdue/expired (e.g. invoices use
    paid/canceled; quotes use approved/invoiced).
    """

    cutoff = as_of_date or reporting_date()
    normalized_terminal = {item.lower() for item in terminal_statuses}

    return status.lower() not in normalized_terminal and due_date < cutoff


def calculate_days_overdue(
    status: str,
    due_date: date,
    terminal_statuses: frozenset[str] | set[str] = DEFAULT_TERMINAL_STATUSES,
    *,
    as_of_date: date | None = None,
) -> int:
    """
    Calculate the number of days a record is overdue/expired.
    Returns 0 if not overdue.
    """

    cutoff = as_of_date or reporting_date()
    if not check_is_overdue(status, due_date, terminal_statuses, as_of_date=cutoff):
        return 0

    return (cutoff - due_date).days


def clear_reporting_timezone_cache() -> None:
    """Forget the cached organisation settings after tests override settings."""
    from app.modules.settings import cache

    cache.invalidate()
