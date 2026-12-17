"""The A4 quotation, invoice, purchase order and expense (handoff §6).

``build_document_pdf`` draws the layout from a ``PrintedDocument``, which says
what each kind of document prints; the functions named after a document fill
it. Amounts are the stored ones: nothing is priced again here.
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
from reportlab.platypus import Flowable, KeepTogether, Paragraph, Spacer, Table

from app.common.document_format import currency_label
from app.common.pdf_layout import (
    BODY_INK,
    FONT_BOLD,
    FONT_REGULAR,
    RADII,
    SUB,
    WIDTH,
    SpacedText,
    accent_colour,
    blend,
    boxes,
    brand_block,
    build_document,
    count,
    day,
    escape,
    escape_lines,
    fit,
    gradient,
    grid,
    headings,
    line_tint,
    middle_colour,
    money,
    one_line,
    page_footer,
    panel_tint,
    payment_lines,
    percent,
    rows_table,
    shrink_to,
    statement_header,
    text_style,
)
from app.constants.enums import (
    DiscountType,
    ProductKind,
    SalesQuoteBilling,
    TaxType,
)

logger = logging.getLogger(__name__)

_TAX_LABELS = {
    TaxType.VAT_16: "VAT 16%",
    TaxType.VAT_8: "VAT 8%",
    TaxType.PETROLEUM_VAT_13: "VAT 13%",
    TaxType.PETROLEUM_VAT_8: "VAT 8%",
    TaxType.VAT_0: "Zero-rated",
    TaxType.EXEMPT: "Exempt",
    TaxType.NO_TAX: "No tax",
}

_SALES_QUOTE_TERMS = (
    "Prices exclude VAT. Subscriptions run for 12 months from activation; "
    "annual billing is invoiced in advance."
)


@dataclass(frozen=True, slots=True)
class Party:
    """Who a document is for, or where its goods go."""

    label: str
    name: str
    lines: Sequence[str]


@dataclass(frozen=True, slots=True)
class PrintedLine:
    name: str
    description: str
    quantity: Decimal
    unit_price: Decimal
    amount: Decimal
    #: Follows the name in regular type, such as how a licence is billed.
    qualifier: str = ""
    tax: str = ""


@dataclass(frozen=True, slots=True)
class Summary:
    """The coloured bar that sums a document up above its lines."""

    label: str
    title: str
    more: str
    figures: Sequence[tuple[str, str]]
    note: str


@dataclass(frozen=True, slots=True)
class PrintedDocument:
    """Everything the layout prints."""

    title: str
    number: str
    details: Sequence[tuple[str, str]]
    parties: Sequence[Party]
    currency: str
    lines: Sequence[PrintedLine]
    totals: Sequence[tuple[str, str]]
    total: Decimal
    #: What was paid since and what is left, below the total.
    after_total: Sequence[tuple[str, str]] = ()
    summary: Summary | None = None
    notes_title: str = "Notes / Terms"
    notes: Sequence[str] = ()


# What each document prints


def invoice_pdf(
    invoice: Any, owner: Any = None, logo_bytes: bytes | None = None
) -> bytes:
    """PDF bytes for an invoice, with how to pay it."""
    quote = getattr(invoice, "source_quote", None)
    payment = payment_lines(owner)
    document = _sale(
        invoice,
        owner,
        title="Invoice",
        number=invoice.invoice_reference,
        party_label="Bill to",
        details=[
            ("Customer Ref", getattr(invoice, "rfq_number", None)),
            ("Invoice Number", invoice.invoice_reference),
            ("Invoice Date", day(invoice.transaction_date)),
            ("Due Date", day(invoice.due_date)),
            ("Quote", quote.quote_reference if quote else None),
        ],
        payment="\n".join(["Payment Information", *payment]) if payment else "",
        after_total=_paid(invoice, "Balance due"),
    )
    return build_document_pdf(document, owner=owner, logo_bytes=logo_bytes)


def quote_pdf(quote: Any, owner: Any = None, logo_bytes: bytes | None = None) -> bytes:
    """PDF bytes for a quote. How to pay comes later, with the invoice."""
    document = _sale(
        quote,
        owner,
        title="Quotation",
        number=quote.quote_reference,
        party_label="Prepared for",
        details=[
            ("Reference", getattr(quote, "rfq_rfp_number", None)),
            ("Quote Number", quote.quote_reference),
            ("Quote Date", day(quote.transaction_date)),
            ("Valid Until", day(quote.due_date)),
        ],
    )
    return build_document_pdf(document, owner=owner, logo_bytes=logo_bytes)


def purchase_order_pdf(
    order: Any, owner: Any = None, logo_bytes: bytes | None = None
) -> bytes:
    """PDF bytes for a purchase order, as sent to the vendor.

    An order is a commitment, so it shows no payments or balance.
    """
    reference = order.po_reference
    parties = [_vendor_party(order.vendor)]
    if owner is not None:
        address = owner.location_watermark or owner.address or ""
        parties.append(
            Party(
                "Deliver to",
                owner.full_name or "",
                [*(line.strip(" ,") for line in address.splitlines()), owner.city],
            )
        )
    document = PrintedDocument(
        title="Purchase order",
        number=reference,
        details=[
            ("PO Number", reference),
            ("Order Date", day(order.order_date)),
            ("Deliver By", day(order.delivery_date) if order.delivery_date else ""),
            ("Vendor Quote", order.vendor_reference or ""),
        ],
        parties=parties,
        currency=order.currency,
        lines=_lines(order),
        totals=_totals(order),
        total=order.total,
        notes=[
            order.notes or "",
            order.terms_and_conditions or "",
            f"Please quote {reference} on your invoice and delivery note.",
            _pin_line(order, owner),
        ],
    )
    return build_document_pdf(document, owner=owner, logo_bytes=logo_bytes)


def expense_pdf(
    expense: Any, owner: Any = None, logo_bytes: bytes | None = None
) -> bytes:
    """PDF bytes for an expense, the organisation's own record of a bill."""
    document = PrintedDocument(
        title="Expense",
        number=expense.expense_reference,
        details=[
            ("Expense Number", expense.expense_reference),
            ("Date", day(expense.expense_date)),
            ("Due Date", day(expense.due_date) if expense.due_date else ""),
            ("Vendor Invoice", expense.vendor_reference or ""),
            ("Purchase Order", expense.po_reference or ""),
            ("Category", expense.category or ""),
        ],
        parties=[_vendor_party(expense.vendor)],
        currency=expense.currency,
        lines=_lines(expense),
        totals=_totals(expense),
        total=expense.total_due,
        after_total=_paid(expense, "Balance owed"),
        notes_title="Notes",
        notes=[expense.notes or ""],
    )
    return build_document_pdf(document, owner=owner, logo_bytes=logo_bytes)


