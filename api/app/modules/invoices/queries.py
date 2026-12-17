"""Invoice read-side query objects.

Decomposes the read-heavy concerns out of the ~1,000-line InvoiceService:

- ``apply_invoice_filters``       — single source of truth for invoice
  filtering, shared by the list view and the export so they
  can never drift.
- ``InvoiceStatisticsRepository`` — the status-count and dashboard
  statistics SQL.
- ``PaymentQuery``                — the payments list and its totals.
- ``InvoiceExportQuery``          — batch loading of full ORM rows for the
  Excel export.

InvoiceService keeps thin delegating methods, so routers and existing
callers are unaffected.
"""

import logging
import uuid
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, case, func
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
from app.constants.enums import InvoiceStatus
from app.modules.invoices.models import Invoice, Payment
from app.modules.invoices.schemas import (
    CustomerPayment,
    InvoiceFilterParams,
    InvoiceStatusCounts,
    InvoiceTotals,
    PaymentFilterParams,
    PaymentResponse,
    PaymentTotal,
)

logger = logging.getLogger(__name__)


def apply_invoice_filters(query, filters: InvoiceFilterParams | None):
    """Single source of truth for invoice filtering.

    Shared by list_invoices and InvoiceExportQuery so the Excel export can
    never drift from the list view. Callers must have joined Customer.
    """
    from app.modules.customers.models import Customer

    if not filters:
        return query
    if filters.wanted_statuses:
        status, _balance = Invoice.as_of_columns(filters.as_of)
        query = query.filter(status.in_(filters.wanted_statuses))
    if filters.currency:
        query = query.filter(Invoice.currency == filters.currency)
    if filters.customer_id:
        query = query.filter(Invoice.customer_id == filters.customer_id)
    if filters.date_from:
        query = query.filter(Invoice.transaction_date >= filters.date_from)
    if filters.date_to:
        query = query.filter(Invoice.transaction_date <= filters.date_to)
    if filters.due_date_from:
        query = query.filter(Invoice.due_date >= filters.due_date_from)
    if filters.due_date_to:
        query = query.filter(Invoice.due_date <= filters.due_date_to)
    if filters.search:
        search_clause = build_search_clause(
            filters.search,
            Invoice.invoice_number,
            Invoice.invoice_reference,
            Customer.company_name,
            Customer.first_name,
            Customer.last_name,
        )
        if search_clause is not None:
            query = query.filter(search_clause)
    return query


