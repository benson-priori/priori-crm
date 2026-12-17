"""Read-side SQL for purchase orders and VAT.

Sales, purchases and their ageing are read through ``books.py``.

Purchase orders are commitments, never spend: they are listed beside the
expenses with what no expense bills yet.

VAT: output VAT comes from issued invoices and input VAT from recorded
expenses only. In shillings the report covers every document: one in another
currency is converted piece by piece, at its own exchange rate or else at the
organisation's rate, and then counts as estimated. In any other currency it
covers that currency's documents only and converts nothing.

Read-only: this module never flushes or commits.
"""

import logging
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Numeric,
    Select,
    and_,
    case,
    cast,
    false,
    func,
    literal,
    select,
    union_all,
)
from sqlalchemy import Text as _TEXT

from app.common.fx import foreign_tax_rates
from app.common.search import build_search_clause
from app.constants.enums import (
    TAX_CURRENCY,
    PurchaseOrderStatus,
    TaxType,
)
from app.modules.purchase_orders.models import PurchaseOrder
from app.modules.reports.books import (
    PURCHASES,
    SALES,
    Book,
    ReportReader,
    source_literal,
    total,
)
from app.modules.vendors.models import Vendor

logger = logging.getLogger(__name__)

#: VAT stored before the base of each line was: shown without a base or a rate.
UNRECONCILED = "unreconciled_historical"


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
                        (document.currency == code, shillings)
                        for code, shillings in foreign_tax_rates().items()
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
        tax_type: str | None = None,
        tax_rate: Decimal | None = None,
    ) -> Select:
        """One row per document, sales before purchases, newest first.

        With a ``tax_type`` (and a rate, for one with several), only that part
        of each document, so the rows add up to its row in the report.
        """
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
        if estimated_only:
            statement = statement.where(piece.c.rate_estimated)
        if tax_type is not None:
            statement = statement.where(piece.c.tax_type == tax_type)
        if tax_rate is not None:
            statement = statement.where(piece.c.tax_rate == tax_rate)
        return statement