def sales_quote_pdf(
    quote: Any, owner: Any = None, logo_bytes: bytes | None = None
) -> bytes:
    """PDF bytes for a Sales Desk quote: a year of licences, and services."""
    company = quote.deal.company
    rep = quote.deal.owner
    licences = [line for line in quote.lines if line.kind == ProductKind.SEAT]
    main = (licences or quote.lines)[0]
    total = quote.annual_total + quote.one_off_total
    discounts = quote.list_total - total

    totals = [("Annual recurring", money(quote.annual_total))]
    if discounts:
        totals = [
            ("List price", money(quote.list_total)),
            ("Discounts", f"-{money(discounts)}"),
            *totals,
        ]
    if quote.one_off_total:
        totals.append(("One-off services", money(quote.one_off_total)))

    figures = []
    if licences:
        seats = sum(line.quantity for line in licences)
        annual = any(line.billing == SalesQuoteBilling.ANNUAL for line in licences)
        figures = [
            (f"{seats:,}", "user licence" if seats == 1 else "user licences"),
            ("12 months" if annual else "Monthly", ""),
        ]
    document = PrintedDocument(
        title="Quotation",
        number=quote.quote_number,
        details=[
            ("Quote Number", quote.quote_number),
            ("Quote Date", day(quote.quote_date)),
            ("Valid Until", day(quote.valid_until)),
            ("Prepared By", f"{rep.first_name} {rep.last_name}".strip() if rep else ""),
        ],
        parties=[
            Party(
                "Prepared for",
                company.name,
                [
                    f"Attn: {company.contact}" if company.contact else "",
                    company.email or "",
                    f"Tenant {company.tenant_domain}" if company.tenant_domain else "",
                ],
            )
        ],
        currency=quote.currency,
        lines=[_licence_line(line, quote.annual_discount_pct) for line in quote.lines],
        totals=totals,
        total=total,
        summary=Summary(
            label="Licence quotation" if licences else "Quotation",
            title=main.product_name,
            more="",
            figures=figures,
            note="excl. VAT",
        ),
        notes=[quote.notes or "", _SALES_QUOTE_TERMS, _pin_line(quote, owner)],
    )
    return build_document_pdf(document, owner=owner, logo_bytes=logo_bytes)


