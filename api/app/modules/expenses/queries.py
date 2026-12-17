"""Expense read-side query objects.

Decomposes the read-heavy concerns out of ExpenseService:

- ``apply_expense_filters``       — single source of truth for expense
  filtering, including the CANCELED-visibility rule, shared by
  the list view and the export so they can never drift.
- ``ExpenseStatisticsRepository`` — the status counts, the totals and the
  dashboard statistics SQL.
- ``VendorPaymentQuery``          — the vendor payments and their totals.
- ``ExpenseExportQuery``          — batch loading of full ORM rows for the
  Excel export.

ExpenseService keeps thin delegating methods, so routers and existing
callers are unaffected.
"""

import logging
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, case, func, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import (
    Session,
    contains_eager,
    joinedload,
    lazyload,
    selectinload,
)

from app.common.exceptions import DatabaseException
from app.common.pagination import PaginatedResponse, PaginationParams
from app.common.reporting_time import reporting_date
from app.common.search import build_search_clause
from app.common.voiding import PaymentState
from app.constants.enums import ExpenseStatus
from app.modules.expenses.models import Expense, ExpensePayment
from app.modules.expenses.schemas import (
    ExpenseFilterParams,
    ExpensePaymentResponse,
    ExpenseSpending,
    ExpenseStatusCounts,
    ExpenseTotals,
    VendorPayment,
    VendorPaymentFilterParams,
)
from app.modules.invoices.schemas import PaymentTotal

logger = logging.getLogger(__name__)


def apply_expense_filters(query, filters: ExpenseFilterParams | None):
    """Single source of truth for expense filtering.

    Shared by list_expenses and ExpenseExportQuery so the Excel export can
    never drift from the list view. Owns the visibility rule too:
    CANCELED is hidden unless explicitly requested via the status
    filter, on the filtered AND unfiltered paths. Callers must have
    joined Vendor.
    """
    if filters and filters.wanted_statuses:
        status, _balance = Expense.as_of_columns(filters.as_of)
        query = query.filter(status.in_(filters.wanted_statuses))
    else:
        query = query.filter(Expense.is_posted)
    return _narrowed(query, filters)


def _narrowed(query, filters: ExpenseFilterParams | None):
    """Every filter but the status, which the counts group by instead."""
    from app.modules.vendors.models import Vendor

    if not filters:
        return query

    if filters.currency:
        query = query.filter(Expense.currency == filters.currency)
    if filters.vendor_id:
        query = query.filter(Expense.vendor_id == filters.vendor_id)
    if filters.category:
        query = query.filter(Expense.category == filters.category)
    if filters.purchase_order_id:
        query = query.filter(Expense.purchase_order_id == filters.purchase_order_id)
    if filters.date_from:
        query = query.filter(Expense.expense_date >= filters.date_from)
    if filters.date_to:
        query = query.filter(Expense.expense_date <= filters.date_to)
    if filters.due_date_from:
        query = query.filter(Expense.due_date >= filters.due_date_from)
    if filters.due_date_to:
        query = query.filter(Expense.due_date <= filters.due_date_to)
    if filters.is_recurring is not None:
        query = query.filter(Expense.is_recurring == filters.is_recurring)
    if filters.search:
        search_clause = build_search_clause(
            filters.search,
            Expense.expense_number,
            Expense.expense_reference,
            Expense.description,
            Expense.vendor_reference,
            Vendor.vendor_name,
        )
        if search_clause is not None:
            query = query.filter(search_clause)
    return query


