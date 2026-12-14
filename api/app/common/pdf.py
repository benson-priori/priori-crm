"""
PDF generation for invoices, quotes and purchase orders using ReportLab.

Deep module: small interface (generate_invoice_pdf / generate_quote_pdf /
generate_purchase_order_pdf), concentrated implementation behind it.
"""

import io
import logging
from datetime import date
from decimal import Decimal
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Frame,
    Image,
    PageTemplate,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.common.document_format import (
    currency_label,
    current_document_format,
    format_document_date,
)
from app.common.reporting_time import reporting_date
from app.constants.countries import country_name
from app.lib.config import settings

logger = logging.getLogger(__name__)

# Logo is constrained to this height in the header; width scales to preserve
# the source aspect ratio.
# Logo box, sized to the 2-3 inch letterhead convention. Height binds for wide
# wordmarks, width for tall marks; _build_logo scales by min() either way.
_LOGO_MAX_HEIGHT_MM = 34
_LOGO_MAX_WIDTH_MM = 72

# Colors
_INK = colors.HexColor("#333333")
_PURE_BLACK = colors.black
_MUTED_LABEL = colors.HexColor("#817d7d")
_PRIORI_BLUE = colors.HexColor("#2C1A54")
_PRIORI_PURPLE = colors.HexColor("#912b90")
_TABLE_LINE = colors.HexColor("#E3E3E3")
# Thin grey rule separating the sender block from the recipient block.
_HEADER_RULE = colors.HexColor("#D4D4D4")
_LINK_BLUE = colors.HexColor("#1155CC")
_PRIORI_LIGHT_PURPLE = colors.HexColor("#DAA3C8")
_PRIORI_LIGHT_FILL = colors.HexColor("#F5EDF4")


# The organisation's document colours (Settings > Colours). Each falls back to
# the original palette above when the organisation kept the defaults, so an
# untouched organisation renders exactly as before.


def _mix_with_white(hex_colour: str, share: float) -> colors.Color:
    base = colors.HexColor(hex_colour)
    return colors.Color(
        base.red * share + (1 - share),
        base.green * share + (1 - share),
        base.blue * share + (1 - share),
    )


def _brand_dark() -> colors.Color:
    """Table header fill (white text on it)."""
    header = current_document_format().header_colour
    return colors.HexColor(header) if header else _PRIORI_BLUE


def _brand_accent() -> colors.Color:
    """Statement summary header fill (white text on it)."""
    accent = current_document_format().accent_colour
    return colors.HexColor(accent) if accent else _PRIORI_PURPLE


def _brand_tint() -> colors.Color:
    """Highlighted row fill."""
    accent = current_document_format().accent_colour
    return _mix_with_white(accent, 0.35) if accent else _PRIORI_LIGHT_PURPLE


def _brand_fill() -> colors.Color:
    """Light panel fill."""
    accent = current_document_format().accent_colour
    return _mix_with_white(accent, 0.08) if accent else _PRIORI_LIGHT_FILL


# Page geometry, shared by every builder in this module so the documents
# cannot drift apart. 12mm clears the printable margin of a typical printer.
_PAGE_MARGIN_LEFT = 12 * mm
_PAGE_MARGIN_RIGHT = 12 * mm
_PAGE_MARGIN_TOP = 14 * mm
_PAGE_MARGIN_BOTTOM = 14 * mm

# Brand typeface. ReportLab embeds fonts from disk, so the TTFs are vendored in
# app/common/fonts/ (see the README there). Falls back to Helvetica when they
# are absent: a missing font must never take out invoice rendering.
_FONT_DIR = Path(__file__).parent / "fonts"
_FONT_REGULAR = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"


def _register_brand_fonts() -> tuple[str, str]:
    """Register Poppins if the TTFs are vendored; else keep Helvetica."""
    faces = {"Poppins": "Poppins-Regular.ttf", "Poppins-Bold": "Poppins-Bold.ttf"}
    missing = [f for f in faces.values() if not (_FONT_DIR / f).is_file()]
    if missing:
        logger.info(
            "Poppins not vendored (%s); PDFs render in Helvetica. "
            "See app/common/fonts/README.md",
            ", ".join(missing),
        )
        return "Helvetica", "Helvetica-Bold"
    try:
        for name, filename in faces.items():
            pdfmetrics.registerFont(TTFont(name, str(_FONT_DIR / filename)))
    except Exception:
        logger.exception("Failed to register Poppins; falling back to Helvetica")
        return "Helvetica", "Helvetica-Bold"
    return "Poppins", "Poppins-Bold"


_FONT_REGULAR, _FONT_BOLD = _register_brand_fonts()

# 9pt is the print equivalent of the design's 12px (12px at 96dpi).
_BODY_PT = 9
# Address lines are discrete facts stacked together, not prose, so they get
# more leading than a paragraph would.
_ADDRESS_LEADING = 15

# Shared by the items table and the totals block so the Rate column edge and
# the totals labels stay on one vertical line.
_QTY_COL_MM = 20
_RATE_COL_MM = 25
_AMOUNT_COL_MM = 30
# The label column is measured against this, so a mismatch wraps a label.
_TOTALS_CELL_PADDING = 8

# Reusable styles
_STYLES = getSampleStyleSheet()
# Styles inheriting from Normal would otherwise render in ReportLab's stock
# Helvetica, leaving stray glyphs among the Poppins ones.
_STYLES["Normal"].fontName = _FONT_REGULAR
_STYLES["BodyText"].fontName = _FONT_REGULAR
_LINE_SPACING = 10.75

_TITLE_STYLE = ParagraphStyle(
    "DocTitle",
    parent=_STYLES["Normal"],
    fontName=_FONT_REGULAR,
    fontSize=23,
    textColor=_PURE_BLACK,
    alignment=TA_RIGHT,
    leading=25,
)
_SUB_STYLE = ParagraphStyle(
    "DocSub",
    parent=_STYLES["Normal"],
    fontSize=_BODY_PT,
    leading=14,
    textColor=_INK,
)
_LABEL_STYLE = ParagraphStyle(
    "DocLabel",
    parent=_SUB_STYLE,
    fontName=_FONT_BOLD,
    fontSize=_BODY_PT,
    textColor=_PURE_BLACK,
)
_SECTION_LABEL_STYLE = ParagraphStyle(
    "SectionLabel",
    parent=_SUB_STYLE,
    fontName=_FONT_BOLD,
    textColor=_MUTED_LABEL,
    leading=18,
)
_BODY_STYLE = ParagraphStyle(
    "DocBody",
    parent=_STYLES["Normal"],
    fontSize=_BODY_PT,
    leading=15,
    textColor=_INK,
)
_ITEM_STYLE = ParagraphStyle(
    "ItemDesc",
    parent=_STYLES["Normal"],
    fontSize=_BODY_PT,
    leading=14,
    textColor=_INK,
)
_ITEM_NUM_STYLE = ParagraphStyle(
    "ItemNum",
    parent=_ITEM_STYLE,
    alignment=TA_RIGHT,
)
_ITEM_HEADER_STYLE = ParagraphStyle(
    "ItemHeader",
    parent=_STYLES["Normal"],
    fontSize=_BODY_PT,
    textColor=colors.white,
)
_ITEM_HEADER_CENTER_STYLE = ParagraphStyle(
    "ItemHeaderCenter",
    parent=_ITEM_HEADER_STYLE,
    alignment=TA_CENTER,
)
_ITEM_HEADER_RIGHT_STYLE = ParagraphStyle(
    "ItemHeaderRight",
    parent=_ITEM_HEADER_STYLE,
    alignment=TA_RIGHT,
)

_META_VAL_STYLE = ParagraphStyle("MetaVal", parent=_SUB_STYLE, alignment=TA_RIGHT)
_IQ_STYLE = ParagraphStyle("IQ", parent=_ITEM_NUM_STYLE, alignment=TA_CENTER)
_TOTAL_LBL_STYLE = ParagraphStyle("TotalLbl", parent=_SUB_STYLE, alignment=TA_RIGHT)
# Only the TOTAL row is bold, so the eye lands on the figure that matters.
_TOTAL_LBL_BOLD_STYLE = ParagraphStyle(
    "TotalLblBold", parent=_TOTAL_LBL_STYLE, fontName=_FONT_BOLD
)
_VAL_STYLE = ParagraphStyle("Val", parent=_SUB_STYLE, alignment=TA_RIGHT)
_VAL_BOLD_STYLE = ParagraphStyle(
    "ValBold", parent=_SUB_STYLE, fontName=_FONT_BOLD, alignment=TA_RIGHT
)
_SUMMARY_VAL_STYLE = ParagraphStyle("SummaryVal", parent=_SUB_STYLE, alignment=TA_RIGHT)
_STMT_NUM_STYLE = ParagraphStyle("StmtNum", parent=_ITEM_STYLE, alignment=TA_RIGHT)