def _licence_line(line: Any, annual_discount: Decimal) -> PrintedLine:
    """A stored Sales Desk line. A licence's rate is for a user for the year."""
    qualifier, description, unit = "", "One-off service", line.unit_price
    if line.kind == ProductKind.SEAT:
        unit = line.line_total / line.quantity
        if line.billing == SalesQuoteBilling.ANNUAL:
            qualifier = "annual"
            description = "12-month annual commitment, per user"
            if annual_discount:
                description += f" · {percent(annual_discount)}% annual discount"
        else:
            qualifier = "monthly"
            description = "Billed monthly, per user"
    if line.discount_pct:
        description += f" · {percent(line.discount_pct)}% additional discount"
    return PrintedLine(
        name=line.product_name,
        qualifier=qualifier,
        description=description,
        quantity=Decimal(line.quantity),
        unit_price=unit,
        amount=line.line_total,
    )


def vendor_card_pdf(
    *,
    title: str,
    vendor: Any,
    period_start: date,
    period_end: date,
    items: Sequence[Any],
    totals: dict[str, Any],
    currency: str,
    split_labels: tuple[str, str] = ("Paid", "Pending"),
    owner: Any = None,
    logo_bytes: bytes | None = None,
) -> bytes:
    """PDF bytes for one card of a vendor: its orders, payments or bills."""

    def figure(key: str) -> str:
        return f"{currency} {money(totals.get(key, Decimal(0)))}"

    cell, strong = text_style("CardCell"), text_style("CardStrong", bold=True)
    amount = text_style("CardAmount", right=True)
    rows = [headings("Reference", "Date", "Status", "Amount", right_from=3)]
    for item in items:
        state = str(item.payment_state).replace("_", " ").capitalize()
        rows.append(
            [
                Paragraph(escape(item.ref_no or ""), strong),
                Paragraph(day(item.transaction_date), cell),
                Paragraph(escape(state), cell),
                Paragraph(money(item.amount), amount),
            ]
        )
    sender = getattr(owner, "full_name", None) or ""
    contact = [_address(owner), getattr(owner, "email", None) or ""]
    period = f"{day(period_start)} - {day(period_end)}"
    story: list[Flowable] = [
        *statement_header(title, "Period ending", period_end, owner, logo_bytes),
        grid(
            [
                [
                    _party_block(Party("Vendor", vendor.vendor_name, [period])),
                    _party_block(Party("From", sender, contact)),
                ]
            ],
            [WIDTH / 2, WIDTH / 2],
            ("RIGHTPADDING", (0, 0), (0, 0), 14),
        ),
        Spacer(1, 6 * mm),
        boxes(
            [
                (split_labels[0], figure("paid_total"), ""),
                (split_labels[1], figure("pending_total"), ""),
                ("Total", figure("total"), count(totals.get("count", 0), "record")),
            ]
        ),
        Spacer(1, 7 * mm),
        rows_table(rows, [WIDTH * share for share in (0.34, 0.2, 0.24, 0.22)]),
    ]
    return build_document(
        story, title=title, footer=page_footer(title, _footer_name(owner))
    )