class ExpenseStatisticsRepository:
    """Read-side aggregates for expenses.

    Owns the status-count and dashboard-statistics SQL previously embedded
    in ExpenseService. Read-only: never flushes or commits.
    """

    def __init__(self, db: Session) -> None:
        self._db = db

    def _listed(self, filters: ExpenseFilterParams | None, *columns: Any):
        """``columns`` of the expenses the list shows, by currency."""
        query = (
            self._db.query(Expense.currency, *columns)
            .select_from(Expense)
            .join(Expense.vendor)
        )
        query = apply_expense_filters(query, filters)
        return query.group_by(Expense.currency).order_by(Expense.currency)

    def totals(self, filters: ExpenseFilterParams | None = None) -> list[ExpenseTotals]:
        """What is unpaid, overdue and in credit, per currency.

        Credit on one expense never hides what is owed on another.
        """
        status, balance = Expense.as_of_columns(filters.as_of if filters else None)
        owed = and_(Expense.is_posted, balance > 0)
        overdue = status == ExpenseStatus.OVERDUE
        credit = and_(Expense.is_posted, balance < 0)

        def amount(column, condition):
            return func.coalesce(func.sum(column).filter(condition), Decimal("0.00"))

        try:
            return [
                ExpenseTotals(**row._asdict())
                for row in self._listed(
                    filters,
                    amount(balance, owed).label("outstanding"),
                    func.count().filter(owed).label("outstanding_count"),
                    amount(balance, overdue).label("overdue"),
                    func.count().filter(overdue).label("overdue_count"),
                    amount(-balance, credit).label("credit"),
                )
            ]
        except SQLAlchemyError as exc:
            logger.exception("Database error totalling expenses")
            raise DatabaseException("Failed to total the expenses") from exc

    def spending(
        self, filters: ExpenseFilterParams | None = None
    ) -> list[ExpenseSpending]:
        """What the expenses come to and what is paid of it, per currency."""
        _status, balance = Expense.as_of_columns(filters.as_of if filters else None)
        try:
            return [
                ExpenseSpending(**row._asdict())
                for row in self._listed(
                    filters,
                    func.sum(Expense.total_due).label("total"),
                    func.sum(Expense.total_due - Expense.tax_total).label("net"),
                    func.sum(Expense.total_due - balance).label("paid"),
                    func.count().label("count"),
                )
            ]
        except SQLAlchemyError as exc:
            logger.exception("Database error adding up expenses")
            raise DatabaseException("Failed to add up the expenses") from exc

    def status_counts(
        self, filters: ExpenseFilterParams | None = None
    ) -> ExpenseStatusCounts:
        """Counts for the filter-tab bar, by the status the list filters on.

        Every expense falls in exactly one bucket. Cancelled ones are counted
        apart and left out of ``all``, as the unfiltered list leaves them out.
        """
        try:
            status, _balance = Expense.as_of_columns(filters.as_of if filters else None)
            # Grouped by label: repeating the expression would give it other
            # bind parameters, which PostgreSQL treats as another expression.
            query = self._db.query(
                status.label("shown_status"),
                func.count(Expense.id).label("cnt"),
            ).join(Expense.vendor)
            query = _narrowed(query, filters)
            counts: dict[str, int] = {
                row.shown_status: row.cnt for row in query.group_by("shown_status")
            }
            return ExpenseStatusCounts(
                all=sum(counts.values()) - counts.get(ExpenseStatus.CANCELED, 0),
                **counts,
            )

        except SQLAlchemyError as exc:
            logger.exception("Database error getting expense status counts")
            raise DatabaseException("Failed to get status counts") from exc

    def statistics(
        self,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict[str, Any]:
        """
        Aggregated expense statistics — all computation pushed to the DB.
        Defaults to the current calendar month when no range is supplied.
        """
        try:
            from datetime import timedelta

            today = reporting_date()

            if not date_from and not date_to:
                date_from = date(today.year, today.month, 1)
                date_to = (
                    date(today.year, 12, 31)
                    if today.month == 12
                    else date(today.year, today.month + 1, 1) - timedelta(days=1)
                )

            agg = (
                self._db.query(
                    func.count(Expense.id).label("total_expenses"),
                    func.coalesce(func.sum(Expense.total_due), Decimal("0")).label(
                        "total_amount"
                    ),
                    func.coalesce(func.sum(Expense.amount_paid), Decimal("0")).label(
                        "total_paid"
                    ),
                    func.coalesce(func.sum(Expense.balance_due), Decimal("0")).label(
                        "total_outstanding"
                    ),
                    func.count(
                        case(
                            (
                                Expense.status == ExpenseStatus.OVERDUE,
                                Expense.id,
                            )
                        )
                    ).label("overdue_count"),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    Expense.status == ExpenseStatus.OVERDUE,
                                    Expense.balance_due,
                                ),
                                else_=0,
                            )
                        ),
                        Decimal("0"),
                    ).label("overdue_amount"),
                    func.coalesce(
                        func.avg(
                            case(
                                (
                                    and_(
                                        Expense.status == ExpenseStatus.PAID,
                                        Expense.paid_at.isnot(None),
                                    ),
                                    func.extract(
                                        "epoch",
                                        Expense.paid_at
                                        - func.cast(
                                            Expense.expense_date,
                                            type_=Expense.paid_at.type,
                                        ),
                                    )
                                    / 86400,
                                )
                            )
                        ),
                        0,
                    ).label("avg_days_to_payment"),
                )
                .filter(
                    Expense.is_posted,
                    Expense.expense_date >= date_from if date_from else True,
                    Expense.expense_date <= date_to if date_to else True,
                )
                .one()
            )

            total = agg.total_expenses or 0
            avg_value = (
                Decimal(str(agg.total_amount)) / total if total > 0 else Decimal("0.00")
            )

            logger.debug(
                "Calculated expense statistics",
                extra={
                    "date_from": str(date_from),
                    "date_to": str(date_to),
                    "total": total,
                },
            )

            return {
                "total_expenses": total,
                "total_amount": Decimal(str(agg.total_amount)),
                "total_paid": Decimal(str(agg.total_paid)),
                "total_outstanding": Decimal(str(agg.total_outstanding)),
                "overdue_count": agg.overdue_count or 0,
                "overdue_amount": Decimal(str(agg.overdue_amount)),
                "average_expense_value": avg_value,
                "average_days_to_payment": round(
                    float(agg.avg_days_to_payment or 0), 1
                ),
                "date_from": date_from,
                "date_to": date_to,
            }

        except SQLAlchemyError as exc:
            logger.exception("Database error calculating expense statistics")
            raise DatabaseException("Failed to calculate statistics") from exc