# --- party blocks (sender top-right, recipient below-left) --------------------
_SENDER_NAME_STYLE = ParagraphStyle(
    "SenderName",
    parent=_STYLES["Normal"],
    fontName=_FONT_BOLD,
    fontSize=_BODY_PT,
    leading=_ADDRESS_LEADING,
    alignment=TA_RIGHT,
    textColor=_PURE_BLACK,
)
_SENDER_LINE_STYLE = ParagraphStyle(
    "SenderLine",
    parent=_SENDER_NAME_STYLE,
    fontName=_FONT_REGULAR,
    textColor=_INK,
)
_RECIPIENT_LABEL_STYLE = ParagraphStyle(
    "RecipientLabel",
    parent=_STYLES["Normal"],
    fontName=_FONT_BOLD,
    fontSize=_BODY_PT,
    leading=_ADDRESS_LEADING,
    textColor=_MUTED_LABEL,
)
_RECIPIENT_NAME_STYLE = ParagraphStyle(
    "RecipientName",
    parent=_RECIPIENT_LABEL_STYLE,
    textColor=_PURE_BLACK,
)
_RECIPIENT_LINE_STYLE = ParagraphStyle(
    "RecipientLine",
    parent=_RECIPIENT_NAME_STYLE,
    fontName=_FONT_REGULAR,
    textColor=_INK,
)
_CLOSING_LBL_STYLE = ParagraphStyle("ClosingLbl", parent=_SUB_STYLE, alignment=TA_RIGHT)
_CLOSING_VAL_STYLE = ParagraphStyle(
    "ClosingVal", parent=_SUB_STYLE, fontName=_FONT_BOLD, alignment=TA_RIGHT
)


def _split_lines(value) -> list[str]:
    """Split a possibly multi-line text field (e.g. a free-text address
    block) into individual non-empty lines for separate Paragraphs."""
    if not value:
        return []
    return [ln.strip() for ln in str(value).splitlines() if ln.strip()]


def _city_country_line(party) -> str | None:
    """The "Nairobi, Kenya" line that closes an address block.

    City is optional on both the owner profile and a vendor, so this degrades
    to the country alone, and to nothing when neither is set. The country is
    spelled out because records store the alpha-2 code.
    """
    city = (getattr(party, "city", None) or "").strip()
    country = country_name(getattr(party, "country", None))
    parts = [p for p in (city, country) if p]
    return ", ".join(parts) if parts else None


def _address_lines(value) -> list[str]:
    """Split a stored address into the lines the author typed.

    Only newlines break a line. An earlier version also split on commas and
    packed the parts into a fixed number of lines, which meant guessing where
    an address should break: "Chiromo Road, The Mirage, 5th Floor, Tower 2"
    can reasonably be two lines or three, and no rule got every address right.

    Rendering it as typed makes the layout the author's to control, which is
    also what makes the on-screen address and the printed one agree.
    """
    return _split_lines(value)


def _clickable(url: str) -> str:
    """Render a URL as a clickable link for a Paragraph.

    Stored websites are usually bare hosts ("priori.co.ke"); a PDF link
    annotation needs a scheme or the viewer will not make it active, so one
    is added for the href while the visible text stays as typed.
    """
    href = url if "://" in url else f"https://{url}"
    return f'<link href="{href}" color="{_LINK_BLUE.hexval()}">{url}</link>'


def _sender_block(owner) -> list:
    """Sender (owner) block for the top right, under the document title.

    Conventional letter order, every line conditional on having a value:

        Company name
        Street / building
        City, postal code, region
        Country
                            <- gap
        email
        phone
        Tax PIN
                            <- gap
        website (clickable)

    The gaps are what stop this reading as one crowded column: the address
    identifies *where*, the next group identifies *how to reach*, and the
    website is a separate affordance. Address lines come from _address_lines,
    so a comma-separated address lays out like a written one.
    """
    if owner is None:
        return []

    flow: list = []
    name = getattr(owner, "full_name", None) or settings.APP_NAME
    flow.append(Paragraph(str(name), _SENDER_NAME_STYLE))

    # Order follows the reference document: street, email, postal box, then
    # city and country. location_watermark holds the street address and
    # address the postal line, which is why they are not adjacent.
    #
    # Phone, tax PIN and website are absent by design. The tax PIN appears
    # against the VAT line in the totals, where it qualifies the charge.
    for line in _address_lines(getattr(owner, "location_watermark", None)):
        flow.append(Paragraph(line, _SENDER_LINE_STYLE))

    email = getattr(owner, "email", None)
    if email:
        flow.append(Paragraph(str(email), _SENDER_LINE_STYLE))

    for line in _address_lines(getattr(owner, "address", None)):
        flow.append(Paragraph(line, _SENDER_LINE_STYLE))

    city_country = _city_country_line(owner)
    if city_country:
        flow.append(Paragraph(city_country, _SENDER_LINE_STYLE))

    return flow


def _recipient_block(label: str, name: str, party) -> list:
    """Recipient block for the left, below the separating rule.

    Name and postal address only, deliberately not their phone or email. This
    is the addressee block of a letter: it answers "who is this document for
    and where do they sit", and the contact channels the sender might use are
    already on file in the app. Keeping it to two facts is what stops it
    competing with the sender block opposite.
    """
    flow: list = [
        Paragraph(label, _RECIPIENT_LABEL_STYLE),
        Paragraph(str(name), _RECIPIENT_NAME_STYLE),
    ]
    if party is None:
        return flow

    for line in _address_lines(getattr(party, "address", None)):
        flow.append(Paragraph(line, _RECIPIENT_LINE_STYLE))

    city_country = _city_country_line(party)
    if city_country:
        flow.append(Paragraph(city_country, _RECIPIENT_LINE_STYLE))

    return flow


_BRAND_NAME_STYLE = ParagraphStyle(
    "BrandName",
    parent=_STYLES["Normal"],
    fontName=_FONT_BOLD,
    fontSize=14,
    leading=17,
    textColor=_PURE_BLACK,
)
_BRAND_TAGLINE_STYLE = ParagraphStyle(
    "BrandTagline",
    parent=_STYLES["Normal"],
    fontSize=_BODY_PT,
    leading=_ADDRESS_LEADING,
    textColor=_MUTED_LABEL,
)


def _text(value) -> str:
    """Plain text made safe for a Paragraph, which reads its input as markup."""
    return xml_escape(str(value))


def _brand_block(owner, has_logo: bool) -> list:
    """Name and tagline under (or instead of) the logo, top left.

    The short document name stands in for a missing logo, so a document is
    never anonymous at the top; with a logo it is printed only when set.
    """
    if owner is None:
        return []
    flow: list = []
    name = getattr(owner, "document_name", None)
    if not name and not has_logo:
        name = getattr(owner, "full_name", None)
    if name:
        flow.append(Paragraph(_text(name), _BRAND_NAME_STYLE))
    tagline = getattr(owner, "tagline", None)
    if tagline:
        flow.append(Paragraph(_text(tagline), _BRAND_TAGLINE_STYLE))
    return flow


def _payment_details_rows(details: dict | None) -> list[tuple[str, str]]:
    """Label/value rows for how to pay, M-Pesa first (most invoices in Kenya
    are paid by phone). Empty when nothing is set."""
    rows: list[tuple[str, str]] = []
    mpesa = (details or {}).get("mpesa") or {}
    if mpesa.get("paybill"):
        rows.append(("M-Pesa paybill", mpesa["paybill"]))
        rows.append(("Account no.", mpesa.get("account") or ""))
        if mpesa.get("name"):
            rows.append(("Name", mpesa["name"]))
    bank = (details or {}).get("bank") or {}
    if bank.get("account_number"):
        bank_line = ", ".join(
            p for p in (bank.get("bank_name"), bank.get("branch")) if p
        )
        rows.append(("Bank", bank_line))
        rows.append(("Account name", bank.get("account_name") or ""))
        rows.append(
            ("Account no.", f"{bank['account_number']} ({bank.get('currency', '')})")
        )
        if bank.get("swift_code"):
            rows.append(("SWIFT", bank["swift_code"]))
    return rows


def _payment_details_block(details: dict | None, content_width: float) -> list:
    """The "How to pay" section on an invoice (never on a quote)."""
    rows = _payment_details_rows(details)
    if not rows:
        return []
    table = Table(
        [
            [
                Paragraph(_text(label), _LABEL_STYLE),
                Paragraph(_text(value), _BODY_STYLE),
            ]
            for label, value in rows
        ],
        colWidths=[35 * mm, content_width - 35 * mm],
    )
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    return [
        Spacer(1, 10 * mm),
        Paragraph("How to pay", _SECTION_LABEL_STYLE),
        Spacer(1, 3 * mm),
        table,
    ]


_CURRENCY_SYMBOLS = {"USD": "$", "KES": "Ksh"}


