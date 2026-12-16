"""The compact A4 statement of account (handoff §6, ``soaDoc``).

``build_statement_pdf`` draws the layout from a ``StatementDocument``, which
names the party, the columns and the open documents; ``customer_statement_pdf``
and ``vendor_statement_pdf`` fill it.

Every text that a user entered goes through ``_text`` or ``_fit``, because
ReportLab reads paragraph text as markup.
"""

import io
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import (
    CondPageBreak,
    Flowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.common.document_format import format_document_date
from app.common.pdf import (
    _FONT_BOLD,
    _FONT_REGULAR,
    _PAGE_MARGIN_BOTTOM,
    _PAGE_MARGIN_LEFT,
    _PAGE_MARGIN_RIGHT,
    _PAGE_MARGIN_TOP,
    DocumentPDFGenerator,
    _brand_accent,
    _brand_block,
    _brand_dark,
    _payment_details_rows,
    _text,
)

logger = logging.getLogger(__name__)

_INK = colors.HexColor("#1D1B22")
_SUB = colors.HexColor("#5E5A66")
_PAID_GREEN = colors.HexColor("#067647")
_OVERDUE = (colors.HexColor("#FDECEA"), colors.HexColor("#B42318"))
_NOT_DUE = (colors.HexColor("#E7EEFB"), colors.HexColor("#2453A6"))
_RADII = [6, 6, 6, 6]
_WIDTH = A4[0] - _PAGE_MARGIN_LEFT - _PAGE_MARGIN_RIGHT
#: A heading starts a new page unless this much is left for it and two rows.
_HEADING_ROOM = 40 * mm
#: An address longer than this is cut, so a panel can never outgrow the page.
_ADDRESS_LIMIT = 240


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
    address = _one_line(customer.address, customer.address2, customer.city)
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
        _one_line(vendor.address, vendor.city),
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
                currency=vendor.currency,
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
    buffer = io.BytesIO()
    template = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        # SimpleDocTemplate pads its frame by 6pt on every side.
        leftMargin=_PAGE_MARGIN_LEFT - 6,
        rightMargin=_PAGE_MARGIN_RIGHT - 6,
        topMargin=_PAGE_MARGIN_TOP - 6,
        bottomMargin=_PAGE_MARGIN_BOTTOM - 6,
        title=document.number,
    )
    story: list[Flowable] = [
        *_header(
            document.title, "Statement date", document.period_end, owner, logo_bytes
        ),
        _panels(document, owner),
    ]
    for section in document.sections:
        story += _section(document, section)
    story += [Spacer(1, 12 * mm), KeepTogether(_footer(document, owner))]
    template.build(story)
    pdf_bytes = buffer.getvalue()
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
        _heading("Account activity", f"All amounts in {section.currency}"),
        Spacer(1, 2 * mm),
        _activity_table(document, section),
    ]
    if section.open_rows:
        flow += [
            CondPageBreak(_HEADING_ROOM),
            Spacer(1, 8 * mm),
            _heading(document.open_title, _due_note(document, section)),
            Spacer(1, 2 * mm),
            _open_table(document, section),
        ]
    return flow


# Text


def _style(
    name: str,
    size: float = 8.5,
    *,
    bold: bool = False,
    colour: colors.Color = _INK,
    right: bool = False,
) -> ParagraphStyle:
    return ParagraphStyle(
        f"Soa{name}",
        fontName=_FONT_BOLD if bold else _FONT_REGULAR,
        fontSize=size,
        leading=size * 1.5,
        textColor=colour,
        alignment=TA_RIGHT if right else 0,
    )