# Shared by several of them


def _sale(
    sale: Any,
    owner: Any,
    *,
    title: str,
    number: str,
    party_label: str,
    details: Sequence[tuple[str, str | None]],
    payment: str = "",
    after_total: Sequence[tuple[str, str]] = (),
) -> PrintedDocument:
    """What an invoice and a quote have in common."""
    customer = sale.customer
    name = customer.display_name
    people = (getattr(customer, f"{part}_name", None) for part in ("first", "last"))
    contact = " ".join(filter(None, people))
    pin = getattr(customer, "vat_number", None)
    address = one_line(
        *(getattr(customer, part, None) for part in ("address", "address2", "city"))
    )
    lines = _lines(sale)
    others = len(lines) - 1
    return PrintedDocument(
        title=title,
        number=number,
        details=[(label, value or "") for label, value in details],
        parties=[
            Party(
                party_label,
                name,
                [
                    f"Attn: {contact}" if contact and contact != name else "",
                    address,
                    f"KRA PIN {pin}" if pin else "",
                ],
            )
        ],
        currency=sale.currency,
        lines=lines,
        totals=_totals(sale),
        total=sale.total_due,
        after_total=after_total,
        summary=Summary(
            label=title,
            title=lines[0].name if lines else "—",
            more=f"and {count(others, 'more item')}" if others > 0 else "",
            figures=[
                (money(sale.subtotal - _discount(sale)), "before VAT"),
                (money(sale.tax_total), _vat_label(sale)),
            ],
            note="incl. VAT",
        ),
        notes=[
            sale.notes or "",
            getattr(sale, "terms_and_conditions", None) or "",
            payment,
            _pin_line(sale, owner),
        ],
    )


def _vendor_party(vendor: Any) -> Party:
    pin = getattr(vendor, "tax_id_pin", None)
    return Party(
        "Vendor",
        vendor.vendor_name,
        [one_line(vendor.address, vendor.city), f"KRA PIN {pin}" if pin else ""],
    )


def _address(owner: Any) -> str:
    parts = ("location_watermark", "address", "city")
    return one_line(*(getattr(owner, part, None) for part in parts))


def _lines(document: Any) -> list[PrintedLine]:
    items = document.line_items
    # One tax for the whole document is in the totals; several are named.
    mixed = len({item.tax_type for item in items}) > 1
    return [
        PrintedLine(
            name=item.item_name,
            description=item.description or "",
            quantity=item.quantity,
            unit_price=item.unit_price,
            amount=item.line_total,
            tax=_TAX_LABELS[TaxType(item.tax_type)] if mixed else "",
        )
        for item in items
    ]


def _vat_label(document: Any) -> str:
    """``VAT (16%)``, or ``VAT`` when lines are taxed at different rates."""
    if getattr(document, "vat_enabled", False) and document.vat_rate:
        rate = Decimal(str(document.vat_rate)) * 100
    else:
        taxed = document.subtotal - _discount(document)
        if not taxed or len({item.tax_type for item in document.line_items}) > 1:
            return "VAT"
        rate = round(document.tax_total / taxed * 100, 1)
    return f"VAT ({percent(rate)}%)" if rate else "VAT"


def _discount(document: Any) -> Decimal:
    return getattr(document, "discount_value", None) or Decimal(0)


def _totals(document: Any) -> list[tuple[str, str]]:
    rows = [("Subtotal", money(document.subtotal))]
    if discount := _discount(document):
        # A fixed discount has no percentage to show.
        fixed = getattr(document, "discount_type", None) == DiscountType.AMOUNT
        share = None if fixed else document.discount_percentage
        label = f"Discount ({percent(share)}%)" if share else "Discount"
        rows.append((label, f"-{money(discount)}"))
    rows.append((_vat_label(document), money(document.tax_total)))
    return rows


