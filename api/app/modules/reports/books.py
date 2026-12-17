"""The read-side SQL all five reports are built on.

A :class:`Book` names one side of the business: the documents that count, their
lines, the payments on them and the party they are with. Sales (invoices) and
purchases (expenses) are the two books, so every rule below is written once:

- A document counts once posted: issued or recorded, and not cancelled.
- Its net is ``total_due - tax_total``: after the discount, before VAT.
- A line's net is its share of that, so lines always add up to the document.
  What rounding leaves over goes on the largest line.
- Paid, balance and status are as of a given date, so a past period reads the
  same whatever is paid later.
- A payment counts on its own date, whatever became of its document. One that
  was voided counts nowhere.
- Every query takes one currency. Amounts are never converted or mixed here.

Read-only: this module never flushes or commits.
"""

import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import Date, Select, and_, case, func, literal, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.common.exceptions import DatabaseException
from app.common.search import build_search_clause
from app.constants.enums import CustomerType
from app.lib.config import settings
from app.modules.customers.models import Customer
from app.modules.expenses.models import Expense, ExpenseLineItem, ExpensePayment
from app.modules.invoices.models import Invoice, InvoiceLineItem, Payment
from app.modules.purchase_orders.models import PurchaseOrder
from app.modules.vendors.models import Vendor

logger = logging.getLogger(__name__)

ZERO = Decimal("0.00")
#: The line of a document that has none.
NO_ITEM = "No item"
#: How many days late a balance is, up to each number; the rest is over 90.
AGE_LIMITS = (("current", 0), ("1_30", 30), ("31_60", 60), ("61_90", 90))
OLDEST = "90_plus"


def customer_display_name() -> ColumnElement[str]:
    """SQL expression for a customer's display name.

    Business customers display their company name; individuals display
    "first last". Defined once so search and display can never drift.
    """
    return case(
        (
            and_(
                Customer.customer_type == CustomerType.BUSINESS,
                Customer.company_name.isnot(None),
            ),
            Customer.company_name,
        ),
        else_=Customer.first_name + " " + Customer.last_name,
    )


@dataclass(frozen=True, eq=False)
class Book:
    """The tables and columns of one side of the business."""

    source_type: str
    document: Any
    dated: Any
    reference: Any
    number: Any
    line: Any
    line_document_id: Any
    payment: Any
    payment_document_id: Any
    party: Any
    party_id: Any
    party_name: Any
    #: More columns of a document, for its report's table.
    details: tuple[Any, ...] = ()

    @property
    def net(self) -> Any:
        """A document's value after its discount and before VAT."""
        return self.document.total_due - self.document.tax_total

    def documents(self, currency: str, party_id: UUID | None = None) -> list[Any]:
        """Conditions: the documents that count, in one currency."""
        conditions = [self.document.is_posted, self.document.currency == currency]
        if party_id is not None:
            conditions.append(self.party_id == party_id)
        return conditions

    def payments(self, currency: str, party_id: UUID | None = None) -> list[Any]:
        """Conditions: the payments that count, in one currency."""
        conditions = [self.payment.counts, self.document.currency == currency]
        if party_id is not None:
            conditions.append(self.party_id == party_id)
        return conditions


SALES = Book(
    source_type="invoice",
    document=Invoice,
    dated=Invoice.transaction_date,
    reference=Invoice.invoice_reference,
    number=Invoice.invoice_number,
    line=InvoiceLineItem,
    line_document_id=InvoiceLineItem.invoice_id,
    payment=Payment,
    payment_document_id=Payment.invoice_id,
    party=Customer,
    party_id=Invoice.customer_id,
    party_name=customer_display_name(),
)

PURCHASES = Book(
    source_type="expense",
    document=Expense,
    dated=Expense.expense_date,
    reference=Expense.expense_reference,
    number=Expense.expense_number,
    line=ExpenseLineItem,
    line_document_id=ExpenseLineItem.expense_id,
    payment=ExpensePayment,
    payment_document_id=ExpensePayment.expense_id,
    party=Vendor,
    party_id=Expense.vendor_id,
    party_name=Vendor.vendor_name,
    details=(
        Expense.category.label("category"),
        Expense.vendor_reference.label("vendor_reference"),
        select(PurchaseOrder.po_reference)
        .where(PurchaseOrder.id == Expense.purchase_order_id)
        .correlate(Expense)
        .scalar_subquery()
        .label("po_reference"),
    ),
)


