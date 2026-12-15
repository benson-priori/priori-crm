"""Read-side SQL for purchase orders, VAT and ageing.

Sales and purchases themselves are read through ``books.py``.

Purchase orders are commitments, never spend: they are listed beside the
expenses with what no expense bills yet.

VAT: output VAT comes from issued invoices and input VAT from recorded
expenses only. In shillings the report covers every document: one in another
currency is converted piece by piece, at its own exchange rate or else at the
organisation's rate, and then counts as estimated. In any other currency it
covers that currency's documents only and converts nothing.

Aged AR/AP: point-in-time (no date range). Every query receives one explicit
organization-local ``as_of_date`` bind; database/session timezones are irrelevant.

Read-only: this module never flushes or commits.
"""

import logging
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Date,
    Numeric,
    Select,
    and_,
    bindparam,
    case,
    cast,
    false,
    func,
    literal,
    select,
    union_all,
)
from sqlalchemy import Text as _TEXT
from sqlalchemy.exc import SQLAlchemyError

from app.common.exceptions import DatabaseException
from app.common.fx import tax_currency_rate
from app.common.search import build_search_clause
from app.constants.enums import (
    TAX_CURRENCY,
    Currency,
    PurchaseOrderStatus,
    TaxType,
)
from app.modules.customers.models import Customer
from app.modules.expenses.models import Expense
from app.modules.invoices.models import Invoice
from app.modules.purchase_orders.models import PurchaseOrder
from app.modules.reports.books import (
    PURCHASES,
    SALES,
    Book,
    ReportReader,
    customer_display_name,
    source_literal,
    total,
)
from app.modules.vendors.models import Vendor

logger = logging.getLogger(__name__)

#: VAT stored before the base of each line was: shown without a base or a rate.
UNRECONCILED = "unreconciled_historical"


def _invoice_outstanding_conds() -> list[Any]:
    return [
        Invoice.is_posted,
        Invoice.balance_due > 0,
    ]


def _expense_outstanding_conds() -> list[Any]:
    return [
        Expense.is_posted,
        Expense.balance_due > 0,
    ]


def _aged_invoice_conds(currency: str, cutoff: Any) -> list[Any]:
    """Outstanding invoices that existed on the requested aging date."""
    return [
        *_invoice_outstanding_conds(),
        Invoice.transaction_date <= cutoff,
        Invoice.currency == currency,
    ]


def _aged_expense_conds(currency: str, cutoff: Any) -> list[Any]:
    """Outstanding expenses that existed on the requested aging date."""
    return [
        *_expense_outstanding_conds(),
        Expense.expense_date <= cutoff,
        Expense.currency == currency,
    ]


def _as_of_date_bind(as_of_date: date):
    """Return a typed SQL bind for the one request-scoped accounting cutoff."""
    return bindparam("as_of_date", value=as_of_date, type_=Date())


def _line_tax_rate(tax_type_column: Any) -> Any:
    """Map a line tax classification to its explicit rate, when applicable."""
    return case(
        (tax_type_column == TaxType.VAT_16, Decimal("0.1600")),
        (tax_type_column == TaxType.PETROLEUM_VAT_13, Decimal("0.1300")),
        (tax_type_column == TaxType.PETROLEUM_VAT_8, Decimal("0.0800")),
        (tax_type_column == TaxType.VAT_8, Decimal("0.0800")),
        (tax_type_column == TaxType.VAT_0, Decimal("0.0000")),
        else_=None,
    )


def _document_tax_type(vat_rate_column: Any) -> Any:
    """Classify document-level VAT without mislabelling custom rates as no-tax."""
    return case(
        (vat_rate_column == Decimal("0.1600"), TaxType.VAT_16.value),
        (vat_rate_column == Decimal("0.0800"), TaxType.VAT_8.value),
        (vat_rate_column == Decimal("0.0000"), TaxType.VAT_0.value),
        else_="vat_custom",
    )