def _paid(document: Any, balance_label: str) -> list[tuple[str, str]]:
    """What was paid so far and what is left, once something was paid."""
    paid = getattr(document, "amount_paid", None)
    if not paid:
        return []
    return [
        ("Paid", f"-{money(paid)}"),
        (balance_label, money(document.balance_due)),
    ]


def _pin_line(document: Any, owner: Any) -> str:
    """The organisation's tax PIN: the one kept on the document if it has one."""
    pin = getattr(document, "vat_compliance_ref", None) or getattr(
        owner, "tax_pin", None
    )
    return f"KRA PIN: {pin}" if pin else ""


def _footer_name(owner: Any) -> str:
    name = getattr(owner, "full_name", None) or ""
    return name if len(name) <= 80 else f"{name[:79]}…"


# The layout


_TITLE = text_style(
    "Title", 19.5, colour=colors.HexColor("#26232C"), right=True, leading=1.1
)
_SENDER_NAME = text_style("SenderName", 8.5, bold=True, right=True)
_SENDER = text_style("Sender", 7.8, colour=SUB, right=True)
_PARTY_NAME = text_style("PartyName", 9.75, bold=True)
_PARTY_LINE = text_style("PartyLine", 8.25, colour=BODY_INK)
_DETAIL_LABEL = text_style("DetailLabel", 8.25, bold=True, right=True)
_DETAIL = text_style("Detail", 8.25, colour=BODY_INK)
_HEAD = text_style("ItemHead", 6.8, bold=True)
_HEAD_RIGHT = text_style("ItemHeadRight", 6.8, bold=True, right=True)
_CELL = text_style("Item", 9)
_CELL_RIGHT = text_style("ItemRight", 9, right=True)
_CELL_SUB = text_style("ItemSub", 9, colour=SUB)
_DESCRIPTION = text_style("ItemDescription", 8.4, colour=SUB)
_TOTAL_LABEL = text_style("TotalLabel", 9, bold=True, right=True)
_TOTAL_VALUE = text_style("TotalValue", 9, right=True)
_NOTES_TITLE = text_style("NotesTitle", 10, bold=True)
_NOTES = text_style("Notes", 8.8, colour=BODY_INK, leading=1.6)
# Half the width, like the reference, and free to run on to the next page.
_NOTES.rightIndent = WIDTH * 0.42
_NOTES.spaceAfter = 3
_NOTES_TITLE.keepWithNext = 1

_AMOUNT_WIDTH = 35 * mm
_TOTALS_WIDTH = WIDTH * 0.44


def build_document_pdf(
    document: PrintedDocument, owner: Any = None, logo_bytes: bytes | None = None
) -> bytes:
    """PDF bytes for any document with lines and a total."""
    story: list[Flowable] = [
        _header(document.title, owner, logo_bytes),
        Spacer(1, 6 * mm),
        grid(
            [[""]],
            [WIDTH],
            ("LINEABOVE", (0, 0), (-1, 0), 0.75, line_tint()),
            rowHeights=[5.5 * mm],
        ),
        _parties(document),
        Spacer(1, 7 * mm),
    ]
    if document.summary is not None:
        story += [_summary_bar(document, document.summary), Spacer(1, 6.5 * mm)]
    story += [
        _items(document),
        Spacer(1, 6.5 * mm),
        KeepTogether(_total_block(document)),
    ]
    if notes := [note for note in document.notes if note.strip()]:
        story += [Spacer(1, 9 * mm), Paragraph(document.notes_title, _NOTES_TITLE)]
        story += [Paragraph(escape_lines(note), _NOTES) for note in notes]
    pdf_bytes = build_document(
        story,
        title=document.number,
        footer=page_footer(document.number, _footer_name(owner), first_page=False),
    )
    logger.info("Generated %s PDF (%d bytes)", document.title.lower(), len(pdf_bytes))
    return pdf_bytes


