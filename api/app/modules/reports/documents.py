"""The reports as printable documents (columns: handoff §6).

Each function reads one report through its service and lays it out once; the
PDF and the Excel file both come from that.
"""

from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app.common.document_format import format_document_date
from app.common.excel import tax_type_label
from app.common.report_document import (
    Column,
    Kind,
    ReportDocument,
    ReportFigure,
    ReportTable,
    Row,
    Strong,
)
from app.constants.enums import (
    ExpenseStatus,
    InvoiceStatus,
    PaymentMethod,
    PurchaseOrderStatus,
)
from app.modules.reports.books import PURCHASES, SALES, ZERO, Book
from app.modules.reports.schemas import AgingBuckets
from app.modules.reports.service import ReportsService, as_of, total_of
from app.modules.statements.schemas import (
    Figure,
    IncomeSection,
    ReportPeriod,
    StatementSection,
)
from app.modules.statements.service import StatementsService

_MONEY, _DATE, _COUNT = Kind.MONEY, Kind.DATE, Kind.COUNT


@dataclass(frozen=True, slots=True)
class ReportRequest:
    """Whose report, over which days, in which currency."""

    organisation: str
    period: ReportPeriod
    currency: str

    def document(
        self,
        title: str,
        slug: str,
        *,
        details: Sequence[tuple[str, str]] = (),
        on_one_day: bool = False,
        **parts: Any,
    ) -> ReportDocument:
        """``on_one_day`` for how things stood on the last day, not over a period."""
        period = self.period
        compared = period.compare_window
        covers = ("Period", _days(*period.window))
        if on_one_day:
            covers = ("As at", _day(period.date_to))
            parts["date_label"] = "As at"
        return ReportDocument(
            title=title,
            slug=slug,
            organisation=self.organisation,
            period_start=period.date_from,
            period_end=period.date_to,
            period_label=period.label,
            compare_label=period.compare_label,
            currency=self.currency,
            details=[
                covers,
                *([("Compared with", _days(*compared))] if compared else []),
                ("Currency", self.currency),
                *details,
            ],
            **parts,
        )


def _days(start: date, end: date) -> str:
    return f"{_day(start)} - {_day(end)}"


def _day(day: date) -> str:
    return format_document_date(day, "%d %b %Y")


def _figures(
    report: Any, *names: tuple[str, str], boxed: Sequence[str]
) -> list[ReportFigure]:
    """Figures from a report's metrics, with the comparison's beside them."""
    return [
        ReportFigure(
            label,
            getattr(report.metrics, name),
            getattr(report.comparison, name) if report.comparison else None,
            name in boxed,
        )
        for name, label in names
    ]


# Income statement and cashflow


def _statement_columns(period: ReportPeriod) -> list[Column]:
    columns = [Column("", width=0.56), Column(period.label, _MONEY, 0.22)]
    if period.compare_label:
        columns.append(Column(period.compare_label, _MONEY, 0.22))
    return columns


def _amounts(label: str, figure: Figure) -> tuple[Any, ...]:
    if figure.previous_amount is None:
        return label, figure.amount
    return label, figure.amount, figure.previous_amount


def _statement_rows(title: str, section: StatementSection) -> Iterator[Row]:
    """A section: its heading, its lines and their total."""
    yield Strong((title, None, None))
    for line in section.lines:
        yield _amounts(line.label, line)
    yield Strong(_amounts(f"Total {title[0].lower()}{title[1:]}", section.total))