def _money_with_symbol(amount, currency: str | None) -> str:
    """Format an amount with its currency symbol, e.g. "$1,908.43".

    Falls back to the ISO code for a currency with no symbol mapped, which
    still reads correctly ("CHF 1,908.43"), better than dropping it and
    leaving a bare number whose currency the reader has to infer.
    """
    code = (currency or "").upper()
    symbol = currency_label(code, _CURRENCY_SYMBOLS)
    joiner = "" if symbol and not symbol.isalpha() else " "
    return f"{symbol}{joiner}{amount:,.2f}".strip()


def _totals_table(
    rows: list[tuple[str, str]],
    *,
    content_width: float,
    amount_col: float,
) -> Table:
    """Totals block: labels right-aligned, amounts in the Amount column.

    ``rows`` is (label, amount) with the TOTAL last. Only that final row is
    bold, subtotal, discount and VAT are supporting figures, and bolding
    everything left nothing emphasised.

    Alignment is the point of the geometry here: the label column ends exactly
    where the items table's Rate column ends, so the right edge of the Rate
    header, every rate in the item rows, and every totals label sit on one
    invisible vertical line, with the amounts on a second. That is what makes
    the block scannable rather than merely right-ish.

    The label column is measured from the widest label rather than filling the
    page, so the rules above and below the total span exactly the labels and
    their values. A rule running the full page width would underline empty
    space and read as a section divider instead of as arithmetic.
    """

    # Measured in the style each label is actually drawn in: the last row is
    # bold, and the totals styles do not inherit _BODY_PT. Measuring against
    # the wrong size makes the column narrower than its own content.
    def _label_width(index: int, label: str) -> float:
        style = _TOTAL_LBL_BOLD_STYLE if index == len(rows) - 1 else _TOTAL_LBL_STYLE
        return pdfmetrics.stringWidth(f"{label}:", style.fontName, style.fontSize)

    widest = max(_label_width(i, label) for i, (label, _) in enumerate(rows))
    label_col = min(widest + _TOTALS_CELL_PADDING + 2, content_width - amount_col)
    data = [
        [
            Paragraph(f"{label}:", _TOTAL_LBL_BOLD_STYLE if last else _TOTAL_LBL_STYLE),
            Paragraph(amount, _VAL_BOLD_STYLE if last else _VAL_STYLE),
        ]
        for label, amount, last in (
            (lbl, amt, index == len(rows) - 1) for index, (lbl, amt) in enumerate(rows)
        )
    ]
    # Right-aligned so it sits under the Amount column whatever the width.
    table = Table(data, colWidths=[label_col, amount_col], hAlign="RIGHT")
    total_row = len(data) - 1
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                # The amount column's right padding matches the items table's,
                # so the figures line up with the Amount column above them.
                ("RIGHTPADDING", (0, 0), (0, -1), _TOTALS_CELL_PADDING),
                ("RIGHTPADDING", (1, 0), (1, -1), _TOTALS_CELL_PADDING),
                # Row spacing to match the address blocks, the totals were the
                # most cramped part of the document.
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LINEABOVE", (0, total_row), (-1, total_row), 1, _TABLE_LINE),
                ("LINEBELOW", (0, total_row), (-1, total_row), 2, _TABLE_LINE),
            ]
        )
    )
    return table


def _items_table(line_items, content_width: float) -> Table:
    """The line-item table, identical on every document that has one.

    Four columns: Item Description, Qty, Rate, Amount. Invoices and quotes
    previously rendered seven (line number, item, description, qty, unit price,
    tax, total) in a full-grid table with striped rows, while purchase orders
    used these four; side by side they did not look like the same system.

    Description is appended to the item name in parentheses rather than given
    its own column: it is usually a short qualifier, and a dedicated column
    that is empty on half the rows costs width the item name needs.

    NOTE: the per-line tax column is deliberately gone. Tax is stated once in
    the totals ("VAT 16% (PIN)"), which is what the design calls for and is
    correct while a document carries a single rate. A document mixing tax
    types per line would no longer show that distinction here.
    """
    header = [
        Paragraph("Item Description", _ITEM_HEADER_STYLE),
        Paragraph("Qty", _ITEM_HEADER_CENTER_STYLE),
        Paragraph("Rate", _ITEM_HEADER_CENTER_STYLE),
        Paragraph("Amount", _ITEM_HEADER_RIGHT_STYLE),
    ]
    rows = [header]
    for item in line_items:
        description = getattr(item, "description", None)
        label = (
            f"{item.item_name} ({description})" if description else str(item.item_name)
        )
        rows.append(
            [
                Paragraph(label, _ITEM_STYLE),
                Paragraph(f"{item.quantity:,.2f}", _IQ_STYLE),
                Paragraph(f"{item.unit_price:,.2f}", _IQ_STYLE),
                Paragraph(f"{item.line_total:,.2f}", _ITEM_NUM_STYLE),
            ]
        )

    table = Table(
        rows,
        colWidths=[
            content_width - (_QTY_COL_MM + _RATE_COL_MM + _AMOUNT_COL_MM) * mm,
            _QTY_COL_MM * mm,
            _RATE_COL_MM * mm,
            _AMOUNT_COL_MM * mm,
        ],
        repeatRows=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _brand_dark()),
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, _TABLE_LINE),
                # Heavier rule under the last item closes the list off, so the
                # totals beneath read as a separate block.
                ("LINEBELOW", (0, -1), (-1, -1), 2, _TABLE_LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (3, 0), (3, -1), 8),
            ]
        )
    )
    return table


def _header_rule(content_width: float) -> Table:
    """The thin grey line between the sender block and the recipient block."""
    rule = Table([[""]], colWidths=[content_width], rowHeights=[0.4])
    rule.setStyle(
        TableStyle(
            [
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, _HEADER_RULE),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                # Even an empty string cell allocates a font resource, which
                # pulled Helvetica into a document that is otherwise all
                # Poppins. Costs nothing to name it.
                ("FONTNAME", (0, 0), (-1, -1), _FONT_REGULAR),
            ]
        )
    )
    return rule