def _header(title: str, owner: Any, logo_bytes: bytes | None) -> Table:
    phone = getattr(owner, "phone", None)
    website = getattr(owner, "website", None) or ""
    contact = [
        f"Tel: {phone}" if phone else "",
        getattr(owner, "email", None) or "",
        website.removeprefix("https://").removeprefix("http://").rstrip("/"),
    ]
    sender = [
        (getattr(owner, "full_name", None), _SENDER_NAME),
        (_address(owner), _SENDER),
        (" · ".join(filter(None, contact)), _SENDER),
    ]
    left = WIDTH * 0.45
    return grid(
        [
            [
                brand_block(owner, logo_bytes, left),
                [
                    SpacedText(title.upper(), _TITLE, 0.26),
                    Spacer(1, 2 * mm),
                    *(Paragraph(escape(text), style) for text, style in sender if text),
                ],
            ]
        ],
        [left, WIDTH - left],
    )


def _party_block(party: Party) -> list[Flowable]:
    label = text_style("PartyLabel", 6.75, bold=True, colour=accent_colour())
    return [
        SpacedText(party.label.upper(), label, 0.2),
        Spacer(1, 1 * mm),
        Paragraph(escape(party.name), _PARTY_NAME),
        *(Paragraph(escape(line), _PARTY_LINE) for line in party.lines if line),
    ]