def income_statement(
    service: StatementsService, request: ReportRequest
) -> ReportDocument:
    period, currency = request.period, request.currency
    statement = service.get_income_statement(period, currency)
    profit = "Net profit" if statement.net_profit.amount >= 0 else "Net loss"

    def lines() -> Iterator[Row]:
        yield from _statement_rows("Revenue", statement.revenue)
        yield from _statement_rows("Cost of sales", statement.cost_of_sales)
        yield Strong(_amounts("Gross profit", statement.gross_profit))
        yield from _statement_rows("Operating expenses", statement.operating_expenses)
        yield Strong(_amounts(profit, statement.net_profit))

    def transactions() -> Iterator[Row]:
        for row in service.reader.stream(service.income_transactions(period, currency)):
            yield (
                IncomeSection(row.section).label,
                row.line,
                row.date,
                row.reference,
                row.party_name,
                row.amount,
            )

    def figure(label: str, amount: Figure) -> ReportFigure:
        return ReportFigure(label, amount.amount, amount.previous_amount)

    return request.document(
        "Income statement",
        "income-statement",
        details=[("Basis", "Accrual, excl. VAT")],
        figures=[
            figure("Revenue", statement.revenue.total),
            figure("Gross profit", statement.gross_profit),
            figure("Operating expenses", statement.operating_expenses.total),
            figure(profit, statement.net_profit),
        ],
        tables=[
            ReportTable("Income statement", _statement_columns(period), lines()),
            ReportTable(
                "Transactions",
                [
                    Column("Section"),
                    Column("Line"),
                    Column("Date", _DATE),
                    Column("Reference"),
                    Column("Party"),
                    Column("Amount", _MONEY),
                ],
                transactions(),
                is_transactions=True,
                in_pdf=False,
            ),
        ],
        note=(
            "Amounts are after discounts and exclude VAT. Cost of sales: "
            f"{', '.join(statement.cost_of_sales_categories) or 'none chosen'}."
        ),
    )


def cashflow(service: StatementsService, request: ReportRequest) -> ReportDocument:
    period, currency = request.period, request.currency
    report = service.get_cashflow(period, currency)

    def lines() -> Iterator[Row]:
        yield Strong(_amounts("Opening cash", report.opening_cash))
        yield from _statement_rows("Cash in", report.cash_in)
        yield from _statement_rows("Cash out", report.cash_out)
        yield Strong(_amounts("Net cashflow", report.net_cashflow))
        yield Strong(_amounts("Closing cash", report.closing_cash))

    def transactions() -> Iterator[Row]:
        for row in service.reader.stream(service.cash_transactions(period, currency)):
            document = row.document_reference
            received = row.direction == "in"
            method = PaymentMethod(row.payment_method).label
            yield (
                row.date,
                row.reference,
                row.direction.capitalize(),
                row.group,
                f"{document} · {method}"
                if received
                else f"{row.party_name} · {document}",
                row.amount if received else None,
                None if received else -row.amount,
                row.amount,
            )

    def figure(label: str, amount: Figure) -> ReportFigure:
        return ReportFigure(label, amount.amount, amount.previous_amount)

    came, went = report.cash_in, report.cash_out
    return request.document(
        "Cashflow statement",
        "cashflow",
        details=[("Basis", "Cash")],
        figures=[
            figure("Opening cash", report.opening_cash),
            figure("Cash in", came.total),
            figure("Cash out", went.total),
            figure("Closing cash", report.closing_cash),
        ],
        tables=[
            ReportTable("Cashflow", _statement_columns(period), lines()),
            ReportTable(
                "Transactions",
                [
                    Column("Date", _DATE, 0.13),
                    Column("Reference", width=0.14),
                    Column("Direction"),
                    Column("Group", width=0.2),
                    Column("Detail", width=0.25),
                    Column("In", _MONEY, 0.14),
                    Column("Out", _MONEY, 0.14),
                    Column("Amount", _MONEY),
                ],
                transactions(),
                total=(
                    "Totals",
                    None,
                    None,
                    None,
                    None,
                    came.total.amount,
                    went.total.amount,
                    report.net_cashflow.amount,
                ),
                is_transactions=True,
            ),
        ],
        note=(
            "Payments received and paid. Starting cash: "
            f"{currency} {report.starting_cash:,.2f}."
        ),
        known_rows=sum(line.transaction_count for line in [*came.lines, *went.lines]),
    )