@dataclass(frozen=True)
class DocumentTotals:
    """Sums over the documents dated in a period."""

    count: int
    subtotal: Decimal
    net: Decimal
    tax: Decimal
    total: Decimal


@dataclass(frozen=True)
class Balances:
    """What some documents came to, and what is still owed on them."""

    billed: Decimal
    outstanding: Decimal
    open_count: int
    overdue: Decimal

    @property
    def settled(self) -> Decimal:
        """Paid towards them. What was paid over a document's total is credit."""
        return self.billed - self.outstanding


@dataclass(frozen=True)
class PartyTotals:
    """One customer or vendor: the period's activity and what is owed at its end."""

    id: UUID
    name: str
    document_count: int
    net: Decimal
    billed: Decimal
    paid: Decimal
    payment_count: int
    outstanding: Decimal
    overdue: Decimal
    overdue_count: int
    credit: Decimal


def total(column: Any, *conditions: Any) -> Any:
    """SQL sum, zero when nothing matches."""
    summed = func.sum(column)
    return func.coalesce(summed.filter(*conditions) if conditions else summed, ZERO)


class ReportReader:
    """Runs report queries; every failure reads the same to the user."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def rows(self, statement: Select) -> list[Any]:
        try:
            return list(self._db.execute(statement).all())
        except SQLAlchemyError as exc:
            logger.exception("Database error in a report query")
            raise DatabaseException("Failed to load the report") from exc

    def one(self, statement: Select) -> Any:
        return self.rows(statement)[0]

    def count(self, statement: Select) -> int:
        rows = statement.order_by(None).subquery()
        return int(self.one(select(func.count()).select_from(rows))[0])

    def status_counts(self, documents: Select) -> dict[str, int]:
        """How many of ``documents`` show each status."""
        rows = documents.order_by(None).subquery()
        counts = select(rows.c.status, func.count()).group_by(rows.c.status)
        return {status: count for status, count in self.rows(counts)}

    def stream(self, statement: Select) -> Iterator[Any]:
        """Every row, in batches, for an export."""
        try:
            result = self._db.execute(statement.execution_options(stream_results=True))
            yield from result.yield_per(settings.BATCH_SIZE)
        except SQLAlchemyError as exc:
            logger.exception("Database error in a report export")
            raise DatabaseException("Failed to export the report") from exc


class BookReader(ReportReader):
    """The shared queries over one book and one currency."""

    def __init__(
        self, db: Session, book: Book, currency: str, party_id: UUID | None = None
    ) -> None:
        super().__init__(db)
        self.book = book
        self.currency = currency
        self._documents = book.documents(currency, party_id)
        self._payments = book.payments(currency, party_id)

    # Documents

    def document_totals(self, start: date, end: date) -> DocumentTotals:
        document = self.book.document
        row = self.one(
            select(
                func.count(document.id),
                total(document.subtotal),
                total(self.book.net),
                total(document.tax_total),
                total(document.total_due),
            ).where(*self._documents, self.book.dated.between(start, end))
        )
        return DocumentTotals(*row)

    def documents(
        self,
        start: date | None,
        end: date,
        as_of: date,
        *,
        search: str | None = None,
        status: str | None = None,
    ) -> Select:
        """The documents of a period, newest first, as they stood on ``as_of``.

        Without a ``start``, every document up to ``end``.
        """
        book, document = self.book, self.book.document
        shown, balance = document.as_of_columns(as_of)
        conditions = [*self._documents, book.dated <= end]
        if start is not None:
            conditions.append(book.dated >= start)
        if status:
            conditions.append(shown == status)
        clause = build_search_clause(
            search or "", book.party_name, book.reference, book.number
        )
        if clause is not None:
            conditions.append(clause)
        return (
            select(
                document.id.label("id"),
                book.reference.label("reference"),
                book.number.label("number"),
                book.dated.label("date"),
                document.due_date.label("due_date"),
                book.party_id.label("party_id"),
                book.party_name.label("party_name"),
                document.subtotal.label("subtotal"),
                book.net.label("net"),
                document.tax_total.label("tax"),
                document.total_due.label("total"),
                (document.total_due - balance).label("paid"),
                balance.label("balance"),
                shown.label("status"),
                *book.details,
            )
            .join(book.party, book.party_id == book.party.id)
            .where(*conditions)
            .order_by(book.dated.desc(), book.reference.desc(), document.id)
        )

    def line_nets(self, start: date, end: date) -> Any:
        """One row per line with its share of the document's net, as a subquery.

        A document without lines gives one row for its whole net.
        """
        book, document, line = self.book, self.book.document, self.book.line
        share = func.coalesce(
            func.round(
                line.line_total * book.net / func.nullif(document.subtotal, 0), 2
            ),
            0,
        )
        left_over = book.net - func.sum(share).over(partition_by=document.id)
        largest_first = func.row_number().over(
            partition_by=document.id,
            order_by=(line.line_total.desc(), line.line_number),
        )
        return (
            select(
                document.id.label("document_id"),
                book.reference.label("reference"),
                book.dated.label("date"),
                book.party_name.label("party_name"),
                func.coalesce(line.item_name, NO_ITEM).label("item"),
                (share + case((largest_first == 1, left_over), else_=0)).label("net"),
            )
            .join(book.party, book.party_id == book.party.id)
            .outerjoin(line, book.line_document_id == document.id)
            .where(*self._documents, book.dated.between(start, end))
            .subquery("line_nets")
        )

    def net_by_item(self, start: date, end: date) -> list[Any]:
        """``(item, documents, net)``, largest first."""
        lines = self.line_nets(start, end)
        net = func.sum(lines.c.net)
        return self.rows(
            select(
                lines.c.item,
                func.count(func.distinct(lines.c.document_id)),
                net,
            )
            .group_by(lines.c.item)
            .order_by(net.desc(), lines.c.item)
        )

    def totals_by(self, column: Any, start: date, end: date) -> list[Any]:
        """``(value, documents, net, total)`` per value of a document column."""
        document = self.book.document
        gross = total(document.total_due)
        return self.rows(
            select(column, func.count(document.id), total(self.book.net), gross)
            .where(*self._documents, self.book.dated.between(start, end))
            .group_by(column)
            .order_by(gross.desc(), column)
        )

    # Payments

    def payments_before(self, day: date) -> Decimal:
        payment = self.book.payment
        return self.one(
            self._of_payments(total(payment.amount)).where(payment.payment_date < day)
        )[0]

    def payments(self, start: date, end: date, *columns: Any) -> Select:
        """The payments dated in a period, with ``columns``."""
        dated = self.book.payment.payment_date
        return self._of_payments(*columns).where(dated.between(start, end))

    def paid_by(self, start: date, end: date, key: Any, label: Any) -> list[Any]:
        """``(key, label, payments, amount)`` per group of the period's payments."""
        amount = func.sum(self.book.payment.amount)
        statement = self.payments(start, end, key, label, func.count(), amount)
        return self.rows(statement.group_by(key, label))

    def _of_payments(self, *columns: Any) -> Select:
        book = self.book
        return (
            select(*columns)
            .select_from(book.payment)
            .join(book.document, book.payment_document_id == book.document.id)
            .join(book.party, book.party_id == book.party.id)
            .where(*self._payments)
        )

    # Balances

    def _position(self, end: date, as_of: date, start: date | None = None) -> Any:
        """The documents dated up to ``end``, as they stood on ``as_of``."""
        book, document = self.book, self.book.document
        shown, balance = document.as_of_columns(as_of)
        conditions = [*self._documents, book.dated <= end]
        if start is not None:
            conditions.append(book.dated >= start)
        return (
            select(
                book.party_id.label("party_id"),
                book.dated.label("date"),
                document.total_due.label("total"),
                book.net.label("net"),
                balance.label("balance"),
                shown.label("status"),
            )
            .where(*conditions)
            .subquery("position")
        )

    def balances(self, end: date, as_of: date, start: date | None = None) -> Balances:
        """Totals of the documents dated up to ``end``, from ``start`` if given.

        The same rule as :meth:`parties`: an overpaid document never hides what
        is owed on another.
        """
        position = self._position(end, as_of, start)
        owed, late = position.c.balance > 0, position.c.status == "overdue"
        return Balances(
            *self.one(
                select(
                    total(position.c.total),
                    total(position.c.balance, owed),
                    func.count().filter(owed),
                    total(position.c.balance, late),
                ).select_from(position)
            )
        )

    def parties(self, start: date, end: date, as_of: date) -> list[PartyTotals]:
        """Every party with activity or a balance; who owes most comes first.

        The balance covers every document dated up to ``end``, not only the
        period's. An overpaid document never hides what is owed on another:
        it counts as credit.
        """
        book = self.book
        position = self._position(end, as_of)
        in_period = position.c.date >= start
        owed, late = position.c.balance > 0, position.c.status == "overdue"
        billed = (
            select(
                position.c.party_id,
                func.count().filter(in_period).label("documents"),
                total(position.c.net, in_period).label("net"),
                total(position.c.total, in_period).label("billed"),
                total(position.c.balance, owed).label("outstanding"),
                total(position.c.balance, late).label("overdue"),
                func.count().filter(late).label("overdue_count"),
                total(-position.c.balance, position.c.balance < 0).label("credit"),
            )
            .group_by(position.c.party_id)
            .subquery("billed")
        )
        paid = (
            self.payments(
                start,
                end,
                book.party_id.label("party_id"),
                func.sum(book.payment.amount).label("paid"),
                func.count().label("payments"),
            )
            .group_by(book.party_id)
            .subquery("paid")
        )
        columns = (
            func.coalesce(billed.c.documents, 0),
            func.coalesce(billed.c.net, ZERO),
            func.coalesce(billed.c.billed, ZERO),
            func.coalesce(paid.c.paid, ZERO),
            func.coalesce(paid.c.payments, 0),
            func.coalesce(billed.c.outstanding, ZERO),
            func.coalesce(billed.c.overdue, ZERO),
            func.coalesce(billed.c.overdue_count, 0),
            func.coalesce(billed.c.credit, ZERO),
        )
        documents, _, invoiced, _, payments, outstanding, *_, credit = columns
        rows = self.rows(
            select(book.party.id, book.party_name, *columns)
            .select_from(book.party)
            .outerjoin(billed, billed.c.party_id == book.party.id)
            .outerjoin(paid, paid.c.party_id == book.party.id)
            .where((documents > 0) | (payments > 0) | (outstanding > 0) | (credit > 0))
            .order_by(
                outstanding.desc(), invoiced.desc(), book.party_name, book.party.id
            )
        )
        return [PartyTotals(*row) for row in rows]

    # Ageing

    def aged_documents(self, as_of: date) -> Select:
        """What is still owed on each document and how late it is, oldest first.

        ``days_overdue`` is negative before the due date, and not yet due is
        ``current``. Documents dated after ``as_of`` did not exist yet.
        """
        document = self.book.document
        _, balance = document.as_of_columns(as_of)
        days_late = literal(as_of, Date()) - document.due_date
        bucket = case(
            *((days_late <= limit, key) for key, limit in AGE_LIMITS), else_=OLDEST
        )
        return (
            self.documents(None, as_of, as_of)
            .add_columns(days_late.label("days_overdue"), bucket.label("bucket"))
            .where(balance > 0)
            .order_by(None)
            .order_by(document.due_date, document.id)
        )

    def aged_by_party(self, as_of: date) -> list[Any]:
        """``(id, name, bucket, amount)`` for every age a party owes in."""
        owed = self.aged_documents(as_of).order_by(None).subquery("aged")
        party = (owed.c.party_id, owed.c.party_name, owed.c.bucket)
        return self.rows(select(*party, func.sum(owed.c.balance)).group_by(*party))

    # Charts

    def billed_by_day(self, start: date, end: date) -> list[Any]:
        dated = self.book.dated
        return self.rows(
            select(dated, func.sum(self.book.document.total_due))
            .where(*self._documents, dated.between(start, end))
            .group_by(dated)
        )

    def paid_by_day(self, start: date, end: date) -> list[Any]:
        payment = self.book.payment
        return self.rows(
            self.payments(
                start, end, payment.payment_date, func.sum(payment.amount)
            ).group_by(payment.payment_date)
        )


def source_literal(book: Book) -> Any:
    """The book's ``source_type``, as a column."""
    return literal(book.source_type).label("source_type")