class InvoiceStatisticsRepository:
    """Read-side aggregates for invoices.

    Owns the status-count and dashboard-statistics SQL previously embedded
    in InvoiceService. Read-only: never flushes or commits.
    """

    def __init__(self, db: Session) -> None:
        self._db = db

    @staticmethod
    def _narrowed(query, customer_id: uuid.UUID | None, currency: str | None):
        if customer_id:
            query = query.filter(Invoice.customer_id == customer_id)
        if currency:
            query = query.filter(Invoice.currency == currency)
        return query

    def totals(
        self, customer_id: uuid.UUID | None = None, currency: str | None = None
    ) -> list[InvoiceTotals]:
        """What is owed, overdue, in credit and still a draft, per currency.

        Credit on one invoice never hides what is owed on another.
        """
        owed = and_(Invoice.is_posted, Invoice.balance_due > 0)
        overdue = Invoice.status == InvoiceStatus.OVERDUE
        credit = and_(Invoice.is_posted, Invoice.balance_due < 0)
        draft = Invoice.status == InvoiceStatus.DRAFT

        def amount(column, condition):
            return func.coalesce(func.sum(column).filter(condition), Decimal("0.00"))

        try:
            query = self._db.query(
                Invoice.currency,
                amount(Invoice.balance_due, owed).label("outstanding"),
                func.count().filter(owed).label("outstanding_count"),
                amount(Invoice.balance_due, overdue).label("overdue"),
                func.count().filter(overdue).label("overdue_count"),
                amount(-Invoice.balance_due, credit).label("credit"),
                amount(Invoice.total_due, draft).label("draft"),
                func.count().filter(draft).label("draft_count"),
            )
            query = self._narrowed(query, customer_id, currency)
            return [
                InvoiceTotals(**row._asdict())
                for row in query.group_by(Invoice.currency).order_by(Invoice.currency)
            ]
        except SQLAlchemyError as e:
            logger.exception("Database error totalling invoices")
            raise DatabaseException("Failed to total the invoices") from e

    def status_counts(
        self,
        customer_id: uuid.UUID | None = None,
        as_of: date | None = None,
        currency: str | None = None,
    ) -> InvoiceStatusCounts:
        """Get counts of invoices by status.

        Every invoice falls in exactly one bucket, by the same derived status
        the list filters on, so the buckets add up to ``all`` and each tab's
        count matches its rows.
        """
        try:
            status, _balance = Invoice.as_of_columns(as_of)
            # Grouped by label: repeating the expression would give it other
            # bind parameters, which PostgreSQL treats as another expression.
            query = self._db.query(
                status.label("shown_status"),
                func.count(Invoice.id).label("cnt"),
            )
            query = self._narrowed(query, customer_id, currency)

            counts_dict: dict[str, int] = {
                row.shown_status: row.cnt for row in query.group_by("shown_status")
            }
            total = sum(counts_dict.values())

            return InvoiceStatusCounts(
                all=total,
                draft=counts_dict.get(InvoiceStatus.DRAFT, 0),
                sent=counts_dict.get(InvoiceStatus.SENT, 0),
                partial=counts_dict.get(InvoiceStatus.PARTIAL, 0),
                paid=counts_dict.get(InvoiceStatus.PAID, 0),
                overdue=counts_dict.get(InvoiceStatus.OVERDUE, 0),
                canceled=counts_dict.get(InvoiceStatus.CANCELED, 0),
            )

        except SQLAlchemyError as e:
            logger.exception("Database error getting status counts")
            raise DatabaseException("Failed to get status counts") from e

    def statistics(
        self,
        date_from: date | None = None,
        date_to: date | None = None,
    ) -> dict[str, Any]:
        """
        Get invoice statistics for dashboard using SQL aggregates.

        All computation is pushed to the database — no full table scan.
        Excludes canceled invoices.  Defaults to current calendar month.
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
                    func.count(Invoice.id).label("total_invoices"),
                    func.coalesce(func.sum(Invoice.total_due), Decimal("0")).label(
                        "total_invoiced"
                    ),
                    func.coalesce(func.sum(Invoice.amount_paid), Decimal("0")).label(
                        "total_paid"
                    ),
                    func.coalesce(func.sum(Invoice.balance_due), Decimal("0")).label(
                        "total_outstanding"
                    ),
                    func.coalesce(
                        func.avg(
                            case(
                                (
                                    and_(
                                        Invoice.status == InvoiceStatus.PAID,
                                        Invoice.paid_at.isnot(None),
                                    ),
                                    func.extract(
                                        "epoch",
                                        Invoice.paid_at
                                        - func.cast(
                                            Invoice.transaction_date,
                                            type_=Invoice.paid_at.type,
                                        ),
                                    )
                                    / 86400,
                                )
                            )
                        ),
                        0,
                    ).label("avg_days_to_payment"),
                    func.count(
                        case(
                            (
                                Invoice.status == InvoiceStatus.OVERDUE,
                                Invoice.id,
                            )
                        )
                    ).label("overdue_count"),
                    func.coalesce(
                        func.sum(
                            case(
                                (
                                    Invoice.status == InvoiceStatus.OVERDUE,
                                    Invoice.balance_due,
                                ),
                                else_=0,
                            )
                        ),
                        Decimal("0"),
                    ).label("overdue_amount"),
                )
                .filter(
                    Invoice.status != InvoiceStatus.CANCELED,
                    Invoice.transaction_date >= date_from if date_from else True,
                    Invoice.transaction_date <= date_to if date_to else True,
                )
                .one()
            )

            total = agg.total_invoices or 0
            avg_value = (
                (Decimal(str(agg.total_invoiced)) / total)
                if total > 0
                else Decimal("0.00")
            )

            logger.debug(
                "Calculated invoice statistics",
                extra={
                    "date_from": str(date_from),
                    "date_to": str(date_to),
                    "total": total,
                },
            )

            return {
                "total_invoices": total,
                "total_invoiced": Decimal(str(agg.total_invoiced)),
                "total_paid": Decimal(str(agg.total_paid)),
                "total_outstanding": Decimal(str(agg.total_outstanding)),
                "average_invoice_value": avg_value,
                "average_days_to_payment": round(
                    float(agg.avg_days_to_payment or 0), 1
                ),
                "overdue_count": agg.overdue_count or 0,
                "overdue_amount": Decimal(str(agg.overdue_amount)),
                "date_from": date_from,
                "date_to": date_to,
            }

        except SQLAlchemyError as e:
            logger.exception("Database error calculating invoice statistics")
            raise DatabaseException("Failed to calculate statistics") from e


class PaymentQuery:
    """The payments received, on every invoice or on one customer's."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def page(
        self, params: PaginationParams, filters: PaymentFilterParams
    ) -> PaginatedResponse[CustomerPayment]:
        """Newest first."""
        query = self._filtered(self._db.query(Payment), filters).options(
            contains_eager(Payment.invoice).options(
                lazyload("*"), contains_eager(Invoice.customer).lazyload("*")
            )
        )
        total = query.count() if params.with_total else None
        payments = (
            query.order_by(
                Payment.payment_date.desc(), Payment.created_at.desc(), Payment.id
            )
            .offset(params.offset)
            .limit(params.fetch_limit)
            .all()
        )
        items = [
            CustomerPayment(
                **PaymentResponse.model_validate(payment).model_dump(),
                invoice_id=payment.invoice_id,
                invoice_number=payment.invoice.invoice_number,
                invoice_reference=payment.invoice.invoice_reference,
                currency=payment.invoice.currency,
                customer_id=payment.invoice.customer_id,
                customer_name=payment.invoice.customer.display_name,
            )
            for payment in payments
        ]
        return PaginatedResponse.create_from_window(
            rows=items, params=params, total=total
        )

    def totals(self, filters: PaymentFilterParams) -> list[PaymentTotal]:
        """A total for each currency, never across them."""
        rows = self._filtered(
            self._db.query(
                Invoice.currency, func.sum(Payment.amount), func.count(Payment.id)
            ).select_from(Payment),
            filters,
        )
        return [
            PaymentTotal(currency=currency, amount=amount, count=count)
            for currency, amount, count in rows.group_by(Invoice.currency).order_by(
                Invoice.currency
            )
        ]

    @staticmethod
    def _filtered(query, filters: PaymentFilterParams):
        from app.modules.customers.models import Customer

        conditions = []
        if filters.state != PaymentState.ALL:
            counted = filters.state == PaymentState.RECORDED
            conditions.append(Payment.counts if counted else ~Payment.counts)
        if filters.customer_id:
            conditions.append(Invoice.customer_id == filters.customer_id)
        if filters.currency:
            conditions.append(Invoice.currency == filters.currency)
        if filters.method:
            conditions.append(Payment.payment_method == filters.method)
        if filters.date_from:
            conditions.append(Payment.payment_date >= filters.date_from)
        if filters.date_to:
            conditions.append(Payment.payment_date <= filters.date_to)
        found = build_search_clause(
            filters.search or "",
            Payment.payment_number,
            Payment.reference,
            Invoice.invoice_number,
            Invoice.invoice_reference,
            Customer.company_name,
            Customer.first_name,
            Customer.last_name,
        )
        if found is not None:
            conditions.append(found)
        return (
            query.join(Payment.invoice)
            .join(Customer, Invoice.customer_id == Customer.id)
            .filter(*conditions)
        )


class InvoiceExportQuery:
    """Batch loader of full Invoice rows for the Excel export."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def list(
        self,
        filters: InvoiceFilterParams | None = None,
        include_line_items: bool = False,
        limit: int | None = None,
    ) -> list[Invoice]:
        """Return full Invoice ORM rows for Excel export, batch-loaded.

        Customer is eager-joined for the display name and, when requested,
        line items are batch-loaded with ``selectinload`` (one extra query
        for the whole page, not one per row). ``limit`` caps the number of
        rows materialised in memory.
        """
        try:
            from app.modules.customers.models import Customer

            query = (
                self._db.query(Invoice)
                .join(Customer, Invoice.customer_id == Customer.id)
                .options(joinedload(Invoice.customer))
            )

            if include_line_items:
                query = query.options(selectinload(Invoice.line_items))

            query = apply_invoice_filters(query, filters)

            query = query.order_by(Invoice.created_at.desc())
            if limit is not None:
                query = query.limit(limit)

            return query.all()

        except SQLAlchemyError as e:
            logger.exception("Database error loading invoices for export")
            raise DatabaseException("Failed to load invoices for export") from e