def _parties(document: PrintedDocument) -> Table:
    """Who it is for on the left, its number and dates on the right."""
    details = [(label, value) for label, value in document.details if value]
    label_width, value_width = 30 * mm, 33 * mm
    parties = len(document.parties)
    each = (WIDTH - label_width - value_width) / parties
    numbers = grid(
        [
            [Paragraph(f"{label}:", _DETAIL_LABEL), Paragraph(escape(value), _DETAIL)]
            for label, value in details
        ],
        [label_width, value_width],
        ("LEFTPADDING", (1, 0), (1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    )
    return grid(
        [[*(_party_block(party) for party in document.parties), numbers]],
        [*([each] * parties), label_width + value_width],
        ("RIGHTPADDING", (0, 0), (parties - 1, 0), 5 * mm),
    )


def _total_label(document: PrintedDocument) -> str:
    return f"Total ({currency_label(document.currency, {})})"


def _summary_bar(document: PrintedDocument, summary: Summary) -> Table:
    white, pale = colors.white, blend(middle_colour(), colors.white, 0.8)
    title = text_style("BarTitle", 9.4, bold=True, colour=white)
    label = text_style("BarLabel", 6, bold=True, colour=pale)
    label_right = text_style("BarLabelR", 6, bold=True, colour=pale, right=True)
    right = WIDTH * 0.34
    left = WIDTH - right
    total = money(document.total)
    size = shrink_to(total, right - 24, 12.5)
    name = fit(summary.title, left - (110 if summary.more else 30), title)
    if summary.more:
        name += f' <font name="{FONT_REGULAR}" color="{pale.hexval()}">'
        name += f"{summary.more}</font>"
    about: list[Flowable] = [
        SpacedText(summary.label.upper(), label, 0.2),
        Paragraph(name, title),
    ]
    if summary.figures:
        about.append(_figures(summary.figures, pale))
    amount = [
        SpacedText(_total_label(document).upper(), label_right, 0.2),
        Paragraph(
            total, text_style("BarTotal", size, bold=True, colour=white, right=True)
        ),
        Paragraph(summary.note, text_style("BarNote", 6.8, colour=pale, right=True)),
    ]
    return grid(
        [[about, amount]],
        [left, right],
        # One background across both cells, or each gets its own gradient.
        ("BACKGROUND", (0, 0), (-1, -1), gradient(middle_colour(), accent_colour())),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        pad=(12, 7),
        cornerRadii=RADII,
    )


def _figures(figures: Sequence[tuple[str, str]], pale: colors.Color) -> Table:
    """``135,000.00 before VAT | 21,600.00 VAT (16%)``."""
    style = text_style("BarFigure", 7.2, colour=pale)

    def width(value: str, label: str) -> float:
        bold = stringWidth(value, FONT_BOLD, style.fontSize)
        return float(bold + stringWidth(f" {label}", FONT_REGULAR, style.fontSize) + 22)

    def cell(value: str, label: str) -> Paragraph:
        white = colors.white.hexval()
        return Paragraph(
            f'<font name="{FONT_BOLD}" color="{white}">{value}</font> {label}', style
        )

    return grid(
        [[cell(value, label) for value, label in figures]],
        [width(value, label) for value, label in figures],
        ("LINEBEFORE", (0, 0), (-1, -1), 1.5, pale),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        hAlign="LEFT",
    )


def _items(document: PrintedDocument) -> Table:
    currency = currency_label(document.currency, {})
    taxed = any(line.tax for line in document.lines)
    # The tax column takes its room from the amounts, not the description.
    money_width = _AMOUNT_WIDTH - (6 * mm if taxed else 0)
    columns: list[tuple[str, float, ParagraphStyle]] = [
        ("", 9 * mm, _HEAD),
        ("Description", 0, _HEAD),
        ("Qty", 18 * mm, _HEAD_RIGHT),
        (f"Unit rate ({currency})", money_width, _HEAD_RIGHT),
        *([("Tax", 20 * mm, _HEAD)] if taxed else []),
        (f"Amount ({currency})", money_width, _HEAD_RIGHT),
    ]
    widths = [width for _, width, _ in columns]
    widths[1] = WIDTH - sum(widths)
    rows: list[list[Any]] = [
        [SpacedText(label.upper(), style, 0.12) for label, _, style in columns]
    ]
    for number, line in enumerate(document.lines, 1):
        name = f'<font name="{FONT_BOLD}">{escape(line.name)}</font>'
        if line.qualifier:
            name += f" · {line.qualifier}"
        about = [Paragraph(name, _CELL)]
        if line.description:
            about.append(Paragraph(escape_lines(line.description), _DESCRIPTION))
        rate = money(line.unit_price) if line.unit_price else "Included"
        rows.append(
            [
                Paragraph(str(number), _CELL_SUB),
                about,
                Paragraph(f"{line.quantity.normalize():,f}", _CELL_RIGHT),
                Paragraph(rate, _CELL_RIGHT),
                *([Paragraph(line.tax, _DESCRIPTION)] if taxed else []),
                Paragraph(money(line.amount), _CELL_RIGHT),
            ]
        )
    return rows_table(
        rows,
        widths,
        ("VALIGN", (0, 1), (-1, -1), "TOP"),
        pad=(8, 8),
    )


def _total_block(document: PrintedDocument) -> Table:
    white = colors.white
    label = text_style("GrandLabel", 10.5, bold=True, colour=white)
    total = money(document.total)
    size = shrink_to(total, _AMOUNT_WIDTH - 18, 10.5)
    amount = text_style("Grand", size, bold=True, colour=white, right=True)

    def rows(figures: Sequence[tuple[str, str]]) -> list[list[Paragraph]]:
        return [
            [Paragraph(name, _TOTAL_LABEL), Paragraph(value, _TOTAL_VALUE)]
            for name, value in figures
        ]

    at = len(document.totals)
    return grid(
        [
            *rows(document.totals),
            [Paragraph(_total_label(document), label), Paragraph(total, amount)],
            *rows(document.after_total),
        ],
        [_TOTALS_WIDTH - _AMOUNT_WIDTH, _AMOUNT_WIDTH],
        ("BACKGROUND", (0, 0), (-1, -1), panel_tint()),
        ("LINEBELOW", (0, 0), (-1, -1), 0.75, line_tint()),
        ("BACKGROUND", (0, at), (-1, at), gradient(middle_colour())),
        ("BACKGROUND", (1, at), (1, at), blend(middle_colour(), colors.black, 0.2)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        pad=(9, 5.5),
        hAlign="RIGHT",
    )