# Sales and purchases

_INVOICE_STATUS = {
    InvoiceStatus.SENT: "Sent",
    InvoiceStatus.PARTIAL: "Partially paid",
    InvoiceStatus.PAID: "Paid",
    InvoiceStatus.OVERDUE: "Overdue",
}


def _running(rows: Iterator[Any], *names: str) -> tuple[Iterator[Any], list[Any]]:
    """``rows``, and a list that holds the sum of ``names`` once they are read."""
    sums = [ZERO for _ in names]

    def counted() -> Iterator[Any]:
        for row in rows:
            for index, name in enumerate(names):
                sums[index] += getattr(row, name)
            yield row

    return counted(), sums


class _Late(Sequence[Any]):
    """A total row worked out only when it is printed, after the rows."""

    def __init__(self, build: Callable[[], Sequence[Any]]) -> None:
        self._build = build

    def __getitem__(self, index: Any) -> Any:
        return self._build()[index]

    def __len__(self) -> int:
        return len(self._build())


def _balance_table(
    who: str, billed: str, paid: str, day: date, rows: Sequence[tuple[Any, ...]]
) -> ReportTable:
    """What each customer or vendor did in the period and owes at its end."""
    return ReportTable(
        f"{who} balances at {_day(day)}",
        [
            Column(who, width=0.36),
            *(
                Column(label, _MONEY, 0.16)
                for label in (billed, paid, "Outstanding", "Overdue")
            ),
        ],
        rows,
        total=("Total", *(total_of(row[i] for row in rows) for i in range(1, 5))),
    )


def sales_report(
    service: ReportsService,
    request: ReportRequest,
    *,
    customer_id: UUID | None = None,
) -> ReportDocument:
    period, currency = request.period, request.currency
    report = service.get_sales_summary(period, currency, customer_id=customer_id)
    metrics = report.metrics
    invoices, sums = _running(
        service.repo.stream(
            service.sales_ledger(period, currency, customer_id=customer_id)
        ),
        "paid",
        "balance",
    )
    day = as_of(period.date_to)
    return request.document(
        "Sales report",
        "sales-report",
        details=[
            ("Customer", service.party_name(SALES, customer_id) or "All customers")
        ],
        figures=_figures(
            report,
            ("net_revenue", "Total sales (excl. VAT)"),
            ("total_invoiced", "Total invoiced"),
            ("collected", "Collected"),
            ("outstanding_balance", "Outstanding"),
            ("overdue_balance", "Overdue"),
            ("customer_credit", "Customer credit"),
            boxed=("net_revenue", "total_invoiced", "collected", "outstanding_balance"),
        ),
        tables=[
            ReportTable(
                "Invoices",
                [
                    Column("Invoice", width=0.13),
                    Column("Date", _DATE, 0.13),
                    Column("Due", _DATE),
                    Column("Customer", width=0.22),
                    Column("Net", _MONEY, 0.13),
                    Column("VAT", _MONEY, 0.12),
                    Column("Total", _MONEY, 0.135),
                    Column("Paid", _MONEY),
                    Column("Balance", _MONEY, 0.135),
                    Column("Status"),
                ],
                (
                    (
                        row.reference,
                        row.date,
                        row.due_date,
                        row.party_name,
                        row.net,
                        row.tax,
                        row.total,
                        row.paid,
                        row.balance,
                        _INVOICE_STATUS[InvoiceStatus(row.status)],
                    )
                    for row in invoices
                ),
                total=_Late(
                    lambda: (
                        "Total",
                        None,
                        None,
                        None,
                        metrics.net_revenue,
                        metrics.tax_collected,
                        metrics.total_invoiced,
                        *sums,
                        None,
                    )
                ),
                note=f"Paid and balance at {_day(day)}",
                is_transactions=True,
            ),
            _balance_table(
                "Customer",
                "Invoiced",
                "Collected",
                day,
                [
                    (
                        row.customer_name,
                        row.invoiced,
                        row.collected,
                        row.outstanding,
                        row.overdue,
                    )
                    for row in report.customers
                ],
            ),
        ],
        known_rows=metrics.invoice_count + len(report.customers),
    )


