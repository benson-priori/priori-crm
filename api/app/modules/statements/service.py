"""Income statement and cashflow, read through the two books.

- Income statement: accrual. What was invoiced and recorded in the period,
  after discounts and excluding VAT. Revenue by item, expenses by category;
  the organisation chooses which categories are cost of sales.
- Cashflow: payments received and paid in the period, whatever they settle.

Read-only: never flushes or commits.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy import Select, String, case, func, literal, select, union_all
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.search import build_search_clause
from app.modules.expenses.models import Expense, ExpensePayment
from app.modules.invoices.models import Invoice, Payment
from app.modules.reports.books import (
    PURCHASES,
    SALES,
    ZERO,
    Book,
    BookReader,
    ReportReader,
    source_literal,
)
from app.modules.reports.service import bucketed, page_of, total_of
from app.modules.settings import cache
from app.modules.statements.schemas import (
    CashBucket,
    CashflowCounts,
    CashflowEntry,
    CashflowResponse,
    Figure,
    IncomeSection,
    IncomeStatementResponse,
    IncomeStatementTransaction,
    Margin,
    ReportPeriod,
    StatementLine,
    StatementOverviewResponse,
    StatementSection,
)

#: ``key -> (label, transactions, amount)``
type Groups = dict[str, tuple[str, int, Decimal]]


def _groups(rows: list[Any]) -> Groups:
    """``(key, label, transactions, amount)`` rows as groups."""
    return {str(key): (label, count, amount) for key, label, count, amount in rows}


def _total(groups: Groups) -> Decimal:
    return total_of(amount for _, _, amount in groups.values())


def _section(current: Groups, previous: Groups | None) -> StatementSection:
    """Lines of both periods side by side, largest first, with their total."""
    lines = []
    for key in {**current, **(previous or {})}:
        label, count, amount = current.get(key, ("", 0, ZERO))
        before = None
        if previous is not None:
            old_label, _, before = previous.get(key, ("", 0, ZERO))
            label = label or old_label
        lines.append(
            StatementLine.of(
                amount, before, key=key, label=label, transaction_count=count
            )
        )
    lines.sort(key=lambda line: (-line.amount, line.label.casefold(), line.key))
    return StatementSection(
        lines=lines,
        total=Figure.of(
            _total(current), None if previous is None else _total(previous)
        ),
    )


def _combined(first: Figure, second: Figure, sign: int) -> Figure:
    """``first`` plus or minus ``second``, in both periods."""
    previous = None
    if first.previous_amount is not None and second.previous_amount is not None:
        previous = first.previous_amount + sign * second.previous_amount
    return Figure.of(first.amount + sign * second.amount, previous)


def _plus(first: Figure, second: Figure) -> Figure:
    return _combined(first, second, 1)


def _less(first: Figure, second: Figure) -> Figure:
    return _combined(first, second, -1)


def _matches(search: str | None, *columns: Any) -> list[ColumnElement[bool]]:
    clause = build_search_clause(search, *columns) if search else None
    return [] if clause is None else [clause]


class StatementsService:
    """Read-only reporting service; never mutates state."""

    def __init__(self, db: Session, current_user=None) -> None:
        self.db = db
        self.current_user = current_user
        self.reader = ReportReader(db)

    def _book(self, book: Book, currency: str) -> BookReader:
        return BookReader(self.db, book, currency)

    # Income statement

    def get_income_statement(
        self, period: ReportPeriod, currency: str
    ) -> IncomeStatementResponse:
        """Revenue less cost of sales less operating expenses."""
        now = self._income_groups(*period.window, currency)
        before = (
            self._income_groups(*period.compare_window, currency)
            if period.compare_window
            else None
        )
        revenue, cost_of_sales, operating = (
            _section(now[section], before[section] if before else None)
            for section in IncomeSection
        )
        gross_profit = _less(revenue.total, cost_of_sales.total)
        net_profit = _less(gross_profit, operating.total)
        return IncomeStatementResponse(
            period=period,
            currency=currency,
            revenue=revenue,
            cost_of_sales=cost_of_sales,
            gross_profit=gross_profit,
            gross_margin=Margin.of(gross_profit, revenue.total),
            operating_expenses=operating,
            net_profit=net_profit,
            net_margin=Margin.of(net_profit, revenue.total),
            cost_of_sales_categories=[
                category.value
                for category in cache.current().reports.cost_of_sales_categories
            ],
        )

    def _income_groups(
        self, start: date, end: date, currency: str
    ) -> dict[IncomeSection, Groups]:
        cost_categories = cache.current().reports.cost_of_sales_categories
        groups: dict[IncomeSection, Groups] = {section: {} for section in IncomeSection}
        for item, count, net in self._book(SALES, currency).net_by_item(start, end):
            groups[IncomeSection.REVENUE][item] = (item, count, net)
        expenses = self._book(PURCHASES, currency)
        for category, count, net, _ in expenses.totals_by(Expense.category, start, end):
            section = (
                IncomeSection.COST_OF_SALES
                if category in cost_categories
                else IncomeSection.OPERATING_EXPENSES
            )
            groups[section][category] = (category, count, net)
        return groups

    def get_overview(
        self, period: ReportPeriod, currency: str
    ) -> StatementOverviewResponse:
        """The income statement in four figures."""
        statement = self.get_income_statement(period, currency)
        return StatementOverviewResponse(
            period=period,
            currency=currency,
            total_revenue=statement.revenue.total,
            total_expenses=_plus(
                statement.cost_of_sales.total, statement.operating_expenses.total
            ),
            net_profit=statement.net_profit,
            profit_margin=statement.net_margin,
        )

    def income_transactions(
        self,
        period: ReportPeriod,
        currency: str,
        *,
        section: IncomeSection | None = None,
        line: str | None = None,
        search: str | None = None,
    ) -> Select:
        """What each document adds to each line, newest first."""
        start, end = period.window
        sold = self._book(SALES, currency).line_nets(start, end)
        document = (
            sold.c.item,
            sold.c.date,
            sold.c.reference,
            sold.c.party_name,
            sold.c.document_id,
        )
        revenue = select(
            literal(IncomeSection.REVENUE.value).label("section"),
            sold.c.item.label("line"),
            sold.c.date.label("date"),
            sold.c.reference.label("reference"),
            sold.c.party_name.label("party_name"),
            func.sum(sold.c.net).label("amount"),
            source_literal(SALES),
            sold.c.document_id.label("source_id"),
        ).group_by(*document)
        is_cost = Expense.category.in_(cache.current().reports.cost_of_sales_categories)
        expenses = (
            select(
                case(
                    (is_cost, IncomeSection.COST_OF_SALES.value),
                    else_=IncomeSection.OPERATING_EXPENSES.value,
                ),
                Expense.category,
                PURCHASES.dated,
                PURCHASES.reference,
                PURCHASES.party_name,
                PURCHASES.net,
                source_literal(PURCHASES),
                Expense.id,
            )
            .join(PURCHASES.party, PURCHASES.party_id == PURCHASES.party.id)
            .where(*PURCHASES.documents(currency), PURCHASES.dated.between(start, end))
        )
        rows = union_all(revenue, expenses).subquery("income_transactions")
        conditions = _matches(search, rows.c.party_name, rows.c.reference, rows.c.line)
        if section is not None:
            conditions.append(rows.c.section == section.value)
        if line is not None:
            conditions.append(rows.c.line == line)
        return (
            select(rows)
            .where(*conditions)
            .order_by(
                rows.c.date.desc(),
                rows.c.reference.desc(),
                rows.c.source_id,
                rows.c.line,
            )
        )

    def list_income_transactions(
        self,
        period: ReportPeriod,
        currency: str,
        params: PaginationParams,
        **filters: Any,
    ) -> PaginatedResponse[IncomeStatementTransaction]:
        return page_of(
            self.reader,
            self.income_transactions(period, currency, **filters),
            params,
            lambda row: IncomeStatementTransaction(**row._mapping),
        )

    # Cashflow

    def _cash_before(self, day: date, currency: str) -> Decimal:
        """Cash held when ``day`` starts."""
        return (
            cache.current().reports.starting_cash_in(currency)
            + self._book(SALES, currency).payments_before(day)
            - self._book(PURCHASES, currency).payments_before(day)
        )

    def closing_cash(self, period: ReportPeriod, currency: str) -> Figure:
        """The cashflow's closing cash, without the lines behind it."""
        now, before = (
            self._cash_before(window[1] + timedelta(days=1), currency)
            if window
            else None
            for window in (period.window, period.compare_window)
        )
        return Figure.of(now, before)

    def get_cashflow(self, period: ReportPeriod, currency: str) -> CashflowResponse:
        """Opening cash, what came in and went out, and closing cash."""
        start, end = period.window
        sales, purchases = self._book(SALES, currency), self._book(PURCHASES, currency)
        starting_cash = cache.current().reports.starting_cash_in(currency)

        def moved(first: date, last: date) -> tuple[Decimal, Groups, Groups]:
            return (
                self._cash_before(first, currency),
                _groups(sales.paid_by(first, last, SALES.party_id, SALES.party_name)),
                _groups(
                    purchases.paid_by(first, last, Expense.category, Expense.category)
                ),
            )

        opening, received, paid = moved(start, end)
        opening_before, received_before, paid_before = (
            moved(*period.compare_window)
            if period.compare_window
            else (None, None, None)
        )
        cash_in = _section(received, received_before)
        cash_out = _section(paid, paid_before)
        opening_cash = Figure.of(opening, opening_before)
        net_cashflow = _less(cash_in.total, cash_out.total)
        granularity, buckets = bucketed(
            start, end, sales.paid_by_day(start, end), purchases.paid_by_day(start, end)
        )
        return CashflowResponse(
            period=period,
            currency=currency,
            starting_cash=starting_cash,
            opening_cash=opening_cash,
            cash_in=cash_in,
            cash_out=cash_out,
            net_cashflow=net_cashflow,
            closing_cash=_plus(opening_cash, net_cashflow),
            granularity=granularity,
            buckets=[
                CashBucket(
                    bucket_start=first, bucket_end=last, cash_in=came, cash_out=went
                )
                for first, last, (came, went) in buckets
            ],
        )

    def cash_transactions(
        self,
        period: ReportPeriod,
        currency: str,
        *,
        direction: Literal["in", "out"] | None = None,
        group: str | None = None,
        search: str | None = None,
    ) -> Select:
        """The payments of the period, newest first; paid ones are negative.

        ``group`` is the key of a line of the cashflow: a customer's id, or an
        expense category.
        """
        received = self._book(SALES, currency).payments(
            *period.window,
            Payment.id.label("payment_id"),
            Payment.invoice_id.label("source_id"),
            source_literal(SALES),
            literal("in").label("direction"),
            Payment.payment_date.label("date"),
            func.coalesce(Payment.payment_number, "").label("reference"),
            SALES.party_id.cast(String).label("group_key"),
            SALES.party_name.label("group"),
            SALES.party_name.label("party_name"),
            Invoice.invoice_reference.label("document_reference"),
            Payment.payment_method.label("payment_method"),
            Payment.amount.label("amount"),
        )
        paid = self._book(PURCHASES, currency).payments(
            *period.window,
            ExpensePayment.id,
            ExpensePayment.expense_id,
            source_literal(PURCHASES),
            literal("out"),
            ExpensePayment.payment_date,
            func.coalesce(ExpensePayment.payment_number, ""),
            Expense.category.label("group_key"),
            Expense.category.label("group"),
            PURCHASES.party_name,
            Expense.expense_reference,
            ExpensePayment.payment_method,
            -ExpensePayment.amount,
        )
        rows = union_all(received, paid).subquery("cash_transactions")
        conditions = _matches(
            search, rows.c.party_name, rows.c.reference, rows.c.document_reference
        )
        if direction is not None:
            conditions.append(rows.c.direction == direction)
        if group is not None:
            conditions.append(rows.c.group_key == group)
        return (
            select(rows)
            .where(*conditions)
            .order_by(rows.c.date.desc(), rows.c.reference.desc(), rows.c.payment_id)
        )

    def list_cash_transactions(
        self,
        period: ReportPeriod,
        currency: str,
        params: PaginationParams,
        **filters: Any,
    ) -> PaginatedResponse[CashflowEntry]:
        def entry(row: Any) -> CashflowEntry:
            return CashflowEntry(
                id=f"{row.source_type}:{row.payment_id}",
                source_id=row.source_id,
                source_type=row.source_type,
                direction=row.direction,
                date=row.date,
                reference=row.reference,
                group=row.group,
                party_name=row.party_name,
                document_reference=row.document_reference,
                payment_method=row.payment_method,
                amount=row.amount,
            )

        statement = self.cash_transactions(period, currency, **filters)
        return page_of(self.reader, statement, params, entry)

    def get_cashflow_counts(
        self, period: ReportPeriod, currency: str, **filters: Any
    ) -> CashflowCounts:
        """Payments each way, under the same search."""
        payments = (
            self.cash_transactions(period, currency, **filters)
            .order_by(None)
            .subquery()
        )
        statement = select(payments.c.direction, func.count()).group_by(
            payments.c.direction
        )
        counts = {direction: count for direction, count in self.reader.rows(statement)}
        return CashflowCounts(
            all=sum(counts.values()),
            cash_in=counts.get("in", 0),
            cash_out=counts.get("out", 0),
        )
