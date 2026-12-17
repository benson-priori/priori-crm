"""The dashboard (handoff §5.6), put together from the reports.

It has no calculation of its own: money comes from the income statement, the
cashflow and the books behind the reports, and every count from the filter of
the list it links to.

Read-only: never flushes or commits.
"""

from collections.abc import Callable
from datetime import date, timedelta
from typing import Any, Final

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.common.document_filters import DocumentFilterParams
from app.common.reporting_time import reporting_date
from app.constants.enums import ExpenseStatus, InvoiceStatus, PurchaseOrderStatus
from app.modules.auth.models import User
from app.modules.dashboard.schemas import (
    AttentionItem,
    DashboardFinancials,
    DashboardResponse,
    KeyFigure,
    NeedsAttention,
    OpenBalance,
    Performance,
)
from app.modules.expenses.models import Expense
from app.modules.expenses.queries import apply_expense_filters
from app.modules.expenses.schemas import ExpenseFilterParams
from app.modules.invoices.models import Invoice
from app.modules.invoices.queries import apply_invoice_filters
from app.modules.invoices.schemas import InvoiceFilterParams
from app.modules.purchase_orders.models import PurchaseOrder
from app.modules.purchase_orders.queries import apply_purchase_order_filters
from app.modules.purchase_orders.schemas import PurchaseOrderFilterParams
from app.modules.reports.books import (
    PURCHASES,
    SALES,
    Book,
    BookReader,
    ReportReader,
    total,
)
from app.modules.reports.service import as_of
from app.modules.statements.schemas import Figure, ReportPeriod
from app.modules.statements.service import StatementsService

DUE_SOON_DAYS: Final = 14
#: Orders somebody still has to approve, send or receive.
AWAITING_ACTION: Final = [
    PurchaseOrderStatus.PENDING,
    PurchaseOrderStatus.APPROVED,
    PurchaseOrderStatus.SENT,
    PurchaseOrderStatus.PARTIAL,
]


def _key_figure(figure: Figure) -> KeyFigure:
    return KeyFigure.of(figure.amount, figure.previous_amount)


class DashboardService:
    """Read-only dashboard service; never mutates state."""

    def __init__(self, db: Session, current_user: User | None = None) -> None:
        self.db = db
        self.current_user = current_user
        self.reader = ReportReader(db)

    def get_dashboard(
        self, period: ReportPeriod, currency: str, *, financials: bool = False
    ) -> DashboardResponse:
        """``financials`` only for those who may view the financial reports."""
        today = reporting_date()
        receivables, collected = self._balances(SALES, period, currency, today)
        payables, bills_paid = self._balances(PURCHASES, period, currency, today)
        return DashboardResponse(
            period=period,
            currency=currency,
            as_of=today,
            financials=self._financials(period, currency) if financials else None,
            receivables=receivables,
            payables=payables,
            collection_performance=collected,
            bills_paid=bills_paid,
            attention=self._attention(currency, today),
        )

    def _financials(self, period: ReportPeriod, currency: str) -> DashboardFinancials:
        statements = StatementsService(self.db, self.current_user)
        income = statements.get_overview(period, currency)
        revenue, expenses = income.total_revenue, income.total_expenses
        return DashboardFinancials(
            revenue=_key_figure(revenue),
            expenses=_key_figure(expenses),
            net_profit=_key_figure(income.net_profit),
            net_margin=income.profit_margin,
            cash_balance=_key_figure(statements.closing_cash(period, currency)),
            revenue_achieved=Performance.of(revenue.amount, revenue.previous_amount),
            expense_utilisation=Performance.of(expenses.amount, revenue.amount),
        )

    def _balances(
        self, book: Book, period: ReportPeriod, currency: str, today: date
    ) -> tuple[OpenBalance, Performance]:
        """What is owed today, and how much of the period's documents is paid."""
        reader = BookReader(self.db, book, currency)
        now = reader.balances(today, today)
        before = None
        if period.compare_window:
            until = period.compare_window[1]
            before = reader.balances(until, as_of(until)).outstanding
        start, end = period.window
        of_period = reader.balances(end, today, start)
        return (
            OpenBalance.of(
                now.outstanding,
                before,
                overdue=now.overdue,
                open_count=now.open_count,
            ),
            Performance.of(of_period.settled, of_period.billed),
        )

    def _attention(self, currency: str, today: date) -> NeedsAttention:
        soon = today + timedelta(days=DUE_SOON_DAYS)

        def invoices(
            *statuses: InvoiceStatus, due: date | None = None
        ) -> AttentionItem:
            filters = InvoiceFilterParams(
                statuses=list(statuses), currency=currency, due_date_to=due
            )
            return self._item(apply_invoice_filters, filters, Invoice.balance_due, due)

        def bills(*statuses: ExpenseStatus, due: date | None = None) -> AttentionItem:
            filters = ExpenseFilterParams(
                statuses=list(statuses), currency=currency, due_date_to=due
            )
            return self._item(apply_expense_filters, filters, Expense.balance_due, due)

        return NeedsAttention(
            overdue_invoices=invoices(InvoiceStatus.OVERDUE),
            overdue_bills=bills(ExpenseStatus.OVERDUE),
            orders_awaiting_action=self._item(
                apply_purchase_order_filters,
                PurchaseOrderFilterParams(statuses=AWAITING_ACTION, currency=currency),
                PurchaseOrder.total,
            ),
            # Open and not overdue, so due today at the earliest.
            invoices_due_soon=invoices(
                InvoiceStatus.SENT, InvoiceStatus.PARTIAL, due=soon
            ),
            bills_due_soon=bills(
                ExpenseStatus.PENDING, ExpenseStatus.PARTIAL, due=soon
            ),
        )

    def _item(
        self,
        apply: Callable[[Any, Any], Any],
        filters: DocumentFilterParams,
        amount: Any,
        due: date | None = None,
    ) -> AttentionItem:
        """Counted through the list's own filter, so the two always agree."""
        count, value = self.reader.one(
            apply(select(func.count(), total(amount)), filters)
        )
        return AttentionItem(
            count=count,
            amount=value,
            statuses=filters.wanted_statuses,
            due_date_to=due,
        )