def purchases_report(
    service: ReportsService,
    request: ReportRequest,
    *,
    vendor_id: UUID | None = None,
) -> ReportDocument:
    period, currency = request.period, request.currency
    report = service.get_purchases_summary(period, currency, vendor_id=vendor_id)
    metrics = report.metrics
    expenses, sums = _running(
        service.repo.stream(
            service.purchases_ledger(period, currency, vendor_id=vendor_id)
        ),
        "paid",
        "balance",
    )
    orders = service.repo.purchase_orders(*period.window, currency, vendor_id=vendor_id)
    day = as_of(period.date_to)
    return request.document(
        "Purchases report",
        "purchases-report",
        details=[("Vendor", service.party_name(PURCHASES, vendor_id) or "All vendors")],
        figures=_figures(
            report,
            ("total_expenses", "Expenses (incl. VAT)"),
            ("actual_spend", "Expenses (excl. VAT)"),
            ("paid", "Paid"),
            ("po_ordered", "Purchase orders"),
            ("outstanding_payables", "Outstanding payables"),
            ("overdue_payables", "Overdue"),
            ("vendor_credit", "Vendor credit"),
            ("po_not_yet_billed", "Orders not yet billed"),
            boxed=("total_expenses", "paid", "po_ordered", "outstanding_payables"),
        ),
        tables=[
            ReportTable(
                "Expenses",
                [
                    Column("Expense", width=0.14),
                    Column("Date", _DATE, 0.13),
                    Column("Due", _DATE),
                    Column("Vendor", width=0.23),
                    Column("Category", width=0.2),
                    Column("Net", _MONEY),
                    Column("VAT", _MONEY),
                    Column("Total", _MONEY, 0.15),
                    Column("Paid", _MONEY),
                    Column("Balance", _MONEY, 0.15),
                    Column("Status"),
                    Column("PO"),
                ],
                (
                    (
                        row.reference,
                        row.date,
                        row.due_date,
                        row.party_name,
                        row.category,
                        row.net,
                        row.tax,
                        row.total,
                        row.paid,
                        row.balance,
                        ExpenseStatus(row.status).label,
                        row.po_reference,
                    )
                    for row in expenses
                ),
                total=_Late(
                    lambda: (
                        "Total",
                        *[None] * 4,
                        metrics.actual_spend,
                        metrics.input_vat_estimate,
                        metrics.total_expenses,
                        *sums,
                        None,
                        None,
                    )
                ),
                note=f"Paid and balance at {_day(day)}",
                is_transactions=True,
            ),
            _balance_table(
                "Vendor",
                "Billed",
                "Paid",
                day,
                [
                    (
                        row.vendor_name,
                        row.billed,
                        row.paid,
                        row.outstanding,
                        row.overdue,
                    )
                    for row in report.vendors
                ],
            ),
            ReportTable(
                "Categories",
                [
                    Column("Category", width=0.4),
                    Column("Expenses", _COUNT, 0.16),
                    Column("Net", _MONEY, 0.22),
                    Column("Total", _MONEY, 0.22),
                ],
                [
                    (row.category, row.expense_count, row.net, row.total)
                    for row in report.categories
                ],
                total=(
                    "Total",
                    metrics.expense_count,
                    metrics.actual_spend,
                    metrics.total_expenses,
                ),
            ),
            ReportTable(
                "Purchase orders",
                [
                    Column("Purchase order", width=0.16),
                    Column("Date", _DATE, 0.13),
                    Column("Vendor", width=0.23),
                    Column("Ordered", _MONEY, 0.16),
                    Column("Billed", _MONEY, 0.16),
                    Column("Not yet billed", _MONEY, 0.16),
                    Column("Status"),
                ],
                (
                    (
                        row.reference,
                        row.date,
                        row.party_name,
                        row.ordered,
                        row.billed,
                        row.not_yet_billed,
                        PurchaseOrderStatus(row.status).label,
                    )
                    for row in service.repo.stream(orders)
                ),
                total=(
                    "Total",
                    None,
                    None,
                    metrics.po_ordered,
                    metrics.po_billed,
                    metrics.po_not_yet_billed,
                    None,
                ),
                note="Commitments, not spend",
            ),
        ],
        known_rows=metrics.expense_count + metrics.po_count + len(report.vendors),
    )