class VendorPaymentQuery:
    """The payments made, on every expense or to one vendor."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def page(
        self, params: PaginationParams, filters: VendorPaymentFilterParams
    ) -> PaginatedResponse[VendorPayment]:
        """Newest first."""
        query = self._filtered(self._db.query(ExpensePayment), filters).options(
            contains_eager(ExpensePayment.expense).options(
                lazyload("*"), contains_eager(Expense.vendor).lazyload("*")
            )
        )
        total = query.count() if params.with_total else None
        payments = (
            query.order_by(
                ExpensePayment.payment_date.desc(),
                ExpensePayment.created_at.desc(),
                ExpensePayment.id,
            )
            .offset(params.offset)
            .limit(params.fetch_limit)
            .all()
        )
        items = [
            VendorPayment(
                **ExpensePaymentResponse.model_validate(payment).model_dump(),
                expense_reference=payment.expense.expense_reference,
                vendor_reference=payment.expense.vendor_reference,
                currency=payment.expense.currency,
                vendor_id=payment.expense.vendor_id,
                vendor_name=payment.expense.vendor.vendor_name,
            )
            for payment in payments
        ]
        return PaginatedResponse.create_from_window(
            rows=items, params=params, total=total
        )

    def totals(self, filters: VendorPaymentFilterParams) -> list[PaymentTotal]:
        """A total for each currency, never across them."""
        rows = self._filtered(
            self._db.query(
                Expense.currency,
                func.sum(ExpensePayment.amount),
                func.count(ExpensePayment.id),
            ).select_from(ExpensePayment),
            filters,
        )
        return [
            PaymentTotal(currency=currency, amount=amount, count=count)
            for currency, amount, count in rows.group_by(Expense.currency).order_by(
                Expense.currency
            )
        ]

    @staticmethod
    def _filtered(query, filters: VendorPaymentFilterParams):
        from app.modules.vendors.models import Vendor

        # A voided payment is shown even if its expense was cancelled after it.
        recorded = and_(Expense.is_posted, ExpensePayment.counts)
        conditions = [
            {
                PaymentState.RECORDED: recorded,
                PaymentState.VOIDED: ~ExpensePayment.counts,
                PaymentState.ALL: or_(recorded, ~ExpensePayment.counts),
            }[filters.state]
        ]
        if filters.vendor_id:
            conditions.append(Expense.vendor_id == filters.vendor_id)
        if filters.currency:
            conditions.append(Expense.currency == filters.currency)
        if filters.method:
            conditions.append(ExpensePayment.payment_method == filters.method)
        if filters.date_from:
            conditions.append(ExpensePayment.payment_date >= filters.date_from)
        if filters.date_to:
            conditions.append(ExpensePayment.payment_date <= filters.date_to)
        found = build_search_clause(
            filters.search or "",
            ExpensePayment.payment_number,
            ExpensePayment.reference,
            Expense.expense_reference,
            Expense.vendor_reference,
            Vendor.vendor_name,
        )
        if found is not None:
            conditions.append(found)
        return (
            query.join(ExpensePayment.expense).join(Expense.vendor).filter(*conditions)
        )


class ExpenseExportQuery:
    """Batch loader of full Expense rows for the Excel export."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def list(
        self,
        filters: ExpenseFilterParams | None = None,
        include_line_items: bool = False,
        limit: int | None = None,
    ) -> list[Expense]:
        """Return full Expense ORM rows for Excel export, batch-loaded.

        Vendor eager-joined for the display name; line items via
        ``selectinload`` only when requested. ``limit`` caps rows
        materialised in memory.
        """
        try:
            from app.modules.vendors.models import Vendor

            query = (
                self._db.query(Expense)
                .join(Vendor, Expense.vendor_id == Vendor.id)
                .options(
                    joinedload(Expense.vendor),
                    joinedload(Expense.purchase_order).lazyload("*"),
                    selectinload(Expense.payment_records),
                )
            )

            if include_line_items:
                query = query.options(selectinload(Expense.line_items))

            query = apply_expense_filters(query, filters)

            query = query.order_by(Expense.created_at.desc())
            if limit is not None:
                query = query.limit(limit)

            return query.all()

        except SQLAlchemyError as exc:
            logger.exception("Database error loading expenses for export")
            raise DatabaseException("Failed to load expenses for export") from exc
