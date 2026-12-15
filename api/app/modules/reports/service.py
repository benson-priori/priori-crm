"""Reports service: shapes what ``books.py`` and ``queries.py`` read.

Read-only: never flushes or commits.
"""

import logging
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.common.exceptions import NotFoundException
from app.common.fx import tax_currency_rate
from app.common.pagination import (
    PaginatedResponse,
    PaginationMetadata,
    PaginationParams,
)
from app.common.report_periods import Granularity, build_buckets, report_granularity
from app.common.reporting_time import reporting_date
from app.constants.enums import TAX_CURRENCY, Currency, TaxType
from app.modules.expenses.models import Expense
from app.modules.reports.books import (
    PURCHASES,
    SALES,
    ZERO,
    Book,
    BookReader,
    PartyTotals,
    ReportReader,
)
from app.modules.reports.queries import ReportsRepository
from app.modules.reports.schemas import (
    AgedPayableDetailRow,
    AgedPayableRow,
    AgedPayablesDetailResponse,
    AgedPayablesSummaryResponse,
    AgedReceivableDetailRow,
    AgedReceivableRow,
    AgedReceivablesDetailResponse,
    AgedReceivablesSummaryResponse,
    AgingBuckets,
    BilledBucket,
    PurchaseOrderEntry,
    PurchasesByCategory,
    PurchasesByVendor,
    PurchasesLedgerEntry,
    PurchasesReportSummaryResponse,
    PurchasesStatusCounts,
    PurchasesSummaryMetrics,
    SalesByCustomer,
    SalesByItem,
    SalesLedgerEntry,
    SalesReportSummaryResponse,
    SalesStatusCounts,
    SalesSummaryMetrics,
    TaxByTypeRow,
    TaxConversion,
    TaxReportResponse,
    TaxSummaryMetrics,
    TaxTransaction,
)
from app.modules.statements.schemas import ReportPeriod

logger = logging.getLogger(__name__)

_ZERO = ZERO
_TAX_LIMITATIONS = [
    "No eTIMS or customs-record matching is performed.",
    "Expense VAT is not evidence-qualified for input-tax eligibility.",
    (
        "Credit/debit notes, reverse VAT, withholding VAT, and "
        "apportionment are not reconciled."
    ),
]


def as_of(end: date) -> date:
    """The day balances are worked out on: the period end, never after today."""
    return min(end, reporting_date())


def total_of(amounts: Any) -> Decimal:
    return sum(amounts, ZERO)


def bucketed(
    start: date, end: date, *series: list[Any]
) -> tuple[Granularity, list[tuple[date, date, list[Decimal]]]]:
    """``(day, amount)`` series summed into the weeks or months of a chart."""
    granularity = report_granularity(start, end)
    windows = build_buckets(start, end, granularity)
    starts = [first for first, _ in windows]
    sums = [[ZERO] * len(series) for _ in windows]
    for index, rows in enumerate(series):
        for day, amount in rows:
            sums[bisect_right(starts, day) - 1][index] += amount
    return granularity, [
        (*window, amounts) for window, amounts in zip(windows, sums, strict=True)
    ]


def page_of[Item: BaseModel](
    reader: ReportReader,
    statement: Select,
    params: PaginationParams,
    shape: Callable[[Any], Item],
) -> PaginatedResponse[Item]:
    """One page of ``statement``, each row through ``shape``."""
    total = reader.count(statement) if params.with_total else None
    rows = reader.rows(statement.offset(params.offset).limit(params.fetch_limit))
    return PaginatedResponse.create_from_window(
        [shape(row) for row in rows], params, total=total
    )


