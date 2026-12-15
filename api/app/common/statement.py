"""
Deep module for generating statements of account (customer/vendor).

Consolidates the chronological merging of invoices/expenses and payments,
running balance computations, and ledger presentation into a single
generic algorithm.  Both CustomerService and VendorService delegate to
this module rather than reimplementing the same loop.
"""

from calendar import monthrange
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum

from app.common.exceptions import BadRequestException
from app.common.financial import quantize_money
from app.common.reporting_time import reporting_date

# Default statement window when the caller does not supply explicit bounds.
DEFAULT_STATEMENT_PERIOD_DAYS = 365

#: Statuses excluded from statement balances: drafts are not yet
#: receivable/payable, and canceled documents — including payments recorded
#: against them — must not move the balance. Plain strings so the predicate
#: applies to invoices (draft/canceled) and expenses (canceled) alike.
#:
#: The vendor statement applies it to the debit side (documents) and the credit
#: side (payments recorded against them) alike, or opening balances would drift
#: after cancellations. The customer statement uses ``Invoice.is_posted``, the
#: same rule on the invoice itself.
EXCLUDED_STATEMENT_STATUSES: tuple[str, ...] = ("draft", "canceled")


def default_statement_period(
    period_start: date | None = None,
    period_end: date | None = None,
) -> tuple[date, date]:
    """Resolve a statement period, defaulting to the last 12 months.

    Shared by the customer and vendor statement endpoints so both expose the
    same defaulting behaviour: ``period_end`` defaults to today and
    ``period_start`` defaults to ``period_end`` minus 12 months.
    """
    if period_end is None:
        period_end = reporting_date()
    if period_start is None:
        period_start = period_end - timedelta(days=DEFAULT_STATEMENT_PERIOD_DAYS)
    return period_start, period_end


class StatementRange(StrEnum):
    """Period presets of a statement of account (handoff §5.2)."""

    LAST_12_MONTHS = "last_12_months"
    THIS_MONTH = "this_month"
    LAST_MONTH = "last_month"
    THIS_QUARTER = "this_quarter"
    THIS_YEAR = "this_year"
    ALL = "all"
    CUSTOM = "custom"


def _twelve_months_before(day: date) -> date:
    """The same calendar day a year earlier (29 February becomes the 28th)."""
    year = day.year - 1
    return date(year, day.month, min(day.day, monthrange(year, day.month)[1]))


def resolve_statement_period(
    preset: StatementRange | None,
    period_start: date | None,
    period_end: date | None,
    *,
    first_activity: Callable[[date], date],
) -> tuple[date, date]:
    """The first and last day a statement covers.

    Without a preset the dates are used as given; a missing end is today and
    a missing start is 12 months before the end. Presets end today (last month
    ends with the month) and follow the organisation's time zone and financial
    year, as the reports do. ``first_activity(end)`` gives the first day of an
    account's history and is only called for ``ALL``.
    """
    if preset in (None, StatementRange.CUSTOM):
        if preset and (period_start is None or period_end is None):
            raise BadRequestException(
                "range=custom requires both period_start and period_end",
                field="period_start",
            )
        end = period_end or reporting_date()
        start = period_start or _twelve_months_before(end)
        if start > end:
            raise BadRequestException(
                "period_start must be on or before period_end", field="period_start"
            )
        return start, end

    if period_start is not None or period_end is not None:
        raise BadRequestException(
            "period_start/period_end are only supported with range=custom",
            field="range",
        )
    today = reporting_date()
    if preset is StatementRange.LAST_12_MONTHS:
        return _twelve_months_before(today), today
    if preset is StatementRange.ALL:
        return first_activity(today), today

    from app.modules.statements.schemas import RangePreset, ResolvedPeriod

    period = ResolvedPeriod.resolve(RangePreset(preset.value), today=today)
    return period.date_from, period.date_to


def statement_number(prefix: str, account_code: str | None, period_end: date) -> str:
    """The computed, never stored reference, e.g. ``SOA-0001-20261202``."""
    digits = (account_code or "").rpartition("-")[2]
    parts = (prefix, digits, f"{period_end:%Y%m%d}")
    return "-".join(part for part in parts if part)


@dataclass(frozen=True, slots=True)
class OpenItem:
    """A posted document with what was paid on it by the statement's end."""

    source_id: str
    reference: str
    issued: date
    due_date: date
    total: Decimal
    paid: Decimal

    @property
    def balance(self) -> Decimal:
        return quantize_money(self.total - self.paid)

    def days_overdue(self, as_of: date) -> int:
        """Whole days past the due date; 0 on the due date itself."""
        return max((as_of - self.due_date).days, 0)


@dataclass(frozen=True, slots=True)
class Ageing:
    """What is still owed, by days past the due date."""

    current: Decimal
    days_1_30: Decimal
    days_31_60: Decimal
    days_61_90: Decimal
    over_90: Decimal


@dataclass(frozen=True, slots=True)
class OpenPosition:
    """The unpaid documents behind a closing balance."""

    outstanding: list[OpenItem]
    outstanding_total: Decimal
    credit: Decimal
    ageing: Ageing
    overdue: Decimal
    difference: Decimal

    @property
    def reconciled(self) -> bool:
        return self.difference == 0