_LABEL = _style("Label", 6.5, bold=True, colour=_SUB)
_LABEL_RIGHT = _style("LabelRight", 6.5, bold=True, colour=_SUB, right=True)
_NAME = _style("Name", 9.5, bold=True)
_BODY = _style("Body", 8, colour=_SUB)
_BODY_RIGHT = _style("BodyRight", 8, colour=_SUB, right=True)
_VALUE_RIGHT = _style("ValueRight", 8, right=True)
_HEAD = _style("Head", 6.5, bold=True)
_HEAD_RIGHT = _style("HeadRight", 6.5, bold=True, right=True)
_CELL = _style("Cell")
_CELL_RIGHT = _style("CellRight", right=True)
_CELL_BOLD = _style("CellBold", bold=True)
_CELL_BOLD_RIGHT = _style("CellBoldRight", bold=True, right=True)
_CELL_SUB = _style("CellSub", colour=_SUB)
_CELL_SUB_RIGHT = _style("CellSubRight", colour=_SUB, right=True)
_CELL_PAID_RIGHT = _style("CellPaidRight", colour=_PAID_GREEN, right=True)


def _money(value: Decimal) -> str:
    return f"{value:,.2f}"


def _day(value: date) -> str:
    return format_document_date(value, "%d %b %Y")


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _terms(days: int) -> str:
    return _count(days, "day") if days else "On receipt"


def _due_note(document: StatementDocument, section: StatementSection) -> str:
    """When the open documents fall due, for an account with payment terms."""
    if section.terms_days is None:
        return ""
    if section.terms_days == 0:
        return "Due on receipt"
    return f"Due {_terms(section.terms_days)} from {document.open_noun.lower()} date"


def _one_line(*parts: str | None) -> str:
    """Address parts, each possibly several lines, as one comma-separated line."""
    lines = [
        line.strip(" ,") for part in parts if part for line in str(part).splitlines()
    ]
    text = ", ".join(line for line in lines if line)
    return text if len(text) <= _ADDRESS_LIMIT else f"{text[:_ADDRESS_LIMIT]}…"


def _fit(text: str, width: float, style: ParagraphStyle) -> str:
    """Markup-safe ``text``, cut with an ellipsis to stay on one line."""
    text = " ".join(text.split())

    def too_wide(value: str) -> bool:
        return bool(stringWidth(value, style.fontName, style.fontSize) > width)

    if too_wide(text):
        while text and too_wide(f"{text}…"):
            text = text[:-1]
        text = f"{text.rstrip()}…"
    return _text(text)


# Colours


def _blend(
    colour: colors.Color, other: colors.Color, share_of_other: float
) -> colors.Color:
    return colors.linearlyInterpolatedColor(colour, other, 0, 1, share_of_other)


def _line_tint() -> colors.Color:
    """Borders and table headers: 9% of the primary colour."""
    return _blend(colors.white, _brand_dark(), 0.09)


def _panel_tint() -> colors.Color:
    """Panel fill: 3.5% of the primary colour."""
    return _blend(colors.white, _brand_dark(), 0.035)


# Sections


def _grid(
    data: list[list[Any]],
    widths: list[float],
    *commands: tuple[Any, ...],
    pad: tuple[float, float] = (0, 0),
    **table_args: Any,
) -> Table:
    """A table without ReportLab's default padding; ``pad`` is (x, y)."""
    table = Table(data, colWidths=widths, **table_args)
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), _FONT_REGULAR),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), pad[0]),
                ("RIGHTPADDING", (0, 0), (-1, -1), pad[0]),
                ("TOPPADDING", (0, 0), (-1, -1), pad[1]),
                ("BOTTOMPADDING", (0, 0), (-1, -1), pad[1]),
                *commands,
            ]
        )
    )
    return table


def _header(
    heading: str, date_label: str, day: date, owner: Any, logo_bytes: bytes | None
) -> list[Flowable]:
    logo = DocumentPDFGenerator._build_logo(logo_bytes)
    brand = [logo] if logo is not None else []
    brand.extend(_brand_block(owner, has_logo=logo is not None))
    title = [
        Paragraph(
            heading,
            _style("Title", 18, bold=True, colour=_brand_dark(), right=True),
        ),
        Paragraph(
            f'{date_label} <font color="{_INK.hexval()}">{_day(day)}</font>',
            _BODY_RIGHT,
        ),
    ]
    split = _WIDTH * 0.78
    return [
        _grid(
            [[brand, title]],
            [_WIDTH * 0.5, _WIDTH * 0.5],
            ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ),
        Spacer(1, 5 * mm),
        _grid(
            [["", ""]],
            [split, _WIDTH - split],
            ("BACKGROUND", (0, 0), (0, 0), _brand_dark()),
            ("BACKGROUND", (1, 0), (1, 0), _brand_accent()),
            rowHeights=[2],
        ),
        Spacer(1, 5 * mm),
    ]


