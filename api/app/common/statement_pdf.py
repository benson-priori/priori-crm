"""The compact A4 statement of account (handoff §6, ``soaDoc``).

``build_statement_pdf`` draws the layout from a ``StatementDocument``, which
names the party, the columns and the open documents; ``customer_statement_pdf``
and ``vendor_statement_pdf`` fill it.

Every text that a user entered goes through ``escape`` or ``fit``, because
ReportLab reads paragraph text as markup.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (
    CondPageBreak,
    Flowable,
    KeepTogether,
    Paragraph,
    Spacer,
    Table,
)

from app.common.pdf_layout import (
    BODY,
    BODY_RIGHT,
    FONT_BOLD,
    FONT_REGULAR,
    LABEL,
    LABEL_RIGHT,
    NAME,
    RADII,
    SUB,
    WIDTH,
    boxes,
    build_document,
    count,
    day,
    escape,
    fit,
    grid,
    headings,
    line_tint,
    money,
    one_line,
    panel_tint,
    payment_lines,
    primary_colour,
    rows_table,
    section_heading,
    statement_header,
    text_style,
    total_rule,
)

logger = logging.getLogger(__name__)

_PAID_GREEN = colors.HexColor("#067647")
_OVERDUE = (colors.HexColor("#FDECEA"), colors.HexColor("#B42318"))
_NOT_DUE = (colors.HexColor("#E7EEFB"), colors.HexColor("#2453A6"))
#: A heading starts a new page unless this much is left for it and two rows.
_HEADING_ROOM = 40 * mm


@dataclass(frozen=True, slots=True)
class StatementRow:
    """One line of the account activity."""

    date: date
    reference: str
    note: str
    charge: Decimal | None
    paid: Decimal | None
    balance: Decimal


@dataclass(frozen=True, slots=True)
class StatementOpenRow:
    """One unpaid document."""

    reference: str
    issued: date
    due_date: date
    total: Decimal
    balance: Decimal
    overdue: bool


@dataclass(frozen=True, slots=True)
class StatementSection:
    """The account in one currency."""

    currency: str
    terms_days: int | None
    opening: Decimal
    charged: Decimal
    paid: Decimal
    closing: Decimal
    overdue: Decimal
    credit: Decimal
    rows: Sequence[StatementRow]
    open_rows: Sequence[StatementOpenRow]


@dataclass(frozen=True, slots=True)
class StatementDocument:
    """Everything the layout prints, for a customer or a vendor."""

    title: str
    number: str
    period_start: date
    period_end: date
    party_label: str
    party_name: str
    party_lines: Sequence[str]
    account: str
    charge_label: str
    charge_noun: str
    balance_label: str
    open_title: str
    open_noun: str
    credit_label: str
    footer_label: str
    sections: Sequence[StatementSection]
    #: How to pay the organisation: only for those who owe it.
    show_payment_details: bool = True


def customer_statement_pdf(
    statement: Any, owner: Any = None, logo_bytes: bytes | None = None
) -> bytes:
    """PDF bytes for a ``CustomerStatement``."""
    customer = statement.customer
    contact = " ".join(filter(None, (customer.first_name, customer.last_name)))
    address = one_line(customer.address, customer.address2, customer.city)
    party_lines = [
        f"Attn: {contact}" if contact and contact != statement.customer_name else "",
        address,
        f"KRA PIN {customer.vat_number}" if customer.vat_number else "",
    ]
    document = StatementDocument(
        title="Statement of Account",
        number=statement.statement_number,
        period_start=statement.period_start,
        period_end=statement.period_end,
        party_label="Statement for",
        party_name=statement.customer_name,
        party_lines=[line for line in party_lines if line],
        account=customer.customer_code or "",
        charge_label="Invoiced",
        charge_noun="invoice",
        balance_label="Balance due",
        open_title="Outstanding invoices",
        open_noun="Invoice",
        credit_label="Less customer credit",
        footer_label="Payment & queries",
        sections=[
            StatementSection(
                currency=section.currency,
                terms_days=section.payment_terms_days,
                opening=section.summary.opening_balance,
                charged=section.summary.invoiced_amount,
                paid=section.summary.amount_paid,
                closing=section.summary.balance_due,
                overdue=section.overdue_amount,
                credit=section.customer_credit,
                rows=[
                    StatementRow(
                        date=entry.date,
                        reference=entry.reference or "Payment",
                        note=(
                            f"for {entry.invoice_number}"
                            if entry.source_type == "payment"
                            else entry.detail or ""
                        ),
                        charge=entry.amount if entry.source_type == "invoice" else None,
                        paid=entry.payment if entry.source_type == "payment" else None,
                        balance=entry.balance,
                    )
                    for entry in section.transactions
                    if entry.source_type != "opening_balance"
                ],
                open_rows=[
                    StatementOpenRow(
                        reference=invoice.invoice_number,
                        issued=invoice.invoice_date,
                        due_date=invoice.due_date,
                        total=invoice.total,
                        balance=invoice.balance,
                        overdue=invoice.days_overdue > 0,
                    )
                    for invoice in section.outstanding_invoices
                ],
            )
            for section in statement.sections
        ],
    )
    return build_statement_pdf(document, owner=owner, logo_bytes=logo_bytes)


def vendor_statement_pdf(
    statement: Any, owner: Any = None, logo_bytes: bytes | None = None
) -> bytes:
    """PDF bytes for a ``VendorStatement``."""
    vendor = statement.vendor
    party_lines = [
        one_line(vendor.address, vendor.city),
        f"KRA PIN {vendor.tax_id_pin}" if vendor.tax_id_pin else "",
    ]
    document = StatementDocument(
        title="Vendor Statement",
        number=statement.statement_number,
        period_start=statement.period_start,
        period_end=statement.period_end,
        party_label="Vendor",
        party_name=vendor.vendor_name,
        party_lines=[line for line in party_lines if line],
        account=vendor.vendor_code or "",
        charge_label="Billed",
        charge_noun="bill",
        balance_label="Balance owed",
        open_title="Unpaid bills",
        open_noun="Bill",
        credit_label="Less vendor credit",
        footer_label="Queries",
        show_payment_details=False,
        sections=[
            StatementSection(
                currency=statement.currency,
                terms_days=vendor.payment_terms_days,
                opening=statement.summary.opening_balance,
                charged=statement.summary.invoiced_amount,
                paid=statement.summary.amount_paid,
                closing=statement.summary.balance_due,
                overdue=statement.overdue_amount,
                credit=statement.vendor_credit,
                rows=[
                    StatementRow(
                        date=entry.transaction_date,
                        reference=entry.reference or "Payment",
                        note=(
                            f"for {entry.expense_reference}"
                            if entry.source_type == "expense_payment"
                            else entry.detail or ""
                        ),
                        charge=entry.amount if entry.source_type == "expense" else None,
                        paid=entry.payment
                        if entry.source_type == "expense_payment"
                        else None,
                        balance=entry.balance,
                    )
                    for entry in statement.transactions
                    if entry.source_type != "opening_balance"
                ],
                open_rows=[
                    StatementOpenRow(
                        reference=expense.expense_reference,
                        issued=expense.expense_date,
                        due_date=expense.due_date,
                        total=expense.total,
                        balance=expense.balance,
                        overdue=expense.days_overdue > 0,
                    )
                    for expense in statement.outstanding_expenses
                ],
            )
        ],
    )
    return build_statement_pdf(document, owner=owner, logo_bytes=logo_bytes)


def build_statement_pdf(
    document: StatementDocument, owner: Any = None, logo_bytes: bytes | None = None
) -> bytes:
    """PDF bytes for a statement of account."""
    story: list[Flowable] = [
        *statement_header(
            document.title, "Statement date", document.period_end, owner, logo_bytes
        ),
        _panels(document, owner),
    ]
    for section in document.sections:
        story += _section(document, section)
    story += [Spacer(1, 12 * mm), KeepTogether(_footer(document, owner))]
    pdf_bytes = build_document(story, title=document.number)
    logger.info("Generated statement PDF (%d bytes)", len(pdf_bytes))
    return pdf_bytes


def _section(document: StatementDocument, section: StatementSection) -> list[Flowable]:
    """The figures, the activity and the open documents in one currency.

    Its currency is named above it when the statement has more than one.
    """
    several = len(document.sections) > 1
    flow: list[Flowable] = [
        Spacer(1, (10 if several else 6) * mm),
        KeepTogether(
            [
                *([_band(f"Account in {section.currency}")] if several else []),
                _summary_boxes(document, section),
            ]
        ),
        CondPageBreak(_HEADING_ROOM),
        Spacer(1, 8 * mm),
        section_heading("Account activity", f"All amounts in {section.currency}"),
        Spacer(1, 2 * mm),
        _activity_table(document, section),
    ]
    if section.open_rows:
        flow += [
            CondPageBreak(_HEADING_ROOM),
            Spacer(1, 8 * mm),
            section_heading(document.open_title, _due_note(document, section)),
            Spacer(1, 2 * mm),
            _open_table(document, section),
        ]
    return flow


# Text


_VALUE_RIGHT = text_style("ValueRight", 8, right=True)
_CELL = text_style("Cell")
_CELL_RIGHT = text_style("CellRight", right=True)
_CELL_BOLD = text_style("CellBold", bold=True)
_CELL_BOLD_RIGHT = text_style("CellBoldRight", bold=True, right=True)
_CELL_SUB = text_style("CellSub", colour=SUB)
_CELL_SUB_RIGHT = text_style("CellSubRight", colour=SUB, right=True)
_CELL_PAID_RIGHT = text_style("CellPaidRight", colour=_PAID_GREEN, right=True)


def _terms(days: int) -> str:
    return count(days, "day") if days else "On receipt"


def _due_note(document: StatementDocument, section: StatementSection) -> str:
    """When the open documents fall due, for an account with payment terms."""
    if section.terms_days is None:
        return ""
    if section.terms_days == 0:
        return "Due on receipt"
    return f"Due {_terms(section.terms_days)} from {document.open_noun.lower()} date"


def _panels(document: StatementDocument, owner: Any) -> Table:
    address = one_line(
        getattr(owner, "location_watermark", None),
        getattr(owner, "address", None),
        getattr(owner, "city", None),
    )
    sender = [address, getattr(owner, "email", None)]
    details = [
        ("Statement no.", document.number),
        ("Account", document.account),
        ("Period", f"{day(document.period_start)} - {day(document.period_end)}"),
        (
            "Currency" if len(document.sections) == 1 else "Currencies",
            ", ".join(section.currency for section in document.sections),
        ),
    ]
    # Terms that differ by currency are above each list of open documents.
    terms = {section.terms_days for section in document.sections}
    if len(terms) == 1 and (days := terms.pop()) is not None:
        details.append(("Payment terms", _terms(days)))
    side, middle = WIDTH * 0.31, WIDTH * 0.31
    last = WIDTH - side - middle
    inner = last - 20
    return grid(
        [
            [
                [
                    Paragraph(document.party_label.upper(), LABEL),
                    Paragraph(escape(document.party_name), NAME),
                    *(Paragraph(escape(line), BODY) for line in document.party_lines),
                ],
                [
                    Paragraph("FROM", LABEL),
                    Paragraph(escape(getattr(owner, "full_name", "") or ""), NAME),
                    *(Paragraph(escape(line), BODY) for line in sender if line),
                ],
                [
                    Paragraph("STATEMENT DETAILS", LABEL),
                    grid(
                        [
                            [
                                Paragraph(label, BODY),
                                Paragraph(escape(value), _VALUE_RIGHT),
                            ]
                            for label, value in details
                        ],
                        [inner * 0.34, inner * 0.66],
                    ),
                ],
            ]
        ],
        [side, middle, last],
        ("BACKGROUND", (0, 0), (-1, -1), panel_tint()),
        ("BOX", (0, 0), (-1, -1), 0.75, line_tint()),
        ("LINEBEFORE", (1, 0), (-1, -1), 0.75, line_tint()),
        pad=(10, 8),
        cornerRadii=RADII,
    )


def _summary_boxes(document: StatementDocument, section: StatementSection) -> Table:
    charges = sum(1 for row in section.rows if row.charge is not None)
    payments = len(section.rows) - charges
    opening_day, closing_day = day(document.period_start), day(document.period_end)

    def figure(amount: Decimal) -> str:
        return f"{section.currency} {money(amount)}"

    return boxes(
        [
            ("Opening balance", figure(section.opening), f"as at {opening_day}"),
            (
                document.charge_label,
                figure(section.charged),
                count(charges, document.charge_noun),
            ),
            ("Paid", figure(section.paid), count(payments, "payment")),
            (document.balance_label, figure(section.closing), f"as at {closing_day}"),
        ]
    )


def _band(title: str) -> Table:
    """What starts the part of the statement in one currency."""
    return grid(
        [
            [
                Paragraph(
                    title, text_style("Band", 11, bold=True, colour=primary_colour())
                )
            ]
        ],
        [WIDTH],
        ("LINEBELOW", (0, 0), (-1, -1), 1, primary_colour()),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        spaceAfter=3 * mm,
    )


def _closing_cell(amount: Decimal) -> Paragraph:
    return Paragraph(
        money(amount),
        text_style("Closing", 10, bold=True, colour=primary_colour(), right=True),
    )


def _activity_table(document: StatementDocument, section: StatementSection) -> Table:
    widths = [WIDTH * share for share in (0.15, 0.37, 0.16, 0.16, 0.16)]
    dash = Paragraph("—", _CELL_SUB_RIGHT)

    def amount(value: Decimal | None, style: ParagraphStyle) -> Paragraph:
        return dash if value is None else Paragraph(money(value), style)

    def description(row: StatementRow) -> Paragraph:
        used = stringWidth(f"{row.reference}  ", FONT_BOLD, _CELL.fontSize)
        note = fit(row.note, widths[1] - 16 - used, _CELL)
        return Paragraph(
            f'<font name="{FONT_BOLD}">{escape(row.reference)}</font> '
            f'<font color="{SUB.hexval()}">{note}</font>',
            _CELL,
        )

    data = [
        headings(
            "Date",
            "Description",
            document.charge_label,
            "Paid",
            "Balance",
            right_from=2,
        ),
        [
            Paragraph(day(document.period_start), _CELL_SUB),
            Paragraph("Opening balance", _CELL_SUB),
            dash,
            dash,
            Paragraph(money(section.opening), _CELL_SUB_RIGHT),
        ],
        *(
            [
                Paragraph(day(row.date), _CELL),
                description(row),
                amount(row.charge, _CELL_RIGHT),
                amount(row.paid, _CELL_PAID_RIGHT),
                Paragraph(money(row.balance), _CELL_RIGHT),
            ]
            for row in section.rows
        ),
    ]
    if not section.rows:
        data.append(
            [
                "",
                Paragraph("No transactions in this period", _CELL_SUB),
                "",
                "",
                "",
            ]
        )
    data.append(
        [
            Paragraph("Totals for the period", _CELL_BOLD),
            "",
            Paragraph(money(section.charged), _CELL_BOLD_RIGHT),
            Paragraph(money(section.paid), _CELL_BOLD_RIGHT),
            _closing_cell(section.closing),
        ]
    )
    return rows_table(data, widths, ("SPAN", (0, -1), (1, -1)), total_rule())


class _Status(Flowable):
    """The Overdue / Not yet due pill, then "of <total>" when part-paid."""

    def __init__(self, row: StatementOpenRow) -> None:
        super().__init__()
        self._label = "Overdue" if row.overdue else "Not yet due"
        self._fill, self._ink = _OVERDUE if row.overdue else _NOT_DUE
        self._of = f"of {money(row.total)}" if row.balance < row.total else ""

    def wrap(
        self, available_width: float, available_height: float
    ) -> tuple[float, float]:
        return available_width, 11

    def draw(self) -> None:
        pill = stringWidth(self._label, FONT_BOLD, 7) + 12
        self.canv.setFillColor(self._fill)
        self.canv.roundRect(0, 0, pill, 11, 5.5, stroke=0, fill=1)
        self.canv.setFillColor(self._ink)
        self.canv.setFont(FONT_BOLD, 7)
        self.canv.drawString(6, 3.2, self._label)
        self.canv.setFillColor(SUB)
        self.canv.setFont(FONT_REGULAR, 7.5)
        self.canv.drawString(pill + 6, 3.2, self._of)


def _open_table(document: StatementDocument, section: StatementSection) -> Table:
    noun = document.open_noun
    data = [
        headings(
            noun, f"{noun} date", "Due date", "Status", "Outstanding", right_from=4
        ),
        *(
            [
                Paragraph(escape(row.reference), _CELL_BOLD),
                Paragraph(day(row.issued), _CELL),
                Paragraph(day(row.due_date), _CELL),
                _Status(row),
                Paragraph(money(row.balance), _CELL_RIGHT),
            ]
            for row in section.open_rows
        ),
    ]
    commands: list[tuple[Any, ...]] = []
    if section.credit:
        data.append(
            [
                Paragraph(document.credit_label, _CELL),
                "",
                "",
                "",
                Paragraph(money(-section.credit), _CELL_PAID_RIGHT),
            ]
        )
        data.append(
            [
                Paragraph(document.balance_label, _CELL_BOLD),
                "",
                "",
                "",
                _closing_cell(section.closing),
            ]
        )
        commands = [
            ("SPAN", (0, -2), (3, -2)),
            ("SPAN", (0, -1), (3, -1)),
            total_rule(),
        ]
    widths = [WIDTH * share for share in (0.21, 0.16, 0.16, 0.31, 0.16)]
    return rows_table(data, widths, *commands)


def _balance_note(section: StatementSection) -> str:
    if section.overdue > 0:
        return f"of which {section.currency} {money(section.overdue)} is overdue"
    return "in credit, nothing to pay" if section.closing < 0 else ""


def _footer(document: StatementDocument, owner: Any) -> Table:
    lines = (payment_lines(owner) if document.show_payment_details else []) or [
        getattr(owner, "email", None) or ""
    ]
    size = 14 if len(document.sections) == 1 else 11
    value = text_style(
        "FooterValue", size, bold=True, colour=primary_colour(), right=True
    )
    # One figure for each currency: they are never added up.
    figures = [
        Paragraph(text, style)
        for section in document.sections
        for text, style in (
            (f"{section.currency} {money(section.closing)}", value),
            (_balance_note(section), BODY_RIGHT),
        )
    ]
    return grid(
        [
            [
                [
                    Paragraph(escape(document.footer_label.upper()), LABEL),
                    *(Paragraph(escape(line), BODY) for line in lines),
                ],
                [
                    Paragraph(document.balance_label.upper(), LABEL_RIGHT),
                    *figures,
                ],
            ]
        ],
        [WIDTH * 0.5, WIDTH * 0.5],
        ("BACKGROUND", (0, 0), (-1, -1), panel_tint()),
        ("BOX", (0, 0), (-1, -1), 0.75, line_tint()),
        pad=(12, 10),
        cornerRadii=RADII,
    )