def _ageing_bucket(days_overdue: int) -> int:
    """Position in ``Ageing``: current, 1-30, 31-60, 61-90, over 90."""
    return next(
        (i for i, last in enumerate((0, 30, 60, 90)) if days_overdue <= last), 4
    )


def open_position(
    items: Iterable[OpenItem], *, as_of: date, closing_balance: Decimal
) -> OpenPosition:
    """Split posted documents into what is owed and what is in credit.

    An overpaid document owes nothing; what was paid beyond its total is the
    account's ``credit``. So ``outstanding_total - credit`` must equal the
    ledger's closing balance, and ``difference`` is what is left unexplained,
    such as a payment dated before its invoice. ``overdue`` is the part of the
    balance due that is late: never more than the balance, because credit
    counts against it.
    """
    items = list(items)
    outstanding = sorted(
        (item for item in items if item.balance > 0),
        key=lambda item: (item.due_date, item.reference),
    )
    credit = sum((-i.balance for i in items if i.balance < 0), Decimal("0.00"))
    buckets = [Decimal("0.00")] * 5
    for item in outstanding:
        buckets[_ageing_bucket(item.days_overdue(as_of))] += item.balance
    total = sum(buckets, Decimal("0.00"))
    return OpenPosition(
        outstanding=outstanding,
        outstanding_total=total,
        credit=credit,
        ageing=Ageing(*buckets),
        overdue=max(min(total - buckets[0], closing_balance), Decimal("0.00")),
        difference=quantize_money(closing_balance - (total - credit)),
    )


@dataclass(frozen=True, slots=True)
class DebitEntry:
    """A charge row (invoice / expense / PO) to be added to the ledger."""

    date: date
    description: str
    amount: Decimal
    source_type: str = "debit"
    source_id: str | None = None
    reference: str | None = None
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class CreditEntry:
    """A payment row to be subtracted from the ledger."""

    date: date
    description: str
    amount: Decimal
    source_type: str = "credit"
    source_id: str | None = None
    reference: str | None = None
    detail: str | None = None


class StatementGenerator:
    """
    Pure-function generator that merges debits and credits into a
    chronological ledger with a running balance.

    Returns plain dicts so that callers can wrap them in their own
    domain-specific Pydantic schemas (StatementTransaction,
    VendorStatementTransaction, etc.) without coupling.
    """

    @staticmethod
    def generate(
        *,
        opening_balance: Decimal,
        period_start: date,
        debits: list[DebitEntry],
        credits: list[CreditEntry],
    ) -> tuple[list[dict], dict]:
        """
        Build a statement ledger.

        Args:
            opening_balance: Balance carried forward from before period_start.
            period_start: First day of the statement period (used in opening row).
            debits: Charge entries (invoices, expenses) within the period.
            credits: Payment entries within the period. Entries of one kind
                on the same day keep the order they are passed in.

        Returns:
            (transactions, summary) where:
                transactions — list of dicts with keys:
                    date, description, amount, payment, balance,
                    source_type, source_id, reference, detail
                summary — dict with keys:
                    opening_balance, invoiced_amount, amount_paid, balance_due
        """
        transactions: list[dict] = []
        running_balance = opening_balance

        # Opening balance row
        transactions.append(
            {
                "date": period_start,
                "description": "Opening Balance",
                "amount": opening_balance,
                "payment": Decimal("0.00"),
                "balance": opening_balance,
                "source_type": "opening_balance",
                "source_id": None,
                "reference": None,
                "detail": "Balance carried forward",
            }
        )

        # Tag and merge — debits sort_key=0 so they appear before credits
        # on the same date (invoice first, then payment).
        tagged: list[tuple[date, int, str, DebitEntry | CreditEntry]] = []
        for d in debits:
            tagged.append((d.date, 0, "debit", d))
        for c in credits:
            tagged.append((c.date, 1, "credit", c))

        tagged.sort(key=lambda t: (t[0], t[1]))

        invoiced_amount = Decimal("0.00")
        amount_paid = Decimal("0.00")

        for _, _, kind, entry in tagged:
            if kind == "debit":
                running_balance = quantize_money(running_balance + entry.amount)
                invoiced_amount = quantize_money(invoiced_amount + entry.amount)
                transactions.append(
                    {
                        "date": entry.date,
                        "description": entry.description,
                        "amount": entry.amount,
                        "payment": Decimal("0.00"),
                        "balance": running_balance,
                        "source_type": entry.source_type,
                        "source_id": entry.source_id,
                        "reference": entry.reference,
                        "detail": entry.detail,
                    }
                )
            else:
                running_balance = quantize_money(running_balance - entry.amount)
                amount_paid = quantize_money(amount_paid + entry.amount)
                transactions.append(
                    {
                        "date": entry.date,
                        "description": entry.description,
                        "amount": Decimal("0.00"),
                        "payment": entry.amount,
                        "balance": running_balance,
                        "source_type": entry.source_type,
                        "source_id": entry.source_id,
                        "reference": entry.reference,
                        "detail": entry.detail,
                    }
                )

        summary = {
            "opening_balance": opening_balance,
            "invoiced_amount": invoiced_amount,
            "amount_paid": amount_paid,
            "balance_due": running_balance,
        }

        return transactions, summary