def _panels(document: StatementDocument, owner: Any) -> Table:
    address = _one_line(
        getattr(owner, "location_watermark", None),
        getattr(owner, "address", None),
        getattr(owner, "city", None),
    )
    sender = [address, getattr(owner, "email", None)]
    details = [
        ("Statement no.", document.number),
        ("Account", document.account),
        ("Period", f"{_day(document.period_start)} - {_day(document.period_end)}"),
        (
            "Currency" if len(document.sections) == 1 else "Currencies",
            ", ".join(section.currency for section in document.sections),
        ),
    ]
    # Terms that differ by currency are above each list of open documents.
    terms = {section.terms_days for section in document.sections}
    if len(terms) == 1 and (days := terms.pop()) is not None:
        details.append(("Payment terms", _terms(days)))
    side, middle = _WIDTH * 0.31, _WIDTH * 0.31
    last = _WIDTH - side - middle
    inner = last - 20
    return _grid(
        [
            [
                [
                    Paragraph(document.party_label.upper(), _LABEL),
                    Paragraph(_text(document.party_name), _NAME),
                    *(Paragraph(_text(line), _BODY) for line in document.party_lines),
                ],
                [
                    Paragraph("FROM", _LABEL),
                    Paragraph(_text(getattr(owner, "full_name", "") or ""), _NAME),
                    *(Paragraph(_text(line), _BODY) for line in sender if line),
                ],
                [
                    Paragraph("STATEMENT DETAILS", _LABEL),
                    _grid(
                        [
                            [
                                Paragraph(label, _BODY),
                                Paragraph(_text(value), _VALUE_RIGHT),
                            ]
                            for label, value in details
                        ],
                        [inner * 0.34, inner * 0.66],
                    ),
                ],
            ]
        ],
        [side, middle, last],
        ("BACKGROUND", (0, 0), (-1, -1), _panel_tint()),
        ("BOX", (0, 0), (-1, -1), 0.75, _line_tint()),
        ("LINEBEFORE", (1, 0), (-1, -1), 0.75, _line_tint()),
        pad=(10, 8),
        cornerRadii=_RADII,
    )


def _summary_boxes(document: StatementDocument, section: StatementSection) -> Table:
    charges = sum(1 for row in section.rows if row.charge is not None)
    payments = len(section.rows) - charges
    opening_day, closing_day = _day(document.period_start), _day(document.period_end)

    def money(amount: Decimal) -> str:
        return f"{section.currency} {_money(amount)}"

    return _boxes(
        [
            ("Opening balance", money(section.opening), f"as at {opening_day}"),
            (
                document.charge_label,
                money(section.charged),
                _count(charges, document.charge_noun),
            ),
            ("Paid", money(section.paid), _count(payments, "payment")),
            (document.balance_label, money(section.closing), f"as at {closing_day}"),
        ]
    )