class ReportsRepository(ReportReader):
    """Read-side queries the books do not cover."""

    # Purchase orders

    def purchase_orders(
        self,
        start: date,
        end: date,
        currency: str,
        *,
        vendor_id: UUID | None = None,
        search: str | None = None,
    ) -> Select:
        """Orders placed in a period, newest first; not drafts or cancelled ones.

        Not yet billed is never negative: billing more than was ordered does
        not make up for another order.
        """
        order = PurchaseOrder
        conditions = [
            order.stored_status.not_in(
                [PurchaseOrderStatus.DRAFT, PurchaseOrderStatus.CANCELED]
            ),
            order.order_date.between(start, end),
            order.currency == currency,
        ]
        if vendor_id is not None:
            conditions.append(order.vendor_id == vendor_id)
        clause = build_search_clause(
            search or "", Vendor.vendor_name, order.po_reference, order.po_number
        )
        if clause is not None:
            conditions.append(clause)
        return (
            select(
                order.id.label("id"),
                order.po_reference.label("reference"),
                order.po_number.label("number"),
                order.order_date.label("date"),
                Vendor.id.label("party_id"),
                Vendor.vendor_name.label("party_name"),
                order.total.label("ordered"),
                order.billed_total.label("billed"),
                func.greatest(order.total - order.billed_total, 0).label(
                    "not_yet_billed"
                ),
                order.status.label("status"),
            )
            .join(Vendor, order.vendor_id == Vendor.id)
            .where(*conditions)
            .order_by(order.order_date.desc(), order.po_reference.desc(), order.id)
        )

    def purchase_order_totals(self, orders: Select) -> Any:
        """``(count, ordered, billed, not yet billed)`` of some orders."""
        rows = orders.order_by(None).subquery()
        return self.one(
            select(
                func.count(),
                total(rows.c.ordered),
                total(rows.c.billed),
                total(rows.c.not_yet_billed),
            ).select_from(rows)
        )

    # VAT

    def _tax_pieces(self, book: Book, start: date, end: date, currency: str) -> Any:
        """Each document's VAT by tax type, in the report's currency.

        A piece is a line, or the whole document when VAT is charged on it as
        a whole. ``base`` is the taxable value; VAT stored without one has a
        base of 0, and only its ``net`` says what it was charged on. A
        zero-rated document stays visible, and a rate outside the known ones
        is ``vat_custom`` rather than mislabelled.
        """
        document, line = book.document, book.line
        conditions = [document.is_posted, book.dated.between(start, end)]
        rate: Any = literal(Decimal(1), Numeric(14, 6))
        estimated: Any = false()
        if currency == TAX_CURRENCY:
            foreign = document.currency != TAX_CURRENCY
            rate = func.coalesce(
                document.exchange_rate,
                case(
                    *(
                        (document.currency == other, tax_currency_rate(other))
                        for other in Currency
                        if other != TAX_CURRENCY
                    ),
                    else_=Decimal(1),
                ),
            )
            estimated = and_(foreign, document.exchange_rate.is_(None))
        else:
            conditions.append(document.currency == currency)

        no_lines = line.id.is_(None)
        untaxed = and_(no_lines, document.tax_total == 0)
        line_net = func.round(
            line.line_total * book.net / func.nullif(document.subtotal, 0), 2
        )
        by_line = (
            select(
                document.id.label("document_id"),
                case(
                    (untaxed, TaxType.NO_TAX.value),
                    (line.taxable_value.is_(None), UNRECONCILED),
                    else_=line.tax_type,
                ).label("tax_type"),
                case(
                    (line.taxable_value.is_(None), None),
                    else_=_line_tax_rate(line.tax_type),
                ).label("tax_rate"),
                case((untaxed, book.net), else_=line.taxable_value).label("base"),
                case((no_lines, document.tax_total), else_=line.tax_amount).label(
                    "tax"
                ),
                case(
                    (no_lines, book.net),
                    else_=func.coalesce(line.taxable_value, line_net, 0),
                ).label("net"),
            )
            .select_from(document)
            .outerjoin(line, book.line_document_id == document.id)
            .where(*conditions, document.vat_enabled.is_(False))
        )
        as_a_whole = select(
            document.id,
            _document_tax_type(document.vat_rate),
            document.vat_rate,
            book.net,
            document.tax_total,
            book.net,
        ).where(*conditions, document.vat_enabled.is_(True))
        piece = union_all(by_line, as_a_whole).subquery("piece")

        def converted(column: Any) -> Any:
            return func.round(func.coalesce(column, 0) * rate, 2)

        party_reference = getattr(document, "vendor_reference", None)
        return (
            select(
                source_literal(book),
                document.id.label("document_id"),
                book.reference.label("reference"),
                book.number.label("number"),
                book.dated.label("date"),
                book.party_name.label("party_name"),
                (literal(None) if party_reference is None else party_reference)
                .cast(_TEXT)
                .label("party_reference"),
                document.currency.label("currency"),
                cast(rate, Numeric(14, 6)).label("exchange_rate"),
                estimated.label("rate_estimated"),
                piece.c.tax_type,
                piece.c.tax_rate,
                converted(piece.c.base).label("base"),
                converted(piece.c.tax).label("tax"),
                converted(piece.c.net).label("net"),
            )
            .select_from(piece)
            .join(document, document.id == piece.c.document_id)
            .join(book.party, book.party_id == book.party.id)
        )

    def tax_by_type(
        self, book: Book, start: date, end: date, currency: str
    ) -> list[Any]:
        """``(tax_type, tax_rate, documents, base, tax)``, most VAT first."""
        piece = self._tax_pieces(book, start, end, currency).subquery("pieces")
        tax = func.sum(piece.c.tax)
        return self.rows(
            select(
                piece.c.tax_type,
                piece.c.tax_rate,
                func.count(func.distinct(piece.c.document_id)).label("documents"),
                func.sum(piece.c.base).label("base"),
                tax.label("tax"),
            )
            .group_by(piece.c.tax_type, piece.c.tax_rate)
            .order_by(tax.desc(), piece.c.tax_type, piece.c.tax_rate.nulls_last())
        )

    def tax_conversions(self, start: date, end: date) -> list[Any]:
        """``(currency, documents, documents at the organisation's rate)``.

        Only the currencies that the report in shillings had to convert.
        """
        documents = union_all(
            *(
                select(
                    book.document.currency.label("currency"),
                    book.document.exchange_rate.label("exchange_rate"),
                ).where(
                    book.document.is_posted,
                    book.dated.between(start, end),
                    book.document.currency != TAX_CURRENCY,
                )
                for book in (SALES, PURCHASES)
            )
        ).subquery("foreign_documents")
        return self.rows(
            select(
                documents.c.currency,
                func.count(),
                func.count().filter(documents.c.exchange_rate.is_(None)),
            )
            .group_by(documents.c.currency)
            .order_by(documents.c.currency)
        )

    def tax_transactions(
        self,
        start: date,
        end: date,
        currency: str,
        *,
        source: str | None = None,
        estimated_only: bool = False,
    ) -> Select:
        """One row per document, sales before purchases, newest first."""
        piece = union_all(
            *(
                self._tax_pieces(book, start, end, currency)
                for book in (SALES, PURCHASES)
                if source in (None, book.source_type)
            )
        ).subquery("pieces")
        identity = (
            piece.c.source_type,
            piece.c.document_id,
            piece.c.reference,
            piece.c.number,
            piece.c.date,
            piece.c.party_name,
            piece.c.party_reference,
            piece.c.currency,
            piece.c.exchange_rate,
            piece.c.rate_estimated,
        )
        statement = (
            select(
                *identity,
                func.sum(piece.c.net).label("net"),
                total(piece.c.base, piece.c.tax_type == TaxType.VAT_16.value).label(
                    "standard_rated"
                ),
                func.sum(piece.c.tax).label("tax"),
            )
            .group_by(*identity)
            .order_by(
                piece.c.source_type.desc(),
                piece.c.date.desc(),
                piece.c.reference.desc(),
                piece.c.document_id,
            )
        )
        return statement.where(piece.c.rate_estimated) if estimated_only else statement

    # Aged Receivables

    def aged_receivables_summary(self, currency: str, as_of_date: date) -> list:
        """Flat rows: (customer_name, bucket, amount) for aged AR pivot.

        Buckets: current (not yet due), 1_30, 31_60, 61_90, 90_plus.
        The curoff is a request-scoped organization-local date bind
        Only outstanding invoices: SENT / PARTIAL / OVERDUE with balance_due > 0.
        """

        entity = customer_display_name()
        cutoff = _as_of_date_bind(as_of_date)
        days_late = cutoff - Invoice.due_date
        bucket = case(
            (cutoff <= Invoice.due_date, "current"),
            (days_late.between(1, 30), "1_30"),
            (days_late.between(31, 60), "31_60"),
            (days_late.between(61, 90), "61_90"),
            else_="90_plus",
        ).label("bucket")

        try:
            stmt = (
                select(
                    Customer.id.label("customer_id"),
                    entity.label("customer_name"),
                    bucket,
                    func.coalesce(func.sum(Invoice.balance_due), Decimal("0")).label(
                        "amount"
                    ),
                )
                .select_from(Invoice)
                .join(Customer, Invoice.customer_id == Customer.id)
                .where(*_aged_invoice_conds(currency, cutoff))
                .group_by(Customer.id, entity, bucket)
                .order_by(entity.asc(), Customer.id.asc(), bucket.asc())
            )
            return list(self._db.execute(stmt).all())
        except SQLAlchemyError as exc:
            logger.exception("Database error in aged_receivables_summary")
            raise DatabaseException("Failed to aggregate aged receivables") from exc

    def aged_receivables_totals(self, currency: str, as_of_date: date) -> dict:
        """Total balance_due bucketed across all outstanding invoices.

        Used for the MetricCards at the top of the Aged Receivables tab.
        Returns {bucket_key: Decimal}.
        """

        cutoff = _as_of_date_bind(as_of_date)
        days_late = cutoff - Invoice.due_date
        bucket = case(
            (cutoff <= Invoice.due_date, "current"),
            (days_late.between(1, 30), "1_30"),
            (days_late.between(31, 60), "31_60"),
            (days_late.between(61, 90), "61_90"),
            else_="90_plus",
        ).label("bucket")

        try:
            stmt = (
                select(
                    bucket,
                    func.coalesce(func.sum(Invoice.balance_due), Decimal("0")).label(
                        "amount"
                    ),
                )
                .select_from(Invoice)
                .where(*_aged_invoice_conds(currency, cutoff))
                .group_by(bucket)
            )
            rows = self._db.execute(stmt).all()
            return {row.bucket: Decimal(str(row.amount)) for row in rows}
        except SQLAlchemyError as exc:
            logger.exception("Database error in aged_receivables_totals")
            raise DatabaseException("Failed to total aged receivables") from exc

    def aged_receivables_detail(
        self,
        currency: str,
        as_of_date: date,
        *,
        offset: int = 0,
        limit: int = 11,
    ) -> list:
        """Individual outstanding invoice rows with bucket and days_overdue.

        Ordered oldest-due first (ascending due_date). Fetch limit+1 for
        sentinel pagination (no COUNT needed).
        days_overdue: negative = not yet due; 0 = due today; positive = overdue.
        """

        entity = customer_display_name()
        cutoff = _as_of_date_bind(as_of_date)
        days_late = cutoff - Invoice.due_date
        bucket = case(
            (cutoff <= Invoice.due_date, "current"),
            (days_late.between(1, 30), "1_30"),
            (days_late.between(31, 60), "31_60"),
            (days_late.between(61, 90), "61_90"),
            else_="90_plus",
        ).label("bucket")

        try:
            stmt = (
                select(
                    Invoice.id.label("id"),
                    entity.label("customer_name"),
                    Invoice.invoice_reference.label("reference"),
                    Invoice.invoice_number.label("number"),
                    Invoice.transaction_date.label("transaction_date"),
                    Invoice.due_date.label("due_date"),
                    Invoice.status.label("status"),
                    Invoice.total_due.label("total_due"),
                    Invoice.amount_paid.label("amount_paid"),
                    Invoice.balance_due.label("balance_due"),
                    bucket,
                    days_late.label("days_overdue"),
                )
                .select_from(Invoice)
                .join(Customer, Invoice.customer_id == Customer.id)
                .where(*_aged_invoice_conds(currency, cutoff))
                .order_by(Invoice.due_date.asc(), Invoice.id.desc())
                .offset(offset)
                .limit(limit)
            )
            return list(self._db.execute(stmt).all())
        except SQLAlchemyError as exc:
            logger.exception("Database error in aged_receivables_detail")
            raise DatabaseException("Failed to load aged receivables detail") from exc

    # Aged Payables

    def aged_payables_summary(self, currency: str, as_of_date: date) -> list:
        """Flat rows: (vendor_name, bucket, amount) for aged AP pivot.

        Expenses: buckets by due_date.
        Returns rows with columns: vendor_id, vendor_name, bucket, amount.
        """

        cutoff = _as_of_date_bind(as_of_date)
        days_late = cutoff - Expense.due_date
        bucket = case(
            (cutoff <= Expense.due_date, "current"),
            (days_late.between(1, 30), "1_30"),
            (days_late.between(31, 60), "31_60"),
            (days_late.between(61, 90), "61_90"),
            else_="90_plus",
        )
        try:
            stmt = (
                select(
                    Vendor.id.label("vendor_id"),
                    Vendor.vendor_name.label("vendor_name"),
                    bucket.label("bucket"),
                    func.coalesce(func.sum(Expense.balance_due), Decimal("0")).label(
                        "amount"
                    ),
                )
                .select_from(Expense)
                .join(Vendor, Expense.vendor_id == Vendor.id)
                .where(*_aged_expense_conds(currency, cutoff))
                .group_by(Vendor.id, Vendor.vendor_name, bucket)
                .order_by(
                    Vendor.vendor_name.asc(),
                    Vendor.id.asc(),
                    bucket.asc(),
                )
            )

            return list(self._db.execute(stmt).all())
        except SQLAlchemyError as exc:
            logger.exception("Database error in aged_payables_summary")
            raise DatabaseException("Failed to aggregate aged payables") from exc

    def aged_payables_totals(self, currency: str, as_of_date: date) -> dict:
        """Total outstanding balance by bucket across ALL unpaid expenses.

        Used for the 5 MetricCards on the Aged Payables tab.
        Returns {bucket_key: Decimal}.
        """

        cutoff = _as_of_date_bind(as_of_date)
        days_late = cutoff - Expense.due_date
        bucket = case(
            (cutoff <= Expense.due_date, "current"),
            (days_late.between(1, 30), "1_30"),
            (days_late.between(31, 60), "31_60"),
            (days_late.between(61, 90), "61_90"),
            else_="90_plus",
        )
        try:
            stmt = (
                select(
                    bucket.label("bucket"),
                    func.coalesce(func.sum(Expense.balance_due), Decimal("0")).label(
                        "amount"
                    ),
                )
                .select_from(Expense)
                .where(*_aged_expense_conds(currency, cutoff))
                .group_by(bucket)
            )
            rows = self._db.execute(stmt).all()
            return {row.bucket: Decimal(str(row.amount)) for row in rows}
        except SQLAlchemyError as exc:
            logger.exception("Database error in aged_payables_totals")
            raise DatabaseException("Failed to total aged payables") from exc

    def aged_payables_detail(
        self,
        currency: str,
        as_of_date: date,
        *,
        offset: int = 0,
        limit: int = 11,
    ) -> list:
        """Individual expense for the aged AP detail table.
        bucket by due_date; days_overdue = CURRENT_DATE - due_date.
        Ordered oldest-due first.
        """

        cutoff = _as_of_date_bind(as_of_date)
        days_late = cutoff - Expense.due_date
        bucket = case(
            (cutoff <= Expense.due_date, "current"),
            (days_late.between(1, 30), "1_30"),
            (days_late.between(31, 60), "31_60"),
            (days_late.between(61, 90), "61_90"),
            else_="90_plus",
        )
        try:
            stmt = (
                select(
                    Expense.id.label("source_id"),
                    literal("expense").label("source_type"),
                    Vendor.vendor_name.label("vendor_name"),
                    Expense.expense_reference.label("reference"),
                    Expense.expense_number.label("number"),
                    Expense.expense_date.label("entry_date"),
                    Expense.due_date.label("due_date"),
                    Expense.status.label("status"),
                    Expense.total_due.label("total_due"),
                    Expense.amount_paid.label("amount_paid"),
                    Expense.balance_due.label("balance_due"),
                    bucket.label("bucket"),
                    days_late.label("days_overdue"),
                )
                .select_from(Expense)
                .join(Vendor, Expense.vendor_id == Vendor.id)
                .where(*_aged_expense_conds(currency, cutoff))
                .order_by(Expense.due_date.asc(), Expense.id.desc())
                .offset(offset)
                .limit(limit)
            )

            return list(self._db.execute(stmt).all())
        except SQLAlchemyError as exc:
            logger.exception("Database error in aged_payables_detail")
            raise DatabaseException("Failed to load aged payables detail") from exc