# Ageing

#: The ages a balance is split into, by their field in ``AgingBuckets``.
_AGES = (
    ("current", "Not yet due"),
    ("days_1_30", "1-30 days"),
    ("days_31_60", "31-60 days"),
    ("days_61_90", "61-90 days"),
    ("days_90_plus", "Over 90 days"),
    ("total", "Total"),
)


def _ageing(
    request: ReportRequest,
    service: ReportsService,
    book: Book,
    totals: AgingBuckets,
    parties: Sequence[tuple[str, BaseModel]],
    *,
    party_id: UUID | None,
    title: str,
    who: str,
    what: str,
) -> ReportDocument:
    """What is owed by age, for each party and then on each document."""
    day, currency = request.period.date_to, request.currency

    def ages(owed: BaseModel) -> list[Decimal]:
        return [getattr(owed, name) for name, _ in _AGES]

    def documents() -> Iterator[Row]:
        statement = service.aged_documents(book, currency, day, party_id)
        for row in service.repo.stream(statement):
            yield (
                row.reference,
                row.date,
                row.due_date,
                row.party_name,
                max(row.days_overdue, 0) or None,
                row.total,
                row.paid,
                row.balance,
            )

    return request.document(
        title,
        title.lower().replace(" ", "-"),
        on_one_day=True,
        details=[(who, service.party_name(book, party_id) or f"All {who.lower()}s")],
        figures=[
            ReportFigure("Total owed", totals.total),
            ReportFigure("Overdue", totals.total - totals.current),
            *(
                ReportFigure(label, getattr(totals, name), None, name == "days_90_plus")
                for name, label in _AGES
                if name != "total"
            ),
        ],
        tables=[
            ReportTable(
                f"Owed by {who.lower()}" if book is SALES else f"Owed to {who.lower()}",
                [
                    Column(who, width=0.22),
                    *(Column(label, _MONEY, 0.13) for _, label in _AGES),
                ],
                [(name, *ages(owed)) for name, owed in parties],
                total=("Total", *ages(totals)),
            ),
            ReportTable(
                f"Unpaid {what.lower()}s",
                [
                    Column(what, width=0.13),
                    Column("Date", _DATE, 0.12),
                    Column("Due", _DATE, 0.12),
                    Column(who, width=0.21),
                    Column("Days late", _COUNT, 0.1),
                    Column("Total", _MONEY, 0.14),
                    Column("Paid", _MONEY),
                    Column("Balance", _MONEY, 0.14),
                ],
                documents(),
                total=("Total", *[None] * 6, totals.total),
                is_transactions=True,
            ),
        ],
        note="What was paid above a document is credit and is not taken off.",
        known_rows=len(parties),
    )


def aged_receivables(
    service: ReportsService,
    request: ReportRequest,
    *,
    customer_id: UUID | None = None,
) -> ReportDocument:
    report = service.get_aged_receivables(
        request.currency, request.period.date_to, customer_id
    )
    return _ageing(
        request,
        service,
        SALES,
        report.totals,
        [(row.customer_name, row) for row in report.customers],
        party_id=customer_id,
        title="Aged receivables",
        who="Customer",
        what="Invoice",
    )