def _boxes(boxes: Sequence[tuple[str, str, str]]) -> Table:
    """``(label, figure, note)`` boxes side by side, the last one highlighted."""
    gap = 7.0
    width = (_WIDTH - (len(boxes) - 1) * gap) / len(boxes)
    cells: list[Any] = []
    for index, (label, figure, note) in enumerate(boxes):
        highlighted = index == len(boxes) - 1
        ink, muted = (
            (colors.white, _blend(_brand_dark(), colors.white, 0.8))
            if highlighted
            else (_INK, _SUB)
        )
        # A long amount shrinks to stay on one line.
        natural = stringWidth(figure, _FONT_BOLD, 11)
        size = min(11.0, 11.0 * (width - 20) / natural)
        fill = (
            [
                "HORIZONTAL",
                _brand_dark(),
                _blend(_brand_dark(), _brand_accent(), 0.45),
            ]
            if highlighted
            else colors.white
        )
        cells.append(
            _grid(
                [
                    [
                        [
                            Paragraph(
                                label.upper(),
                                _style("BoxLabel", 6.5, bold=True, colour=muted),
                            ),
                            Paragraph(
                                figure, _style("BoxValue", size, bold=True, colour=ink)
                            ),
                            *(
                                [Paragraph(note, _style("BoxNote", 7, colour=muted))]
                                if note
                                else []
                            ),
                        ]
                    ]
                ],
                [width],
                ("BACKGROUND", (0, 0), (-1, -1), fill),
                *(
                    ()
                    if highlighted
                    else (("BOX", (0, 0), (-1, -1), 0.75, _line_tint()),)
                ),
                pad=(10, 7),
                cornerRadii=_RADII,
            )
        )
        cells.append("")
    return _grid([cells[:-1]], [width, gap] * (len(boxes) - 1) + [width])


def _band(title: str) -> Table:
    """What starts the part of the statement in one currency."""
    return _grid(
        [[Paragraph(title, _style("Band", 11, bold=True, colour=_brand_dark()))]],
        [_WIDTH],
        ("LINEBELOW", (0, 0), (-1, -1), 1, _brand_dark()),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        spaceAfter=3 * mm,
    )


def _heading(title: str, note: str) -> Table:
    return _grid(
        [
            [
                Paragraph(
                    title, _style("Heading", 10, bold=True, colour=_brand_dark())
                ),
                Paragraph(note, _BODY_RIGHT),
            ]
        ],
        [_WIDTH * 0.6, _WIDTH * 0.4],
        ("LINEBEFORE", (0, 0), (0, 0), 2.5, _brand_accent()),
        ("LEFTPADDING", (0, 0), (0, 0), 8),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    )


def _rows_table(
    data: list[list[Any]], widths: list[float], *commands: tuple[Any, ...]
) -> Table:
    """The look both tables share; the header repeats on every page."""
    return _grid(
        data,
        widths,
        ("BACKGROUND", (0, 0), (-1, 0), _line_tint()),
        ("LINEBELOW", (0, 1), (-1, -1), 0.75, _line_tint()),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        *commands,
        pad=(7, 4.5),
        repeatRows=1,
    )


def _headings(*labels: str, right_from: int) -> list[Any]:
    return [
        Paragraph(label.upper(), _HEAD_RIGHT if index >= right_from else _HEAD)
        for index, label in enumerate(labels)
    ]


def _total_rule(row: int = -1) -> tuple[Any, ...]:
    return ("LINEABOVE", (0, row), (-1, row), 1, _INK)


def _closing_cell(amount: Decimal) -> Paragraph:
    return Paragraph(
        _money(amount),
        _style("Closing", 10, bold=True, colour=_brand_dark(), right=True),
    )