class DocumentPDFGenerator:
    """Generate branded PDF documents for invoices and quotes."""

    # public interface

    def generate_invoice_pdf(self, invoice, owner=None, logo_bytes=None) -> bytes:
        """Return PDF bytes for an invoice ORM object.

        ``owner`` is an optional OwnerInfo DTO (built from the document's
        immutable snapshot for issued invoices, or the live profile). When
        omitted, the header falls back to ``settings.APP_NAME``. ``logo_bytes``
        is the optional logo image binary embedded in the header.
        """
        return self._build_pdf(
            owner=owner,
            logo_bytes=logo_bytes,
            doc_type="INVOICE",
            reference=invoice.invoice_reference,
            number=invoice.invoice_number,
            customer=invoice.customer,
            transaction_date=invoice.transaction_date,
            due_date=invoice.due_date,
            currency=invoice.currency,
            line_items=invoice.line_items,
            subtotal=invoice.subtotal,
            discount_type=invoice.discount_type,
            discount_amount=invoice.discount_amount,
            discount_percentage=invoice.discount_percentage,
            tax_total=invoice.tax_total,
            total_due=invoice.total_due,
            amount_paid=getattr(invoice, "amount_paid", Decimal("0.00")),
            balance_due=getattr(invoice, "balance_due", None),
            notes=invoice.notes,
            terms_and_conditions=getattr(invoice, "terms_and_conditions", None),
            vat_enabled=getattr(invoice, "vat_enabled", False),
            vat_rate=getattr(invoice, "vat_rate", None),
            vat_compliance_ref=getattr(invoice, "vat_compliance_ref", None),
            payment_details=getattr(owner, "payment_details", None),
        )

    def generate_quote_pdf(self, quote, owner=None, logo_bytes=None) -> bytes:
        """Return PDF bytes for a quote ORM object (optional OwnerInfo header)."""
        return self._build_pdf(
            owner=owner,
            logo_bytes=logo_bytes,
            doc_type="QUOTE",
            reference=quote.quote_reference,
            number=quote.quote_number,
            customer=quote.customer,
            transaction_date=quote.transaction_date,
            due_date=quote.due_date,
            currency=quote.currency,
            line_items=quote.line_items,
            subtotal=quote.subtotal,
            discount_type=quote.discount_type,
            discount_amount=quote.discount_amount,
            discount_percentage=quote.discount_percentage,
            tax_total=quote.tax_total,
            total_due=quote.total_due,
            amount_paid=Decimal("0.00"),
            balance_due=None,
            notes=quote.notes,
            terms_and_conditions=getattr(quote, "terms_and_conditions", None),
            vat_enabled=getattr(quote, "vat_enabled", False),
            vat_rate=getattr(quote, "vat_rate", None),
            vat_compliance_ref=getattr(quote, "vat_compliance_ref", None),
        )

    def generate_purchase_order_pdf(
        self, purchase_order, owner=None, logo_bytes=None, include_balance=False
    ) -> bytes:
        """Return PDF bytes for a purchase-order ORM object.

        Vendor-facing document. Distinct from the customer-facing
        invoice/quote layout: it renders a "Vendor Address:" block, the
        "PURCHASE ORDER" label, an Item | Description | Qty | Rate | Amount
        table and a Sub Total / VAT / TOTAL summary (no discount in v1).
        "Rate" and "Amount" are display labels for unit_price / line_total.
        Excludes any edit controls, action buttons or attachments list.

        ``include_balance`` selects the variant: False renders the ORIGINAL
        document (TOTAL only, no payments); True renders the CURRENT /
        statement document, appending Amount Paid + Balance Due rows. The
        two share the same builder so the layouts can never drift.

        ``owner`` is an optional OwnerInfo DTO (the PO's immutable snapshot
        when sent, else the live profile for a Draft preview); ``logo_bytes``
        is the optional header logo binary.
        """
        return self._build_purchase_order_pdf(
            owner=owner,
            logo_bytes=logo_bytes,
            purchase_order=purchase_order,
            include_balance=include_balance,
        )

    def generate_customer_statement_pdf(
        self,
        statement,
        owner=None,
        logo_bytes: bytes | None = None,
    ) -> bytes:
        """Return PDF bytes for a customer statement of accounts."""

        def get(obj, key, default=None):
            if isinstance(obj, dict):
                return obj.get(key, default)
            return getattr(obj, key, default)

        def money(value) -> Decimal:
            if isinstance(value, Decimal):
                return value
            return Decimal(str(value or "0.00"))

        customer = get(statement, "customer")
        summary = get(statement, "summary")
        transactions = get(statement, "transactions", [])

        currency = get(customer, "currency", "") or ""
        customer_name = (
            get(customer, "company_name")
            or f"{get(customer, 'first_name', '')} {get(customer, 'last_name', '')}".strip()
            or get(customer, "email")
            or "Customer"
        )

        buf = io.BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=_PAGE_MARGIN_LEFT,
            rightMargin=_PAGE_MARGIN_RIGHT,
            topMargin=_PAGE_MARGIN_TOP,
            bottomMargin=_PAGE_MARGIN_BOTTOM,
        )
        doc.addPageTemplates(
            [
                PageTemplate(
                    id="normal",
                    frames=[
                        Frame(
                            doc.leftMargin,
                            doc.bottomMargin,
                            doc.width,
                            doc.height,
                            leftPadding=0,
                            rightPadding=0,
                            topPadding=0,
                            bottomPadding=0,
                            id="normal",
                        )
                    ],
                )
            ]
        )

        content_width = doc.width
        elements: list = []

        owner_name = getattr(owner, "full_name", None) or settings.APP_NAME
        elements.extend(
            self._document_header(
                owner=owner,
                logo_bytes=logo_bytes,
                title="STATEMENT OF ACCOUNTS",
                content_width=content_width,
            )
        )

        period_start = get(statement, "period_start")
        period_end = get(statement, "period_end")

        period_text = ""
        if period_start and period_end:
            period_text = (
                f"{format_document_date(period_start, '%b %d, %Y')} - "
                f"{format_document_date(period_end, '%b %d, %Y')}"
            )

        rule_table = Table([[""]], colWidths=[content_width])
        rule_table.setStyle(
            TableStyle([("LINEBELOW", (0, 0), (-1, 0), 1.25, _PURE_BLACK)])
        )
        elements.append(rule_table)
        elements.append(Spacer(1, 8 * mm))

        customer_cell: list = [
            Paragraph("To", _SECTION_LABEL_STYLE),
            Spacer(1, 2),
            Paragraph(str(customer_name), _LABEL_STYLE),
        ]

        for field in (get(customer, "phone"), get(customer, "email")):
            for line in _split_lines(field):
                customer_cell.append(Paragraph(line, _BODY_STYLE))

        summary_rows = [
            [
                Paragraph("Opening Balance", _BODY_STYLE),
                Paragraph(
                    f"{currency} {money(get(summary, 'opening_balance')):,.2f}",
                    _SUMMARY_VAL_STYLE,
                ),
            ],
            [
                Paragraph("Invoiced Amount", _BODY_STYLE),
                Paragraph(
                    f"{currency} {money(get(summary, 'invoiced_amount')):,.2f}",
                    _SUMMARY_VAL_STYLE,
                ),
            ],
            [
                Paragraph("Amount Paid", _BODY_STYLE),
                Paragraph(
                    f"{currency} {money(get(summary, 'amount_paid')):,.2f}",
                    _SUMMARY_VAL_STYLE,
                ),
            ],
            [
                Paragraph("Balance Due", _LABEL_STYLE),
                Paragraph(
                    f"{currency} {money(get(summary, 'balance_due')):,.2f}",
                    _VAL_BOLD_STYLE,
                ),
            ],
        ]

        right_cell: list = []
        if period_text:
            right_cell.append(Paragraph(period_text, _META_VAL_STYLE))
            right_cell.append(Spacer(1, 4 * mm))
        right_cell.append(Paragraph("ACCOUNT SUMMARY", _SECTION_LABEL_STYLE))

        summary_table = Table(summary_rows, colWidths=[48 * mm, 42 * mm])
        summary_table.setStyle(
            TableStyle(
                [
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("BACKGROUND", (0, 0), (-1, 2), _brand_accent()),
                    ("LINEBELOW", (0, 0), (-1, 2), 0.5, colors.white),
                    ("LINEABOVE", (0, -1), (-1, -1), 1, _brand_dark()),
                    ("TOPPADDING", (0, -1), (-1, -1), 8),
                ]
            )
        )

        right_cell.append(summary_table)

        intro_table = Table(
            [[customer_cell, right_cell]],
            colWidths=[content_width - 90 * mm, 90 * mm],
            hAlign="LEFT",
        )
        intro_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        if period_text:
            elements.append(Paragraph(period_text, _META_VAL_STYLE))
            elements.append(Spacer(1, 4 * mm))

        elements.append(intro_table)
        elements.append(Spacer(1, 10 * mm))

        rows = [
            [
                Paragraph("Date", _ITEM_HEADER_STYLE),
                Paragraph("Details", _ITEM_HEADER_STYLE),
                Paragraph("Amount", _ITEM_HEADER_RIGHT_STYLE),
                Paragraph("Payment", _ITEM_HEADER_RIGHT_STYLE),
                Paragraph("Balance", _ITEM_HEADER_RIGHT_STYLE),
            ]
        ]

        for tx in transactions:
            tx_date = get(tx, "date")
            date_str = format_document_date(tx_date, "%b %d, %Y")

            rows.append(
                [
                    Paragraph(date_str, _ITEM_STYLE),
                    Paragraph(str(get(tx, "description", "")), _ITEM_STYLE),
                    Paragraph(f"{money(get(tx, 'amount')):,.2f}", _STMT_NUM_STYLE),
                    Paragraph(f"{money(get(tx, 'payment')):,.2f}", _STMT_NUM_STYLE),
                    Paragraph(f"{money(get(tx, 'balance')):,.2f}", _STMT_NUM_STYLE),
                ]
            )

        stmt_table = Table(
            rows,
            colWidths=[
                28 * mm,
                content_width - 118 * mm,
                30 * mm,
                30 * mm,
                30 * mm,
            ],
            repeatRows=1,
        )
        row_style = [
            ("BACKGROUND", (0, 0), (-1, 0), _brand_dark()),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, _TABLE_LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ]

        for i in range(1, len(rows)):
            if i % 2 == 0:
                row_style.append(("BACKGROUND", (0, i), (-1, i), _brand_tint()))
        stmt_table.setStyle(TableStyle(row_style))

        elements.append(stmt_table)
        elements.append(Spacer(1, 6 * mm))

        balance_rows = [
            [
                Paragraph("Balance Due", _CLOSING_LBL_STYLE),
                Paragraph(
                    f"{currency} {money(get(summary, 'balance_due')):,.2f}",
                    _CLOSING_VAL_STYLE,
                ),
            ]
        ]

        balance_table = Table(
            [[Spacer(1, 1), Table(balance_rows, colWidths=[35 * mm, 35 * mm])]],
            colWidths=[content_width - 70 * mm, 70 * mm],
        )
        balance_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )

        elements.append(balance_table)
        elements.append(Spacer(1, 10 * mm))

        if currency:
            elements.append(Paragraph(f"<i>Currency: {currency}</i>", _SUB_STYLE))
        elements.append(Spacer(1, 2 * mm))
        elements.append(
            Paragraph(
                f"<i>Please remit payment to {owner_name} within 30 days of "
                f"invoice date. Contact {get(customer, 'email') or ''} with any queries.</i>",
                _SUB_STYLE,
            )
        )

        doc.build(elements)
        pdf_bytes = buf.getvalue()
        buf.close()

        logger.info(
            "Generated customer statement PDF: %s (%d bytes)",
            customer_name,
            len(pdf_bytes),
        )

        return pdf_bytes

    def generate_vendor_statement_pdf(
        self,
        statement,
        owner=None,
        logo_bytes: bytes | None = None,
    ) -> bytes:
        """Return PDF bytes for a vendor statement of accounts."""

        def get(obj, key, default=None):
            if isinstance(obj, dict):
                return obj.get(key, default)
            return getattr(obj, key, default)

        def money(value) -> Decimal:
            if isinstance(value, Decimal):
                return value
            return Decimal(str(value or "0.00"))

        def tx_date(tx):
            return get(tx, "date") or get(tx, "transaction_date")

        def tx_details(tx) -> str:
            description = str(get(tx, "description", "") or "").strip()
            reference = str(get(tx, "reference", "") or "").strip()
            detail = str(get(tx, "detail", "") or "").strip()

            title = " ".join(part for part in (description, reference) if part)
            if detail:
                return f"{title} ({detail})" if title else detail
            return title

        vendor = get(statement, "vendor")
        summary = get(statement, "summary")
        transactions = get(statement, "transactions", [])

        currency = get(vendor, "currency", "") or ""
        vendor_name = get(vendor, "vendor_name") or get(vendor, "email") or "Vendor"

        buf = io.BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=_PAGE_MARGIN_LEFT,
            rightMargin=_PAGE_MARGIN_RIGHT,
            topMargin=_PAGE_MARGIN_TOP,
            bottomMargin=_PAGE_MARGIN_BOTTOM,
        )
        doc.addPageTemplates(
            [
                PageTemplate(
                    id="normal",
                    frames=[
                        Frame(
                            doc.leftMargin,
                            doc.bottomMargin,
                            doc.width,
                            doc.height,
                            leftPadding=0,
                            rightPadding=0,
                            topPadding=0,
                            bottomPadding=0,
                            id="normal",
                        )
                    ],
                )
            ]
        )

        content_width = doc.width
        elements: list = []

        owner_name = getattr(owner, "full_name", None) or settings.APP_NAME
        period_start = get(statement, "period_start")
        period_end = get(statement, "period_end")
        period_text = ""
        if period_start and period_end:
            period_text = (
                f"{format_document_date(period_start, '%b %d, %Y')} - "
                f"{format_document_date(period_end, '%b %d, %Y')}"
            )

        elements.extend(
            self._document_header(
                owner=owner,
                logo_bytes=logo_bytes,
                title="STATEMENT OF ACCOUNTS",
                subtitle=period_text or None,
                content_width=content_width,
            )
        )

        vendor_cell: list = [
            Paragraph("To", _SECTION_LABEL_STYLE),
            Spacer(1, 2),
            Paragraph(str(vendor_name), _LABEL_STYLE),
        ]

        for field in (
            get(vendor, "phone_primary"),
            get(vendor, "phone_secondary"),
            get(vendor, "email"),
        ):
            for line in _split_lines(field):
                vendor_cell.append(Paragraph(line, _BODY_STYLE))

        summary_rows = [
            [
                Paragraph("Opening Balance", _BODY_STYLE),
                Paragraph(
                    f"{currency} {money(get(summary, 'opening_balance')):,.2f}",
                    _SUMMARY_VAL_STYLE,
                ),
            ],
            [
                Paragraph("Invoiced Amount", _BODY_STYLE),
                Paragraph(
                    f"{currency} {money(get(summary, 'invoiced_amount')):,.2f}",
                    _SUMMARY_VAL_STYLE,
                ),
            ],
            [
                Paragraph("Amount Paid", _BODY_STYLE),
                Paragraph(
                    f"{currency} {money(get(summary, 'amount_paid')):,.2f}",
                    _SUMMARY_VAL_STYLE,
                ),
            ],
            [
                Paragraph("Balance Due", _LABEL_STYLE),
                Paragraph(
                    f"{currency} {money(get(summary, 'balance_due')):,.2f}",
                    _VAL_BOLD_STYLE,
                ),
            ],
        ]

        right_cell: list = []
        summary_header = Table(
            [
                [
                    Paragraph(
                        "ACCOUNT SUMMARY",
                        ParagraphStyle(
                            "SummaryHeader",
                            parent=_STYLES["Normal"],
                            fontName=_FONT_BOLD,
                            fontSize=_BODY_PT,
                            textColor=colors.white,
                            alignment=TA_CENTER,
                        ),
                    )
                ]
            ],
            colWidths=[90 * mm],
        )
        summary_header.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), _brand_accent()),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        right_cell.append(summary_header)

        summary_table = Table(summary_rows, colWidths=[48 * mm, 42 * mm])
        summary_table.setStyle(
            TableStyle(
                [
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("BACKGROUND", (0, 0), (-1, 2), _brand_fill()),
                    ("LINEBELOW", (0, 0), (-1, 2), 0.5, colors.white),
                    ("LINEABOVE", (0, -1), (-1, -1), 1, _brand_dark()),
                    ("TOPPADDING", (0, -1), (-1, -1), 8),
                ]
            )
        )

        right_cell.append(summary_table)

        intro_table = Table(
            [[vendor_cell, right_cell]],
            colWidths=[content_width - 90 * mm, 90 * mm],
            hAlign="LEFT",
        )
        intro_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )

        elements.append(intro_table)
        elements.append(Spacer(1, 12))

        rows = [
            [
                Paragraph("Date", _ITEM_HEADER_STYLE),
                Paragraph("Details", _ITEM_HEADER_STYLE),
                Paragraph("Amount", _ITEM_HEADER_RIGHT_STYLE),
                Paragraph("Payment", _ITEM_HEADER_RIGHT_STYLE),
                Paragraph("Balance", _ITEM_HEADER_RIGHT_STYLE),
            ]
        ]

        for tx in transactions:
            row_date = tx_date(tx)
            date_str = format_document_date(row_date, "%b %d, %Y")

            rows.append(
                [
                    Paragraph(date_str, _ITEM_STYLE),
                    Paragraph(tx_details(tx), _ITEM_STYLE),
                    Paragraph(f"{money(get(tx, 'amount')):,.2f}", _STMT_NUM_STYLE),
                    Paragraph(f"{money(get(tx, 'payment')):,.2f}", _STMT_NUM_STYLE),
                    Paragraph(f"{money(get(tx, 'balance')):,.2f}", _STMT_NUM_STYLE),
                ]
            )

        stmt_table = Table(
            rows,
            colWidths=[28 * mm, content_width - 118 * mm, 30 * mm, 30 * mm, 30 * mm],
            repeatRows=1,
        )
        row_style = [
            ("BACKGROUND", (0, 0), (-1, 0), _brand_accent()),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, _TABLE_LINE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ]

        for i in range(1, len(rows)):
            if i % 2 == 0:
                row_style.append(("BACKGROUND", (0, i), (-1, i), _brand_fill()))
        stmt_table.setStyle(TableStyle(row_style))

        elements.append(stmt_table)
        elements.append(Spacer(1, 12))

        balance_rows = [
            [
                Paragraph("Balance Due", _CLOSING_LBL_STYLE),
                Paragraph(
                    f"{currency} {money(get(summary, 'balance_due')):,.2f}",
                    _CLOSING_VAL_STYLE,
                ),
            ]
        ]

        balance_table = Table(
            [[Spacer(1, 1), Table(balance_rows, colWidths=[35 * mm, 35 * mm])]],
            colWidths=[content_width - 70 * mm, 70 * mm],
        )
        balance_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )

        elements.append(balance_table)
        elements.append(Spacer(1, 10 * mm))

        if currency:
            elements.append(Paragraph(f"<i>Currency: {currency}</i>", _SUB_STYLE))
        elements.append(Spacer(1, 2 * mm))
        elements.append(
            Paragraph(
                f"<i>Generated by {owner_name}. Contact "
                f"{getattr(owner, 'email', None) or ''} with any queries.</i>",
                _SUB_STYLE,
            )
        )

        doc.build(elements)
        pdf_bytes = buf.getvalue()
        buf.close()

        logger.info(
            "Generated vendor statement PDF: %s (%d bytes)", vendor_name, len(pdf_bytes)
        )

        return pdf_bytes

    def generate_list_pdf(
        self,
        *,
        title: str,
        vendor,
        period_start: date | None,
        period_end: date | None,
        items: list,
        totals: dict,
        currency: str,
        owner=None,
        logo_bytes: bytes | None = None,
    ) -> bytes:
        """Return PDF bytes for a tabular vendor card (POs / Payments / Bills).

        Generic list document: branded owner header, a "For: {vendor}" block,
        the applied period, a Reference | Date | Amount | Status table, and a
        totals footer (Total / Paid / Pending / Count). Shared by all three
        vendor-card PDF exports so their layout cannot drift.
        """
        buf = io.BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=_PAGE_MARGIN_LEFT,
            rightMargin=_PAGE_MARGIN_RIGHT,
            topMargin=_PAGE_MARGIN_TOP,
            bottomMargin=_PAGE_MARGIN_BOTTOM,
        )
        content_width = doc.width
        elements: list = []

        owner_name = getattr(owner, "full_name", None) or settings.APP_NAME
        elements.extend(
            self._document_header(
                owner=owner,
                logo_bytes=logo_bytes,
                title=title.upper(),
                content_width=content_width,
            )
        )

        vendor_name = getattr(vendor, "vendor_name", str(getattr(vendor, "id", "")))
        elements.append(Paragraph("For:", _SECTION_LABEL_STYLE))
        elements.append(Paragraph(str(vendor_name), _LABEL_STYLE))
        if period_start and period_end:
            period = (
                f"{format_document_date(period_start, '%b %d, %Y')} — "
                f"{format_document_date(period_end, '%b %d, %Y')}"
            )
            elements.append(Spacer(1, 1.5 * mm))
            elements.append(Paragraph(period, _SUB_STYLE))
        elements.append(Spacer(1, 6 * mm))

        header_row = [
            Paragraph("Reference", _ITEM_HEADER_STYLE),
            Paragraph("Date", _ITEM_HEADER_STYLE),
            Paragraph("Amount", _ITEM_HEADER_RIGHT_STYLE),
            Paragraph("Status", _ITEM_HEADER_RIGHT_STYLE),
        ]
        rows = [header_row]
        for it in items:
            row_date = getattr(it, "transaction_date", None)
            date_str = format_document_date(row_date, "%b %d, %Y")
            amount = getattr(it, "amount", Decimal("0.00"))
            state = str(getattr(it, "payment_state", "")).capitalize()
            rows.append(
                [
                    Paragraph(str(getattr(it, "ref_no", "")), _ITEM_STYLE),
                    Paragraph(date_str, _ITEM_STYLE),
                    Paragraph(f"{amount:,.2f}", _STMT_NUM_STYLE),
                    Paragraph(state, _STMT_NUM_STYLE),
                ]
            )

        list_table = Table(
            rows,
            colWidths=[
                content_width - 100 * mm,
                35 * mm,
                35 * mm,
                30 * mm,
            ],
            repeatRows=1,
        )
        list_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), _brand_dark()),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.5, _TABLE_LINE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        elements.append(list_table)
        elements.append(Spacer(1, 6 * mm))

        def _money(key: str) -> str:
            return f"{currency} {totals.get(key, Decimal('0.00')):,.2f}"

        totals_rows = [
            [
                Paragraph("Total", _TOTAL_LBL_STYLE),
                Paragraph(_money("total"), _VAL_BOLD_STYLE),
            ],
            [
                Paragraph("Paid", _TOTAL_LBL_STYLE),
                Paragraph(_money("paid_total"), _VAL_BOLD_STYLE),
            ],
            [
                Paragraph("Pending", _TOTAL_LBL_STYLE),
                Paragraph(_money("pending_total"), _VAL_BOLD_STYLE),
            ],
            [
                Paragraph("Count", _TOTAL_LBL_STYLE),
                Paragraph(str(totals.get("count", 0)), _VAL_BOLD_STYLE),
            ],
        ]
        totals_wrapper = Table(
            [[Spacer(1, 1), Table(totals_rows, colWidths=[32.5 * mm, 32.5 * mm])]],
            colWidths=[content_width - 65 * mm, 65 * mm],
        )
        totals_wrapper.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        elements.append(totals_wrapper)

        elements.append(Spacer(1, 12 * mm))
        footer_text = f"Generated by {owner_name} • {format_document_date(reporting_date(), '%d %b %Y')}"
        elements.append(Paragraph(footer_text, _SUB_STYLE))

        doc.build(elements)
        pdf_bytes = buf.getvalue()
        buf.close()
        logger.info("Generated vendor card PDF: %s (%d bytes)", title, len(pdf_bytes))
        return pdf_bytes

    # private implementation

    def _build_purchase_order_pdf(
        self,
        *,
        owner,
        logo_bytes: bytes | None,
        purchase_order,
        include_balance: bool = False,
    ) -> bytes:
        # The balance-aware variant is a distinct STATEMENT document (reducing
        # balances), not the PURCHASE ORDER layout, so it is built separately.
        if include_balance:
            return self._build_purchase_order_statement_pdf(
                owner=owner, logo_bytes=logo_bytes, purchase_order=purchase_order
            )

        po = purchase_order
        buf = io.BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=_PAGE_MARGIN_LEFT,
            rightMargin=_PAGE_MARGIN_RIGHT,
            topMargin=_PAGE_MARGIN_TOP,
            bottomMargin=_PAGE_MARGIN_BOTTOM,
        )
        content_width = doc.width
        elements: list = []

        elements.extend(
            self._document_header(
                owner=owner,
                logo_bytes=logo_bytes,
                title="PURCHASE ORDER",
                content_width=content_width,
            )
        )

        vendor = po.vendor
        vendor_name = getattr(vendor, "vendor_name", str(po.vendor_id))
        vendor_cell = _recipient_block("Vendor Address:", vendor_name, vendor)

        delivery = format_document_date(po.delivery_date, "%b %d, %Y")
        order_date = format_document_date(po.order_date, "%b %d, %Y")
        meta_rows = [
            ["PO#", str(po.po_reference)],
            ["Order Date", order_date],
            ["Delivery Date", delivery],
        ]
        meta_inner = Table(
            [
                [Paragraph(label, _LABEL_STYLE), Paragraph(value, _META_VAL_STYLE)]
                for label, value in meta_rows
            ],
            colWidths=[32.5 * mm, 30 * mm],
        )
        meta_inner.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )

        vm_table = Table(
            [[vendor_cell, meta_inner]],
            colWidths=[content_width - 62.5 * mm, 62.5 * mm],
        )
        vm_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        elements.append(vm_table)
        elements.append(Spacer(1, 8 * mm))

        header_row = [
            Paragraph("Item Description", _ITEM_HEADER_STYLE),
            Paragraph("Qty", _ITEM_HEADER_CENTER_STYLE),
            Paragraph("Rate", _ITEM_HEADER_CENTER_STYLE),
            Paragraph("Amount", _ITEM_HEADER_RIGHT_STYLE),
        ]
        rows = [header_row]
        for item in po.line_items:
            description = getattr(item, "description", None)
            label = (
                f"{item.item_name} ({description})"
                if description
                else str(item.item_name)
            )
            rows.append(
                [
                    Paragraph(label, _ITEM_STYLE),
                    Paragraph(f"{item.quantity:,.2f}", _IQ_STYLE),
                    Paragraph(f"{item.unit_price:,.2f}", _IQ_STYLE),
                    Paragraph(f"{item.line_total:,.2f}", _ITEM_NUM_STYLE),
                ]
            )

        items_table = Table(
            rows,
            colWidths=[
                content_width - (_QTY_COL_MM + _RATE_COL_MM + _AMOUNT_COL_MM) * mm,
                _QTY_COL_MM * mm,
                _RATE_COL_MM * mm,
                _AMOUNT_COL_MM * mm,
            ],
            repeatRows=1,
        )
        items_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), _brand_dark()),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.5, _TABLE_LINE),
                    # Heavier rule under the last item: closes the list off, so
                    # the totals beneath read as a separate block rather than
                    # as two more rows of the same table.
                    ("LINEBELOW", (0, -1), (-1, -1), 2, _TABLE_LINE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 10),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (3, 0), (3, -1), 8),
                ]
            )
        )
        elements.append(items_table)
        elements.append(Spacer(1, 5 * mm))

        # PO-level VAT (PO-27): render "VAT {rate}% ({compliance ref})" from the
        # PO's own fields. vat_rate is a fraction (e.g. 0.16 -> "16"); the
        # compliance ref (defaulted from the owner's tax PIN) is appended when
        # present. Falls back to a bare "VAT" label when VAT is disabled.
        if getattr(po, "vat_enabled", False) and getattr(po, "vat_rate", None):
            pct = (po.vat_rate * 100).normalize()
            # The PIN qualifies OUR VAT registration, not the counterparty's:
            # it is the number the tax authority ties this charge to, so it
            # belongs to the owner even on a vendor-facing document.
            # vat_compliance_ref defaults from the owner's tax PIN at creation
            # and is snapshotted, so a later profile edit cannot rewrite the
            # PIN on an already-issued document.
            pin = getattr(po, "vat_compliance_ref", None) or getattr(
                owner, "tax_pin", None
            )
            ref = f" ({pin})" if pin else ""
            vat_label = f"VAT {pct}%{ref}"
        else:
            vat_label = "VAT"

        currency = getattr(po, "currency", None)
        totals_rows = [
            ("Sub Total", _money_with_symbol(po.subtotal, currency)),
            (vat_label, _money_with_symbol(po.tax_total, currency)),
            ("TOTAL", _money_with_symbol(po.total, currency)),
        ]
        elements.append(
            _totals_table(
                totals_rows,
                content_width=content_width,
                amount_col=_AMOUNT_COL_MM * mm,
            )
        )

        for title, content in [
            ("Notes", po.notes),
            ("Terms & Conditions", po.terms_and_conditions),
        ]:
            if content:
                elements.append(Spacer(1, 10 * mm))
                elements.append(Paragraph(title, _SECTION_LABEL_STYLE))
                elements.append(Spacer(1, 3 * mm))
                lines = _split_lines(content)
                for i, ln in enumerate(lines):
                    elements.append(Paragraph(ln, _BODY_STYLE))
                    if i < len(lines) - 1:
                        elements.append(Spacer(1, 2 * mm))

        doc.build(elements)
        pdf_bytes = buf.getvalue()
        buf.close()

        logger.info(
            "Generated purchase_order PDF: %s (%d bytes)",
            po.po_reference,
            len(pdf_bytes),
        )
        return pdf_bytes

    def _document_header(
        self,
        *,
        owner,
        logo_bytes,
        title: str,
        content_width: float,
        subtitle: str | None = None,
    ) -> list:
        """Logo left, title + sender block right, grey rule beneath.

        The single definition of the document header. Every builder in this
        module calls it, which is what makes an invoice, a quote, a purchase
        order and a statement look like the same organisation's paperwork.
        Each builder previously assembled its own, and they had drifted.
        """
        logo_flowable = self._build_logo(logo_bytes)

        left_cell: list = []
        if logo_flowable is not None:
            left_cell.append(logo_flowable)
            left_cell.append(Spacer(1, 2 * mm))
        left_cell.extend(_brand_block(owner, has_logo=logo_flowable is not None))

        right_cell: list = [Paragraph(title, _TITLE_STYLE)]
        # Statements qualify their title with the period they cover; it belongs
        # with the title rather than in the sender block below it.
        if subtitle:
            right_cell.append(Spacer(1, 1 * mm))
            right_cell.append(Paragraph(subtitle, _META_VAL_STYLE))
        right_cell.append(Spacer(1, 3 * mm))
        right_cell.extend(_sender_block(owner))

        header_table = Table(
            [[left_cell, right_cell]],
            colWidths=[content_width - 85 * mm, 85 * mm],
        )
        header_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        return [
            header_table,
            Spacer(1, 5 * mm),
            _header_rule(content_width),
            Spacer(1, 5 * mm),
        ]

    def _po_header_and_meta(
        self, *, owner, logo_bytes, po, content_width, doc_type_label: str
    ) -> list:
        """Build the shared header + vendor/metadata flowables for a PO document.

        Returns the elements list (logo + owner identity on the left, the
        document title on the right, then the vendor address block beside the
        PO metadata). Shared by the PURCHASE ORDER and STATEMENT layouts so the
        owner and vendor blocks render identically across both.
        """
        elements: list = []

        elements.extend(
            self._document_header(
                owner=owner,
                logo_bytes=logo_bytes,
                title=doc_type_label,
                content_width=content_width,
            )
        )

        vendor = po.vendor
        vendor_name = getattr(vendor, "vendor_name", str(po.vendor_id))
        vendor_cell: list = [
            Paragraph("Vendor Address:", _LABEL_STYLE),
            Spacer(1, 3 * mm),
            Paragraph(str(vendor_name), _SUB_STYLE),
            Spacer(1, 1.5 * mm),
        ]
        for field in (
            getattr(vendor, "address", None),
            getattr(vendor, "email", None),
            getattr(vendor, "phone_primary", None),
        ):
            lines = _split_lines(field)
            for i, line in enumerate(lines):
                vendor_cell.append(Paragraph(line, _SUB_STYLE))
                if i < len(lines) - 1:
                    vendor_cell.append(Spacer(1, 1.2 * mm))

        delivery = format_document_date(po.delivery_date, "%b %d, %Y")
        order_date = format_document_date(po.order_date, "%b %d, %Y")
        meta_rows = [
            ["PO#", str(po.po_reference)],
            ["Order Date", order_date],
            ["Delivery Date", delivery],
        ]
        meta_inner = Table(
            [
                [Paragraph(label, _LABEL_STYLE), Paragraph(value, _META_VAL_STYLE)]
                for label, value in meta_rows
            ],
            colWidths=[32.5 * mm, 30 * mm],
        )
        meta_inner.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )

        vm_table = Table(
            [[vendor_cell, meta_inner]],
            colWidths=[content_width - 62.5 * mm, 62.5 * mm],
        )
        vm_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        elements.append(vm_table)
        elements.append(Spacer(1, 8 * mm))
        return elements

    def _build_purchase_order_statement_pdf(
        self,
        *,
        owner,
        logo_bytes: bytes | None,
        purchase_order,
    ) -> bytes:
        """Render the STATEMENT variant of a purchase order (reducing balances).

        Layout:
          - title "STATEMENT"; same owner + vendor + PO metadata blocks as the
            PURCHASE ORDER document;
          - a SUMMARY section: bold labels / regular values for PO Amount,
            Paid and Balance;
          - a Date | Details | Amount | Balance table whose first row is the
            billed invoice for the full PO amount (Balance = PO amount) and
            whose subsequent rows are the recorded payments, each reducing the
            running balance; a final "Balance:" row shows the closing balance.
        """
        po = purchase_order
        buf = io.BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=_PAGE_MARGIN_LEFT,
            rightMargin=_PAGE_MARGIN_RIGHT,
            topMargin=_PAGE_MARGIN_TOP,
            bottomMargin=_PAGE_MARGIN_BOTTOM,
        )
        content_width = doc.width

        elements = self._po_header_and_meta(
            owner=owner,
            logo_bytes=logo_bytes,
            po=po,
            content_width=content_width,
            doc_type_label="PURCHASE ORDER STATEMENT",
        )

        currency = po.currency
        total = po.total
        amount_paid = getattr(po, "amount_paid", Decimal("0.00"))
        balance = getattr(po, "balance_due", total - amount_paid)

        # SUMMARY
        summary_rows = [
            [Paragraph("SUMMARY", _SECTION_LABEL_STYLE), ""],
            [
                Paragraph("PO Amount", _LABEL_STYLE),
                Paragraph(f"{currency} {total:,.2f}", _SUMMARY_VAL_STYLE),
            ],
            [
                Paragraph("Paid", _LABEL_STYLE),
                Paragraph(f"{currency} {amount_paid:,.2f}", _SUMMARY_VAL_STYLE),
            ],
            [
                Paragraph("Balance", _LABEL_STYLE),
                Paragraph(f"{currency} {balance:,.2f}", _SUMMARY_VAL_STYLE),
            ],
        ]
        summary_table = Table(
            summary_rows, colWidths=[32.5 * mm, 30 * mm], hAlign="RIGHT"
        )
        summary_table.setStyle(
            TableStyle(
                [
                    ("SPAN", (0, 0), (1, 0)),  # title spans both columns
                    ("BOTTOMPADDING", (0, 0), (1, 0), 2 * mm),  # space under title
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 1), (-1, -1), 3),
                ]
            )
        )

        elements.append(summary_table)
        elements.append(Spacer(1, 8 * mm))

        header_row = [
            Paragraph("Date", _ITEM_HEADER_STYLE),
            Paragraph("Details", _ITEM_HEADER_STYLE),
            Paragraph("Amount", _ITEM_HEADER_RIGHT_STYLE),
            Paragraph("Balance", _ITEM_HEADER_RIGHT_STYLE),
        ]
        rows = [header_row]

        # Billed-invoice opening row: Details references the line items as
        # "Item name (description)"; the amount and opening balance are the
        # full PO total.
        line_details = (
            "; ".join(
                (
                    f"{item.item_name} ({item.description})"
                    if getattr(item, "description", None)
                    else str(item.item_name)
                )
                for item in po.line_items
            )
            or "Purchase order billed"
        )
        billed_date = format_document_date(po.order_date, "%b %d, %Y")
        running_balance = total
        rows.append(
            [
                Paragraph(billed_date, _ITEM_STYLE),
                Paragraph(line_details, _ITEM_STYLE),
                Paragraph(f"{total:,.2f}", _STMT_NUM_STYLE),
                Paragraph(f"{running_balance:,.2f}", _STMT_NUM_STYLE),
            ]
        )

        for payment in po.payments:
            running_balance -= payment.amount
            pay_date = format_document_date(payment.payment_date, "%b %d, %Y")
            detail = (
                f"Payment ({payment.reference})"
                if getattr(payment, "reference", None)
                else "Payment"
            )
            rows.append(
                [
                    Paragraph(pay_date, _ITEM_STYLE),
                    Paragraph(detail, _ITEM_STYLE),
                    Paragraph(f"-{payment.amount:,.2f}", _STMT_NUM_STYLE),
                    Paragraph(f"{running_balance:,.2f}", _STMT_NUM_STYLE),
                ]
            )

        stmt_table = Table(
            rows,
            colWidths=[32.5 * mm, content_width - 92.5 * mm, 30 * mm, 30 * mm],
            repeatRows=1,
        )

        stmt_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), _brand_dark()),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.5, _TABLE_LINE),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        elements.append(stmt_table)
        elements.append(Spacer(1, 6 * mm))

        closing = Table(
            [
                [
                    Paragraph("Balance:", _CLOSING_LBL_STYLE),
                    Paragraph(f"{currency} {balance:,.2f}", _CLOSING_VAL_STYLE),
                ]
            ],
            colWidths=[content_width - 30 * mm, 30 * mm],
        )
        closing.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        elements.append(closing)

        doc.build(elements)
        pdf_bytes = buf.getvalue()
        buf.close()

        logger.info(
            "Generated purchase_order STATEMENT PDF: %s (%d bytes)",
            po.po_reference,
            len(pdf_bytes),
        )
        return pdf_bytes

    def _build_pdf(
        self,
        *,
        owner,
        logo_bytes: bytes | None = None,
        doc_type: str,
        reference: str,
        number: str,
        customer,
        transaction_date: date,
        due_date: date,
        currency: str,
        line_items,
        subtotal: Decimal,
        discount_type: str | None,
        discount_amount: Decimal | None,
        discount_percentage: Decimal | None,
        tax_total: Decimal,
        total_due: Decimal,
        amount_paid: Decimal,
        balance_due: Decimal | None,
        notes: str | None,
        terms_and_conditions: str | None = None,
        vat_enabled: bool = False,
        vat_rate: Decimal | None = None,
        vat_compliance_ref: str | None = None,
        payment_details: dict | None = None,
    ) -> bytes:
        buf = io.BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            leftMargin=_PAGE_MARGIN_LEFT,
            rightMargin=_PAGE_MARGIN_RIGHT,
            topMargin=_PAGE_MARGIN_TOP,
            bottomMargin=_PAGE_MARGIN_BOTTOM,
        )
        content_width = doc.width
        elements: list = []

        # Same header as the purchase order: logo left, title and sender block
        # right, grey rule, then the addressee left beside the document's own
        # metadata. Built from the shared helpers so invoices, quotes and POs
        # cannot drift apart again.
        elements.extend(
            self._document_header(
                owner=owner,
                logo_bytes=logo_bytes,
                title=doc_type.upper(),
                content_width=content_width,
            )
        )

        customer_name = getattr(customer, "display_name", str(customer))
        bill_to = _recipient_block("Bill To:", customer_name, customer)

        meta_rows = [
            ("Document #", number),
            ("Date", format_document_date(transaction_date, "%d %b %Y")),
            ("Due Date", format_document_date(due_date, "%d %b %Y")),
            ("Currency", currency),
        ]
        meta_inner = Table(
            [
                [Paragraph(label, _LABEL_STYLE), Paragraph(str(value), _META_VAL_STYLE)]
                for label, value in meta_rows
            ],
            colWidths=[32.5 * mm, 30 * mm],
        )
        meta_inner.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        cm_table = Table(
            [[bill_to, meta_inner]],
            colWidths=[content_width - 62.5 * mm, 62.5 * mm],
        )
        cm_table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ]
            )
        )
        elements.append(cm_table)
        elements.append(Spacer(1, 8 * mm))

        # line items table
        header_row = ["#", "Item", "Description", "Qty", "Unit Price", "Tax", "Total"]
        rows = [header_row]
        for item in line_items:
            rows.append(
                [
                    str(item.line_number),
                    str(item.item_name),
                    str(item.description)[:40],
                    f"{item.quantity:,.2f}",
                    f"{item.unit_price:,.2f}",
                    str(item.tax_type),
                    f"{item.line_total:,.2f}",
                ]
            )

        elements.append(_items_table(line_items, content_width))
        elements.append(Spacer(1, 5 * mm))

        # Same VAT label as the purchase order: rate plus OUR compliance ref,
        # which is snapshotted on the document so a later profile edit cannot
        # rewrite the PIN on something already issued.
        if vat_enabled and vat_rate:
            pct = (Decimal(str(vat_rate)) * 100).normalize()
            pin = vat_compliance_ref or getattr(owner, "tax_pin", None)
            tax_label = f"VAT {pct}%" + (f" ({pin})" if pin else "")
        else:
            tax_label = "Tax"

        # totals, same component and order as the purchase order: subtotal,
        # then discount, then tax, then the bolded total.
        totals_rows: list[tuple[str, str]] = [
            ("Sub Total", _money_with_symbol(subtotal, currency))
        ]
        if discount_type and (discount_amount or discount_percentage):
            from app.common.financial import calculate_discount
            from app.constants.enums import DiscountType

            discount_value = calculate_discount(
                subtotal,
                DiscountType(discount_type),
                discount_amount,
                discount_percentage,
            )
            if discount_value:
                # "Discount (12%)" or "Discount (Fixed)", the design names the
                # basis so the figure can be checked against the subtotal.
                label = (
                    f"Discount ({discount_percentage}%)"
                    if discount_type == "percentage" and discount_percentage
                    else "Discount (Fixed)"
                )
                totals_rows.append(
                    (label, f"-{_money_with_symbol(discount_value, currency)}")
                )

        totals_rows.append((tax_label, _money_with_symbol(tax_total, currency)))
        totals_rows.append(("TOTAL", _money_with_symbol(total_due, currency)))
        if amount_paid and amount_paid > 0:
            totals_rows.append(
                ("Amount Paid", _money_with_symbol(amount_paid, currency))
            )
        if balance_due is not None:
            totals_rows.append(
                ("Balance Due", _money_with_symbol(balance_due, currency))
            )

        elements.append(
            _totals_table(
                totals_rows,
                content_width=content_width,
                amount_col=_AMOUNT_COL_MM * mm,
            )
        )

        # How to pay sits right under the amount due. Only invoices pass it.
        elements.extend(_payment_details_block(payment_details, content_width))

        # Terms then Notes, in the same section style the purchase order uses.
        for title, content in [
            ("Terms of Service", terms_and_conditions),
            ("Notes", notes),
        ]:
            if content:
                elements.append(Spacer(1, 10 * mm))
                elements.append(Paragraph(title, _SECTION_LABEL_STYLE))
                elements.append(Spacer(1, 3 * mm))
                lines = _split_lines(content)
                for i, ln in enumerate(lines):
                    elements.append(Paragraph(ln, _BODY_STYLE))
                    if i < len(lines) - 1:
                        elements.append(Spacer(1, 2 * mm))

        doc.build(elements)
        pdf_bytes = buf.getvalue()
        buf.close()

        logger.info(
            "Generated %s PDF: %s (%d bytes)",
            doc_type.lower(),
            reference,
            len(pdf_bytes),
        )
        return pdf_bytes

    @staticmethod
    def _build_logo(logo_bytes: bytes | None):
        """Build a header logo flowable from raw image bytes.

        Scales to fit the configured max box while preserving aspect ratio.
        Returns ``None`` (text-only header) when no bytes are supplied or the
        image cannot be decoded, so a corrupt or unsupported logo never breaks
        document generation.

        SVG is drawn as vector via svglib, it stays sharp at any size and any
        print resolution, which a raster logo cannot promise once it is scaled
        past its pixel dimensions. Raster formats take the path below.
        """
        if not logo_bytes:
            return None

        vector = DocumentPDFGenerator._build_svg_logo(logo_bytes)
        if vector is not None:
            return vector

        try:
            reader = ImageReader(io.BytesIO(logo_bytes))
            src_w, src_h = reader.getSize()
            if src_w <= 0 or src_h <= 0:
                return None
            max_w = _LOGO_MAX_WIDTH_MM * mm
            max_h = _LOGO_MAX_HEIGHT_MM * mm
            scale = min(max_w / src_w, max_h / src_h)
            img = Image(
                io.BytesIO(logo_bytes),
                width=src_w * scale,
                height=src_h * scale,
            )
            img.hAlign = "LEFT"
            return img
        except Exception:
            logger.warning("Owner logo could not be embedded in PDF", exc_info=True)
            return None

    @staticmethod
    def _build_svg_logo(logo_bytes: bytes):
        """Render an SVG logo as a vector drawing, or None if it is not SVG.

        Sniffs the bytes rather than trusting a filename, the logo arrives
        from object storage as bytes with no extension guaranteed.

        Scaling is applied to the drawing's transform, not by resampling, so
        the marks stay vector all the way into the PDF: sharp on screen, sharp
        at any printer resolution, and immune to the upscaling softness a
        raster logo shows when someone uploads a small PNG.
        """
        head = logo_bytes[:512].lstrip()
        if not (
            head.startswith(b"<?xml") or head.startswith(b"<svg") or b"<svg" in head
        ):
            return None
        try:
            from svglib.svglib import svg2rlg

            drawing = svg2rlg(io.BytesIO(logo_bytes))
            if drawing is None or not drawing.width or not drawing.height:
                return None
            scale = min(
                _LOGO_MAX_WIDTH_MM * mm / drawing.width,
                _LOGO_MAX_HEIGHT_MM * mm / drawing.height,
            )
            drawing.scale(scale, scale)
            drawing.width *= scale
            drawing.height *= scale
            drawing.hAlign = "LEFT"
            return drawing
        except Exception:
            # An unparseable SVG falls through to the raster path, which will
            # fail its own decode and leave a text-only header.
            logger.warning("SVG logo could not be rendered as vector", exc_info=True)
            return None