def aged_payables(
    service: ReportsService,
    request: ReportRequest,
    *,
    vendor_id: UUID | None = None,
) -> ReportDocument:
    report = service.get_aged_payables(
        request.currency, request.period.date_to, vendor_id
    )
    return _ageing(
        request,
        service,
        PURCHASES,
        report.totals,
        [(row.vendor_name, row) for row in report.vendors],
        party_id=vendor_id,
        title="Aged payables",
        who="Vendor",
        what="Expense",
    )


# VAT


def _tax_type_table(title: str, rows: Sequence[Any]) -> ReportTable:
    return ReportTable(
        title,
        [
            Column("Tax type", width=0.4),
            Column("Taxable value", _MONEY, 0.22),
            Column("VAT", _MONEY, 0.22),
            Column("Documents", _COUNT, 0.16),
        ],
        [
            (
                tax_type_label(row.tax_type, row.tax_rate),
                row.taxable_value,
                row.tax_amount,
                row.document_count,
            )
            for row in rows
        ],
        total=(
            "Total",
            total_of(row.taxable_value for row in rows),
            total_of(row.tax_amount for row in rows),
            None,
        ),
    )


def vat_report(service: ReportsService, request: ReportRequest) -> ReportDocument:
    period, currency = request.period, request.currency
    report = service.get_tax_report(period, currency)
    metrics, conversion = report.metrics, report.conversion
    net = metrics.net_vat_estimate
    transactions = service.repo.tax_transactions(*period.window, currency)

    def rows() -> Iterator[Row]:
        for row in service.repo.stream(transactions):
            converted = row.currency != currency
            yield (
                "Sale" if row.source_type == "invoice" else "Purchase",
                row.reference,
                row.date,
                row.party_name,
                row.party_reference,
                row.currency,
                row.net,
                row.standard_rated,
                row.tax,
                row.exchange_rate if converted else None,
                ("Estimated" if row.rate_estimated else "Entered")
                if converted
                else None,
            )

    note = report.filing_warning
    if conversion.converted_document_count:
        note = (
            f"{conversion.converted_document_count} document(s) in "
            f"{', '.join(conversion.currencies)} are converted to {currency}, "
            f"{conversion.estimated_document_count} of them at the rate in Settings "
            f"because they have no exchange rate of their own. {note}"
        )
    previous = report.comparison
    return request.document(
        "VAT report",
        "vat-report-estimate",
        details=[("Status", "Estimate · not a return")],
        figures=[
            *_figures(
                report,
                ("taxable_sales", "Taxable sales (standard-rated)"),
                ("vat_collected", "Output VAT"),
                ("taxable_purchases", "Taxable purchases (standard-rated)"),
                ("input_vat_estimate", "Input VAT"),
                boxed=("vat_collected", "input_vat_estimate"),
            ),
            ReportFigure(
                "Net VAT payable" if net >= 0 else "Net VAT recoverable",
                abs(net),
                # Beside an absolute amount: negative when it went the other way.
                None
                if previous is None
                else previous.net_vat_estimate * (1 if net >= 0 else -1),
            ),
        ],
        tables=[
            _tax_type_table("Sales · output VAT", report.sales_by_tax_type),
            _tax_type_table("Purchases · input VAT", report.purchases_by_tax_type),
            ReportTable(
                "Transactions",
                [
                    Column("Type", width=0.1),
                    Column("Reference", width=0.14),
                    Column("Date", _DATE, 0.13),
                    Column("Party", width=0.24),
                    Column("Vendor ref."),
                    Column("Currency", width=0.12),
                    Column("Net", _MONEY, 0.14),
                    Column("Standard-rated", _MONEY),
                    Column("VAT", _MONEY, 0.13),
                    Column("Exchange rate", _MONEY),
                    Column("Rate"),
                ],
                rows(),
                is_transactions=True,
            ),
        ],
        note=note,
    )