def _activity_table(document: StatementDocument, section: StatementSection) -> Table:
    widths = [_WIDTH * share for share in (0.15, 0.37, 0.16, 0.16, 0.16)]
    dash = Paragraph("—", _CELL_SUB_RIGHT)

    def amount(value: Decimal | None, style: ParagraphStyle) -> Paragraph:
        return dash if value is None else Paragraph(_money(value), style)

    def description(row: StatementRow) -> Paragraph:
        used = stringWidth(f"{row.reference}  ", _FONT_BOLD, _CELL.fontSize)
        note = _fit(row.note, widths[1] - 16 - used, _CELL)
        return Paragraph(
            f'<font name="{_FONT_BOLD}">{_text(row.reference)}</font> '
            f'<font color="{_SUB.hexval()}">{note}</font>',
            _CELL,
        )

    data = [
        _headings(
            "Date",
            "Description",
            document.charge_label,
            "Paid",
            "Balance",
            right_from=2,
        ),
        [
            Paragraph(_day(document.period_start), _CELL_SUB),
            Paragraph("Opening balance", _CELL_SUB),
            dash,
            dash,
            Paragraph(_money(section.opening), _CELL_SUB_RIGHT),
        ],
        *(
            [
                Paragraph(_day(row.date), _CELL),
                description(row),
                amount(row.charge, _CELL_RIGHT),
                amount(row.paid, _CELL_PAID_RIGHT),
                Paragraph(_money(row.balance), _CELL_RIGHT),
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
            Paragraph(_money(section.charged), _CELL_BOLD_RIGHT),
            Paragraph(_money(section.paid), _CELL_BOLD_RIGHT),
            _closing_cell(section.closing),
        ]
    )
    return _rows_table(data, widths, ("SPAN", (0, -1), (1, -1)), _total_rule())


class _Status(Flowable):
    """The Overdue / Not yet due pill, then "of <total>" when part-paid."""

    def __init__(self, row: StatementOpenRow) -> None:
        super().__init__()
        self._label = "Overdue" if row.overdue else "Not yet due"
        self._fill, self._ink = _OVERDUE if row.overdue else _NOT_DUE
        self._of = f"of {_money(row.total)}" if row.balance < row.total else ""

    def wrap(
        self, available_width: float, available_height: float
    ) -> tuple[float, float]:
        return available_width, 11

    def draw(self) -> None:
        pill = stringWidth(self._label, _FONT_BOLD, 7) + 12
        self.canv.setFillColor(self._fill)
        self.canv.roundRect(0, 0, pill, 11, 5.5, stroke=0, fill=1)
        self.canv.setFillColor(self._ink)
        self.canv.setFont(_FONT_BOLD, 7)
        self.canv.drawString(6, 3.2, self._label)
        self.canv.setFillColor(_SUB)
        self.canv.setFont(_FONT_REGULAR, 7.5)
        self.canv.drawString(pill + 6, 3.2, self._of)


def _open_table(document: StatementDocument, section: StatementSection) -> Table:
    noun = document.open_noun
    data = [
        _headings(
            noun, f"{noun} date", "Due date", "Status", "Outstanding", right_from=4
        ),
        *(
            [
                Paragraph(_text(row.reference), _CELL_BOLD),
                Paragraph(_day(row.issued), _CELL),
                Paragraph(_day(row.due_date), _CELL),
                _Status(row),
                Paragraph(_money(row.balance), _CELL_RIGHT),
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
                Paragraph(_money(-section.credit), _CELL_PAID_RIGHT),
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
            _total_rule(),
        ]
    widths = [_WIDTH * share for share in (0.21, 0.16, 0.16, 0.31, 0.16)]
    return _rows_table(data, widths, *commands)


def _balance_note(section: StatementSection) -> str:
    if section.overdue > 0:
        return f"of which {section.currency} {_money(section.overdue)} is overdue"
    return "in credit, nothing to pay" if section.closing < 0 else ""


def _footer(document: StatementDocument, owner: Any) -> Table:
    lines = [
        f"{label}: {value}"
        for label, value in _payment_details_rows(
            getattr(owner, "payment_details", None)
            if document.show_payment_details
            else None
        )
        if value
    ] or [getattr(owner, "email", None) or ""]
    size = 14 if len(document.sections) == 1 else 11
    value = _style("FooterValue", size, bold=True, colour=_brand_dark(), right=True)
    # One figure for each currency: they are never added up.
    figures = [
        Paragraph(text, style)
        for section in document.sections
        for text, style in (
            (f"{section.currency} {_money(section.closing)}", value),
            (_balance_note(section), _BODY_RIGHT),
        )
    ]
    return _grid(
        [
            [
                [
                    Paragraph(_text(document.footer_label.upper()), _LABEL),
                    *(Paragraph(_text(line), _BODY) for line in lines),
                ],
                [
                    Paragraph(document.balance_label.upper(), _LABEL_RIGHT),
                    *figures,
                ],
            ]
        ],
        [_WIDTH * 0.5, _WIDTH * 0.5],
        ("BACKGROUND", (0, 0), (-1, -1), _panel_tint()),
        ("BOX", (0, 0), (-1, -1), 0.75, _line_tint()),
        pad=(12, 10),
        cornerRadii=_RADII,
    )
