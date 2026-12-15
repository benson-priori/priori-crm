"""How an issued bill or invoice shows, given what has been paid on it.

First rule that matches (handoff §4): nothing left to pay is paid, past the
due date is overdue, something paid is partial, anything else keeps its open
status. Invoices and expenses share it, once in Python and once in SQL.
"""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import case, literal
from sqlalchemy.sql.elements import ColumnElement


def payment_status[Status: StrEnum](
    open_status: Status,
    *,
    paid: Decimal,
    balance: Decimal | None,
    due_date: date,
    as_of: date,
) -> Status:
    """The status of an open document on ``as_of``."""
    statuses = type(open_status)
    if (balance or Decimal("0")) <= 0:
        return statuses("paid")
    if due_date < as_of:
        return statuses("overdue")
    return statuses("partial") if paid > 0 else open_status


def payment_status_case(
    stored: Any,
    open_status: StrEnum,
    *,
    paid: Any,
    balance: Any,
    due_date: Any,
    as_of: date,
) -> ColumnElement[str]:
    """SQL twin of :func:`payment_status`; other stored statuses pass through."""
    return case(
        (stored != open_status.value, stored),
        (balance <= 0, literal("paid")),
        (due_date < as_of, literal("overdue")),
        (paid > 0, literal("partial")),
        else_=literal(open_status.value),
    )