class ReportsService:
    """Read-only reporting service, never mutates state."""

    def __init__(self, db: Session, current_user=None) -> None:
        self.db = db
        self.current_user = current_user
        self.repo = ReportsRepository(db)

    def _book(
        self, book: Book, currency: Currency, party_id: UUID | None = None
    ) -> BookReader:
        return BookReader(self.db, book, currency, party_id)

    def party_name(self, book: Book, party_id: UUID | None) -> str | None:
        """The customer or vendor a report is limited to, if any."""
        if party_id is None:
            return None
        name = self.db.scalar(select(book.party_name).where(book.party.id == party_id))
        if name is None:
            raise NotFoundException(f"{book.party.__name__} not found")
        return name

    @staticmethod
    def _chart(
        book: BookReader, start: date, end: date
    ) -> tuple[Granularity, list[BilledBucket]]:
        granularity, buckets = bucketed(
            start, end, book.billed_by_day(start, end), book.paid_by_day(start, end)
        )
        return granularity, [
            BilledBucket(bucket_start=first, bucket_end=last, billed=billed, paid=paid)
            for first, last, (billed, paid) in buckets
        ]

    # Sales

    def get_sales_summary(
        self,
        period: ReportPeriod,
        currency: Currency,
        *,
        customer_id: UUID | None = None,
    ) -> SalesReportSummaryResponse:
        """Totals, with every customer and item behind them."""
        book = self._book(SALES, currency, customer_id)
        start, end = period.window
        customers = book.parties(start, end, as_of(end))
        metrics = self._sales_metrics(book, start, end, customers)
        comparison = None
        if period.compare_window:
            before, until = period.compare_window
            comparison = self._sales_metrics(
                book, before, until, book.parties(before, until, as_of(until))
            )
        granularity, buckets = self._chart(book, start, end)
        return SalesReportSummaryResponse(
            period=period,
            currency=currency,
            metrics=metrics,
            comparison=comparison,
            changes=metrics.changes_from(comparison),
            customers=[
                SalesByCustomer(
                    customer_id=row.id,
                    customer_name=row.name,
                    invoice_count=row.document_count,
                    net_revenue=row.net,
                    invoiced=row.billed,
                    collected=row.paid,
                    outstanding=row.outstanding,
                    overdue=row.overdue,
                    credit=row.credit,
                )
                for row in customers
            ],
            items=[
                SalesByItem(item=item, invoice_count=count, net_revenue=net)
                for item, count, net in book.net_by_item(start, end)
            ],
            granularity=granularity,
            buckets=buckets,
        )

    @staticmethod
    def _sales_metrics(
        book: BookReader, start: date, end: date, customers: list[PartyTotals]
    ) -> SalesSummaryMetrics:
        invoices = book.document_totals(start, end)
        return SalesSummaryMetrics(
            subtotal=invoices.subtotal,
            discount_total=invoices.subtotal - invoices.net,
            net_revenue=invoices.net,
            tax_collected=invoices.tax,
            total_invoiced=invoices.total,
            invoice_count=invoices.count,
            collected=total_of(row.paid for row in customers),
            payment_count=sum(row.payment_count for row in customers),
            outstanding_balance=total_of(row.outstanding for row in customers),
            overdue_balance=total_of(row.overdue for row in customers),
            overdue_count=sum(row.overdue_count for row in customers),
            customer_credit=total_of(row.credit for row in customers),
        )

    def sales_ledger(
        self,
        period: ReportPeriod,
        currency: Currency,
        *,
        customer_id: UUID | None = None,
        search: str | None = None,
        status: str | None = None,
    ) -> Select:
        """The invoices of the period, as they stood at its end."""
        start, end = period.window
        return self._book(SALES, currency, customer_id).documents(
            start, end, as_of(end), search=search, status=status
        )

    def list_sales_ledger(
        self,
        period: ReportPeriod,
        currency: Currency,
        params: PaginationParams,
        **filters: Any,
    ) -> PaginatedResponse[SalesLedgerEntry]:
        def entry(row: Any) -> SalesLedgerEntry:
            return SalesLedgerEntry(
                id=row.id,
                customer_id=row.party_id,
                customer_name=row.party_name,
                reference=row.reference,
                number=row.number,
                date=row.date,
                due_date=row.due_date,
                status=row.status,
                currency=currency,
                subtotal=row.subtotal,
                discount=row.subtotal - row.net,
                net_revenue=row.net,
                tax=row.tax,
                amount=row.total,
                amount_paid=row.paid,
                balance_due=row.balance,
            )

        statement = self.sales_ledger(period, currency, **filters)
        return page_of(self.repo, statement, params, entry)

    def get_sales_status_counts(
        self, period: ReportPeriod, currency: Currency, **filters: Any
    ) -> SalesStatusCounts:
        counts = self.repo.status_counts(self.sales_ledger(period, currency, **filters))
        return SalesStatusCounts(all=sum(counts.values()), **counts)

    # Purchases

    def get_purchases_summary(
        self,
        period: ReportPeriod,
        currency: Currency,
        *,
        vendor_id: UUID | None = None,
    ) -> PurchasesReportSummaryResponse:
        """Totals, with every vendor and category behind them."""
        book = self._book(PURCHASES, currency, vendor_id)
        start, end = period.window
        vendors = book.parties(start, end, as_of(end))
        metrics = self._purchases_metrics(book, start, end, vendors, vendor_id)
        comparison = None
        if period.compare_window:
            before, until = period.compare_window
            comparison = self._purchases_metrics(
                book,
                before,
                until,
                book.parties(before, until, as_of(until)),
                vendor_id,
            )
        granularity, buckets = self._chart(book, start, end)
        return PurchasesReportSummaryResponse(
            period=period,
            currency=currency,
            metrics=metrics,
            comparison=comparison,
            changes=metrics.changes_from(comparison),
            vendors=[
                PurchasesByVendor(
                    vendor_id=row.id,
                    vendor_name=row.name,
                    expense_count=row.document_count,
                    actual_spend=row.net,
                    billed=row.billed,
                    paid=row.paid,
                    outstanding=row.outstanding,
                    overdue=row.overdue,
                    credit=row.credit,
                )
                for row in vendors
            ],
            categories=[
                PurchasesByCategory(
                    category=category, expense_count=count, net=net, total=total
                )
                for category, count, net, total in book.totals_by(
                    Expense.category, start, end
                )
            ],
            granularity=granularity,
            buckets=buckets,
        )

    def _purchases_metrics(
        self,
        book: BookReader,
        start: date,
        end: date,
        vendors: list[PartyTotals],
        vendor_id: UUID | None,
    ) -> PurchasesSummaryMetrics:
        expenses = book.document_totals(start, end)
        orders, ordered, billed, not_yet_billed = self.repo.purchase_order_totals(
            self.repo.purchase_orders(start, end, book.currency, vendor_id=vendor_id)
        )
        return PurchasesSummaryMetrics(
            total_expenses=expenses.total,
            actual_spend=expenses.net,
            input_vat_estimate=expenses.tax,
            expense_count=expenses.count,
            paid=total_of(row.paid for row in vendors),
            payment_count=sum(row.payment_count for row in vendors),
            outstanding_payables=total_of(row.outstanding for row in vendors),
            overdue_payables=total_of(row.overdue for row in vendors),
            overdue_count=sum(row.overdue_count for row in vendors),
            vendor_credit=total_of(row.credit for row in vendors),
            po_count=orders,
            po_ordered=ordered,
            po_billed=billed,
            po_not_yet_billed=not_yet_billed,
        )

    def purchases_ledger(
        self,
        period: ReportPeriod,
        currency: Currency,
        *,
        vendor_id: UUID | None = None,
        search: str | None = None,
        status: str | None = None,
    ) -> Select:
        """The expenses of the period, as they stood at its end."""
        start, end = period.window
        return self._book(PURCHASES, currency, vendor_id).documents(
            start, end, as_of(end), search=search, status=status
        )

    def list_purchases_ledger(
        self,
        period: ReportPeriod,
        currency: Currency,
        params: PaginationParams,
        **filters: Any,
    ) -> PaginatedResponse[PurchasesLedgerEntry]:
        def entry(row: Any) -> PurchasesLedgerEntry:
            return PurchasesLedgerEntry(
                id=row.id,
                vendor_id=row.party_id,
                vendor_name=row.party_name,
                reference=row.reference,
                number=row.number,
                vendor_reference=row.vendor_reference,
                po_reference=row.po_reference,
                category=row.category,
                date=row.date,
                due_date=row.due_date,
                status=row.status,
                currency=currency,
                net=row.net,
                tax=row.tax,
                amount=row.total,
                amount_paid=row.paid,
                balance_due=row.balance,
            )

        statement = self.purchases_ledger(period, currency, **filters)
        return page_of(self.repo, statement, params, entry)

    def get_purchases_status_counts(
        self, period: ReportPeriod, currency: Currency, **filters: Any
    ) -> PurchasesStatusCounts:
        ledger = self.purchases_ledger(period, currency, **filters)
        counts = self.repo.status_counts(ledger)
        return PurchasesStatusCounts(all=sum(counts.values()), **counts)

    def list_purchase_orders(
        self,
        period: ReportPeriod,
        currency: Currency,
        params: PaginationParams,
        *,
        vendor_id: UUID | None = None,
        search: str | None = None,
    ) -> PaginatedResponse[PurchaseOrderEntry]:
        """The orders placed in the period: commitments, not spend."""

        def entry(row: Any) -> PurchaseOrderEntry:
            return PurchaseOrderEntry(
                id=row.id,
                vendor_id=row.party_id,
                vendor_name=row.party_name,
                reference=row.reference,
                number=row.number,
                date=row.date,
                status=row.status,
                currency=currency,
                ordered=row.ordered,
                billed=row.billed,
                not_yet_billed=row.not_yet_billed,
            )

        statement = self.repo.purchase_orders(
            *period.window, currency, vendor_id=vendor_id, search=search
        )
        return page_of(self.repo, statement, params, entry)

    # Tax Report

    def get_tax_report(
        self, period: ReportPeriod, currency: Currency
    ) -> TaxReportResponse:
        """VAT on sales less VAT on expenses, in one currency.

        In shillings it covers every document, converting the foreign ones;
        in another currency, only the documents in it.
        """
        metrics, sales, purchases = self._tax_position(*period.window, currency)
        comparison = None
        if period.compare_window:
            comparison, *_ = self._tax_position(*period.compare_window, currency)
        conversion = TaxConversion()
        if currency == TAX_CURRENCY:
            rows = self.repo.tax_conversions(*period.window)
            conversion = TaxConversion(
                currencies=[row[0] for row in rows],
                converted_document_count=sum(row[1] for row in rows),
                estimated_document_count=sum(row[2] for row in rows),
                settings_rates={row[0]: tax_currency_rate(row[0]) for row in rows},
            )
        return TaxReportResponse(
            period=period,
            currency=currency,
            metrics=metrics,
            comparison=comparison,
            changes=metrics.changes_from(comparison),
            limitations=_TAX_LIMITATIONS,
            conversion=conversion,
            sales_by_tax_type=sales,
            purchases_by_tax_type=purchases,
        )

    def _tax_position(
        self, start: date, end: date, currency: Currency
    ) -> tuple[TaxSummaryMetrics, list[TaxByTypeRow], list[TaxByTypeRow]]:
        sales, purchases = (
            [
                TaxByTypeRow(
                    tax_type=row.tax_type,
                    tax_rate=row.tax_rate,
                    taxable_value=row.base,
                    tax_amount=row.tax,
                    document_count=row.documents,
                )
                for row in self.repo.tax_by_type(book, start, end, currency)
            ]
            for book in (SALES, PURCHASES)
        )

        def standard_rated(rows: list[TaxByTypeRow]) -> Decimal:
            return total_of(
                row.taxable_value for row in rows if row.tax_type == TaxType.VAT_16
            )

        output_vat = total_of(row.tax_amount for row in sales)
        input_vat = total_of(row.tax_amount for row in purchases)
        metrics = TaxSummaryMetrics(
            taxable_sales=standard_rated(sales),
            vat_collected=output_vat,
            taxable_purchases=standard_rated(purchases),
            input_vat_estimate=input_vat,
            net_vat_estimate=output_vat - input_vat,
        )
        return metrics, sales, purchases

    def list_tax_transactions(
        self,
        period: ReportPeriod,
        currency: Currency,
        params: PaginationParams,
        *,
        source: Literal["invoice", "expense"] | None = None,
        estimated_only: bool = False,
    ) -> PaginatedResponse[TaxTransaction]:
        """The documents behind the report, one row each."""

        def entry(row: Any) -> TaxTransaction:
            return TaxTransaction(
                document_id=row.document_id,
                document_type=row.source_type,
                reference=row.reference,
                number=row.number,
                date=row.date,
                party_name=row.party_name,
                vendor_reference=row.party_reference,
                net=row.net,
                standard_rated=row.standard_rated,
                tax_amount=row.tax,
                original_currency=row.currency,
                exchange_rate=row.exchange_rate,
                rate_estimated=row.rate_estimated,
            )

        statement = self.repo.tax_transactions(
            *period.window, currency, source=source, estimated_only=estimated_only
        )
        return page_of(self.repo, statement, params, entry)

    # Aged Receivables

    def get_aged_receivables(
        self, currency: str, as_of_date: date
    ) -> AgedReceivablesSummaryResponse:
        """Pivot flat query rows into per-customer aging grid."""
        flat_rows = self.repo.aged_receivables_summary(currency, as_of_date)

        # Pivot by stable identity; duplicate display names without separate rows
        pivot: dict[UUID, dict[str, Decimal]] = defaultdict(
            lambda: defaultdict(lambda: _ZERO)
        )
        names: dict[UUID, str] = {}
        for row in flat_rows:
            customer_id = row.customer_id
            names[customer_id] = row.customer_name
            pivot[customer_id][row.bucket] += Decimal(str(row.amount))

        totals_d: dict[str, Decimal] = defaultdict(lambda: _ZERO)
        customers: list[AgedReceivableRow] = []

        ordered_ids = sorted(
            pivot, key=lambda value: (names[value].casefold(), str(value))
        )
        for customer_id in ordered_ids:
            buckets = pivot[customer_id]
            cur = buckets.get("current", _ZERO)
            b130 = buckets.get("1_30", _ZERO)
            b3160 = buckets.get("31_60", _ZERO)
            b6190 = buckets.get("61_90", _ZERO)
            b90p = buckets.get("90_plus", _ZERO)
            row_total = cur + b130 + b3160 + b6190 + b90p
            customers.append(
                AgedReceivableRow(
                    customer_id=customer_id,
                    customer_name=names[customer_id],
                    current=cur,
                    days_1_30=b130,
                    days_31_60=b3160,
                    days_61_90=b6190,
                    days_90_plus=b90p,
                    total=row_total,
                )
            )
            for k, v in [
                ("current", cur),
                ("1_30", b130),
                ("31_60", b3160),
                ("61_90", b6190),
                ("90_plus", b90p),
            ]:
                totals_d[k] += v

        return AgedReceivablesSummaryResponse(
            currency=currency,
            as_of_date=as_of_date,
            totals=AgingBuckets.from_bucket_dict(dict(totals_d)),
            customers=customers,
        )

    def list_aged_receivables_detail(
        self, currency: str, as_of_date: date, params: PaginationParams
    ) -> AgedReceivablesDetailResponse:
        """Paginated invoice-level aged AR rows."""
        rows = self.repo.aged_receivables_detail(
            currency, as_of_date, offset=params.offset, limit=params.fetch_limit
        )
        has_next = len(rows) > params.per_page
        items_raw = rows[: params.per_page]
        items = [
            AgedReceivableDetailRow(
                id=r.id,
                customer_name=r.customer_name,
                reference=r.reference,
                number=r.number,
                transaction_date=r.transaction_date,
                due_date=r.due_date,
                status=r.status,
                total_due=Decimal(str(r.total_due)),
                amount_paid=Decimal(str(r.amount_paid)),
                balance_due=Decimal(str(r.balance_due)),
                bucket=r.bucket,
                days_overdue=int(r.days_overdue),
            )
            for r in items_raw
        ]
        metadata = PaginationMetadata(
            page=params.page,
            per_page=params.per_page,
            total=None,
            total_pages=None,
            has_next=has_next,
            has_prev=params.page > 1,
        )
        return AgedReceivablesDetailResponse(
            currency=currency,
            as_of_date=as_of_date,
            items=items,
            metadata=metadata,
        )

    # Aged Payables

    def get_aged_payables(
        self, currency: str, as_of_date: date
    ) -> AgedPayablesSummaryResponse:
        """Pivot flat query rows into per-vendor aging grid."""
        flat_rows = self.repo.aged_payables_summary(currency, as_of_date)

        # Pivot by stable vendor identity (avoid duplicate rows from name changes)
        pivot: dict[UUID, dict[str, Decimal]] = defaultdict(
            lambda: defaultdict(lambda: _ZERO)
        )
        names: dict[UUID, str] = {}
        for row in flat_rows:
            vendor_id = row.vendor_id
            names[vendor_id] = row.vendor_name
            pivot[vendor_id][row.bucket] += Decimal(str(row.amount))

        totals_d: dict[str, Decimal] = defaultdict(lambda: _ZERO)
        vendors: list[AgedPayableRow] = []

        ordered_ids = sorted(
            pivot, key=lambda value: (names[value].casefold(), str(value))
        )
        for vendor_id in ordered_ids:
            buckets = pivot[vendor_id]
            cur = buckets.get("current", _ZERO)
            b130 = buckets.get("1_30", _ZERO)
            b3160 = buckets.get("31_60", _ZERO)
            b6190 = buckets.get("61_90", _ZERO)
            b90p = buckets.get("90_plus", _ZERO)
            row_total = cur + b130 + b3160 + b6190 + b90p
            vendors.append(
                AgedPayableRow(
                    vendor_id=vendor_id,
                    vendor_name=names[vendor_id],
                    current=cur,
                    days_1_30=b130,
                    days_31_60=b3160,
                    days_61_90=b6190,
                    days_90_plus=b90p,
                    total=row_total,
                )
            )
            for k, v in [
                ("current", cur),
                ("1_30", b130),
                ("31_60", b3160),
                ("61_90", b6190),
                ("90_plus", b90p),
            ]:
                totals_d[k] += v

        return AgedPayablesSummaryResponse(
            currency=currency,
            as_of_date=as_of_date,
            totals=AgingBuckets.from_bucket_dict(dict(totals_d)),
            vendors=vendors,
        )

    def list_aged_payables_detail(
        self, currency: str, as_of_date: date, params: PaginationParams
    ) -> AgedPayablesDetailResponse:
        """Paginated expense aged AP rows."""
        rows = self.repo.aged_payables_detail(
            currency, as_of_date, offset=params.offset, limit=params.fetch_limit
        )
        has_next = len(rows) > params.per_page
        items_raw = rows[: params.per_page]
        items = [
            AgedPayableDetailRow(
                source_id=r.source_id,
                source_type=r.source_type,
                vendor_name=r.vendor_name,
                reference=r.reference,
                number=r.number,
                entry_date=r.entry_date,
                due_date=r.due_date,
                status=r.status,
                total_due=Decimal(str(r.total_due)),
                amount_paid=Decimal(str(r.amount_paid)),
                balance_due=Decimal(str(r.balance_due)),
                bucket=r.bucket,
                days_overdue=int(r.days_overdue),
            )
            for r in items_raw
        ]
        metadata = PaginationMetadata(
            page=params.page,
            per_page=params.per_page,
            total=None,
            total_pages=None,
            has_next=has_next,
            has_prev=params.page > 1,
        )
        return AgedPayablesDetailResponse(
            currency=currency,
            as_of_date=as_of_date,
            items=items,
            metadata=metadata,
        )
