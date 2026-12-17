"""What every PDF document is drawn with (handoff §6).

One page, one set of fonts and colours and one header, so an invoice, a
statement and a report look like the same organisation's paperwork.
``document_pdf.py``, ``statement_pdf.py`` and ``report_pdf.py`` hold the
layouts.

Every text that a user entered goes through ``escape``, ``escape_lines`` or
``fit``, because ReportLab reads paragraph text as markup: a stray tag would
drop text, stop the document, or have the server open the file an ``<img>``
names. Nothing here loads a file or an address that a document names.
"""

import io
import logging
from collections.abc import Callable, Sequence
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Flowable,
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.common.document_format import current_document_format, format_document_date

logger = logging.getLogger(__name__)

# Page

PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN = 17 * mm
MARGIN_TOP = 15 * mm
MARGIN_BOTTOM = 14 * mm
_PAGE_HEIGHT = A4[1] - MARGIN_TOP - MARGIN_BOTTOM
WIDTH = PAGE_WIDTH - 2 * MARGIN
RADII = [6, 6, 6, 6]
#: An address longer than this is cut, so a panel can never outgrow the page.
_ADDRESS_LIMIT = 240
_LOGO_MAX_HEIGHT = 15.5 * mm
_LOGO_MAX_WIDTH = 61 * mm

# Colours

INK = colors.HexColor("#1D1B22")
BODY_INK = colors.HexColor("#45414C")
SUB = colors.HexColor("#5E5A66")
_DEFAULT_PRIMARY = "#2C1A54"
_DEFAULT_ACCENT = "#912b90"


def primary_colour() -> colors.Color:
    """The organisation's document header colour."""
    return colors.HexColor(current_document_format().header_colour or _DEFAULT_PRIMARY)


def accent_colour() -> colors.Color:
    """The organisation's document accent colour."""
    return colors.HexColor(current_document_format().accent_colour or _DEFAULT_ACCENT)


def blend(
    colour: colors.Color, other: colors.Color, share_of_other: float
) -> colors.Color:
    return colors.linearlyInterpolatedColor(colour, other, 0, 1, share_of_other)


def middle_colour() -> colors.Color:
    """Between the two brand colours, where a gradient ends or turns."""
    return blend(primary_colour(), accent_colour(), 0.45)


def line_tint() -> colors.Color:
    """Borders and table headers: 9% of the primary colour."""
    return blend(colors.white, primary_colour(), 0.09)


def panel_tint() -> colors.Color:
    """Panel fill: 3.5% of the primary colour."""
    return blend(colors.white, primary_colour(), 0.035)


# Fonts. ReportLab embeds them from disk, so they are kept in app/common/fonts/
# (see the README there). A missing font must never stop an invoice, so
# Helvetica stands in.

_FONT_DIR = Path(__file__).parent / "fonts"


def _register_fonts() -> tuple[str, str]:
    faces = {"Poppins": "Poppins-Regular.ttf", "Poppins-Bold": "Poppins-Bold.ttf"}
    try:
        for name, filename in faces.items():
            pdfmetrics.registerFont(TTFont(name, str(_FONT_DIR / filename)))
    except Exception:
        logger.exception("Poppins could not be loaded; PDFs use Helvetica")
        return "Helvetica", "Helvetica-Bold"
    return "Poppins", "Poppins-Bold"


FONT_REGULAR, FONT_BOLD = _register_fonts()


def text_style(
    name: str,
    size: float = 8.5,
    *,
    bold: bool = False,
    colour: colors.Color = INK,
    right: bool = False,
    leading: float = 1.5,
) -> ParagraphStyle:
    return ParagraphStyle(
        f"Doc{name}",
        fontName=FONT_BOLD if bold else FONT_REGULAR,
        fontSize=size,
        leading=size * leading,
        textColor=colour,
        alignment=TA_RIGHT if right else 0,
        # A word with no space in it wraps rather than leaving the page.
        splitLongWords=1,
    )


LABEL = text_style("Label", 6.5, bold=True, colour=SUB)
LABEL_RIGHT = text_style("LabelRight", 6.5, bold=True, colour=SUB, right=True)
NAME = text_style("Name", 9.5, bold=True)
BODY = text_style("Body", 8, colour=SUB)
BODY_RIGHT = text_style("BodyRight", 8, colour=SUB, right=True)
_HEAD = text_style("Head", 6.5, bold=True)
_HEAD_RIGHT = text_style("HeadRight", 6.5, bold=True, right=True)

# Text


def escape(value: object) -> str:
    """Plain text made safe for a Paragraph, which reads its input as markup."""
    return _xml_escape(str(value))


def escape_lines(value: object) -> str:
    """``escape``, with the line breaks the author typed."""
    return "<br/>".join(escape(line) for line in str(value).strip().splitlines())


def money(value: Decimal) -> str:
    return f"{value:,.2f}"


def percent(value: Decimal) -> str:
    """``16`` for 16.00 and ``7.5`` for 7.50."""
    return f"{value.normalize():f}"


def day(value: date | None) -> str:
    return format_document_date(value, "%d %b %Y")


def count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def one_line(*parts: str | None) -> str:
    """Address parts, each possibly several lines, as one comma-separated line."""
    lines = [
        line.strip(" ,") for part in parts if part for line in str(part).splitlines()
    ]
    text = ", ".join(line for line in lines if line)
    return text if len(text) <= _ADDRESS_LIMIT else f"{text[:_ADDRESS_LIMIT]}…"


def fit(text: str, width: float, style: ParagraphStyle) -> str:
    """Markup-safe ``text``, cut with an ellipsis to stay on one line."""
    text = " ".join(text.split())

    def too_wide(value: str) -> bool:
        return bool(stringWidth(value, style.fontName, style.fontSize) > width)

    if too_wide(text):
        while text and too_wide(f"{text}…"):
            text = text[:-1]
        text = f"{text.rstrip()}…"
    return escape(text)


def shrink_to(text: str, width: float, size: float, font: str = FONT_BOLD) -> float:
    """The font size, at most ``size``, that keeps ``text`` within ``width``."""
    natural = stringWidth(text, font, size)
    return size if natural <= width else size * width / natural


class SpacedText(Flowable):
    """One short line of letter-spaced text, such as a label or a title."""

    def __init__(self, text: str, style: ParagraphStyle, spacing: float) -> None:
        super().__init__()
        self._text = text
        self._style = style
        self._spacing = spacing * style.fontSize

    def wrap(
        self, available_width: float, available_height: float
    ) -> tuple[float, float]:
        self._width = available_width
        return available_width, self._style.leading

    def draw(self) -> None:
        style = self._style
        self.canv.setFillColor(style.textColor)
        self.canv.setFont(style.fontName, style.fontSize)
        x, y = 0.0, (style.leading - style.fontSize) / 2 + style.fontSize * 0.2
        if style.alignment == TA_RIGHT:
            x = self._width - stringWidth(self._text, style.fontName, style.fontSize)
            x -= self._spacing * (len(self._text) - 1)
        self.canv.drawString(x, y, self._text, charSpace=self._spacing)


# Page and tables


def build_document(
    story: Sequence[Flowable],
    *,
    title: str,
    footer: Callable[[Any, Any], None] | None = None,
) -> bytes:
    """PDF bytes for ``story`` on the shared page."""
    buffer = io.BytesIO()
    template = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        # SimpleDocTemplate pads its frame by 6pt on every side.
        leftMargin=MARGIN - 6,
        rightMargin=MARGIN - 6,
        topMargin=MARGIN_TOP - 6,
        bottomMargin=MARGIN_BOTTOM - 6,
        title=title,
    )

    def decorate(canvas: Any, page: Any) -> None:
        canvas.saveState()
        _gradient_line(canvas)
        if footer is not None:
            footer(canvas, page)
        canvas.restoreState()

    template.build(list(story), onFirstPage=decorate, onLaterPages=decorate)
    return buffer.getvalue()


def _gradient_line(canvas: Any) -> None:
    """The brand line across the top edge of the page."""
    canvas.saveState()
    path = canvas.beginPath()
    path.rect(0, PAGE_HEIGHT - 3, PAGE_WIDTH, 3)
    canvas.clipPath(path, stroke=0, fill=0)
    canvas.linearGradient(
        0, PAGE_HEIGHT, PAGE_WIDTH, PAGE_HEIGHT, (primary_colour(), accent_colour())
    )
    # Ends the clipping, which would hide everything drawn after it.
    canvas.restoreState()


def page_footer(left: str, right: str, *, first_page: bool = True) -> Callable:
    """A footer with ``left``, and ``right`` before the page number."""

    def draw(canvas: Any, page: Any) -> None:
        if page.page == 1 and not first_page:
            return
        canvas.setFont(FONT_REGULAR, 7)
        canvas.setFillColor(SUB)
        y = MARGIN_BOTTOM - 14
        canvas.drawString(MARGIN, y, left)
        canvas.drawRightString(PAGE_WIDTH - MARGIN, y, f"{right} · Page {page.page}")

    return draw


class _Rows(Table):
    """A table whose rest starts at the top of the next page.

    ReportLab would begin it in the space left on this one when a row can be
    cut, and print the headings a second time half way down the page.
    """

    _is_rest = False

    def split(self, width: float, height: float) -> list[Any]:
        if self._is_rest and height < _PAGE_HEIGHT - 1:
            return []
        parts: list[Any] = super().split(width, height)
        for part in parts[1:]:
            part._is_rest = True
        return parts


def grid(
    data: list[list[Any]],
    widths: list[float],
    *commands: tuple[Any, ...],
    pad: tuple[float, float] = (0, 0),
    **table_args: Any,
) -> Table:
    """A table without ReportLab's default padding; ``pad`` is (x, y)."""
    table = _Rows(data, colWidths=widths, **table_args)
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), FONT_REGULAR),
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


def rows_table(
    data: list[list[Any]],
    widths: list[float],
    *commands: tuple[Any, ...],
    pad: tuple[float, float] = (7, 4.5),
) -> Table:
    """The look of every table of rows; the header repeats on every page."""
    return grid(
        data,
        widths,
        ("BACKGROUND", (0, 0), (-1, 0), line_tint()),
        ("LINEBELOW", (0, 1), (-1, -1), 0.75, line_tint()),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        *commands,
        pad=pad,
        repeatRows=1,
        # A row taller than the page continues on the next one.
        splitInRow=1,
    )


def headings(*labels: str, right_from: int) -> list[Any]:
    return [
        Paragraph(label.upper(), _HEAD_RIGHT if index >= right_from else _HEAD)
        for index, label in enumerate(labels)
    ]


def total_rule(row: int = -1) -> tuple[Any, ...]:
    return ("LINEABOVE", (0, row), (-1, row), 1, INK)


def boxes(figures: Sequence[tuple[str, str, str]]) -> Table:
    """``(label, figure, note)`` boxes side by side, the last one highlighted."""
    gap = 7.0
    width = (WIDTH - (len(figures) - 1) * gap) / len(figures)
    cells: list[Any] = []
    for index, (label, figure, note) in enumerate(figures):
        highlighted = index == len(figures) - 1
        ink, muted = (
            (colors.white, blend(primary_colour(), colors.white, 0.8))
            if highlighted
            else (INK, SUB)
        )
        size = shrink_to(figure, width - 20, 11)
        content = [
            Paragraph(
                label.upper(), text_style("BoxLabel", 6.5, bold=True, colour=muted)
            ),
            Paragraph(figure, text_style("BoxValue", size, bold=True, colour=ink)),
        ]
        if note:
            content.append(Paragraph(note, text_style("BoxNote", 7, colour=muted)))
        look = (
            ("BACKGROUND", (0, 0), (-1, -1), gradient(middle_colour()))
            if highlighted
            else ("BOX", (0, 0), (-1, -1), 0.75, line_tint())
        )
        cells.append(grid([[content]], [width], look, pad=(10, 7), cornerRadii=RADII))
        cells.append("")
    return grid([cells[:-1]], [width, gap] * (len(figures) - 1) + [width])


def gradient(*to: colors.Color) -> list[Any]:
    """A table background from the primary colour to ``to``, left to right."""
    return ["HORIZONTAL", primary_colour(), *to]


def section_heading(title: str, note: str) -> Table:
    return grid(
        [
            [
                Paragraph(
                    title, text_style("Heading", 10, bold=True, colour=primary_colour())
                ),
                Paragraph(note, BODY_RIGHT),
            ]
        ],
        [WIDTH * 0.6, WIDTH * 0.4],
        ("LINEBEFORE", (0, 0), (0, 0), 2.5, accent_colour()),
        ("LEFTPADDING", (0, 0), (0, 0), 8),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    )


# Headers


def statement_header(
    heading: str, date_label: str, on: date, owner: Any, logo_bytes: bytes | None
) -> list[Flowable]:
    """The brand, the title with its date, and a two-colour rule below them."""
    half, split = WIDTH * 0.5, WIDTH * 0.78
    title = [
        Paragraph(
            heading,
            text_style("Title", 18, bold=True, colour=primary_colour(), right=True),
        ),
        Paragraph(
            f'{date_label} <font color="{INK.hexval()}">{day(on)}</font>', BODY_RIGHT
        ),
    ]
    return [
        grid(
            [[brand_block(owner, logo_bytes, half), title]],
            [half, half],
            ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ),
        Spacer(1, 5 * mm),
        grid(
            [["", ""]],
            [split, WIDTH - split],
            ("BACKGROUND", (0, 0), (0, 0), primary_colour()),
            ("BACKGROUND", (1, 0), (1, 0), accent_colour()),
            rowHeights=[2],
        ),
        Spacer(1, 5 * mm),
    ]


def brand_block(owner: Any, logo_bytes: bytes | None, width: float) -> list[Flowable]:
    """Top left: the logo, or a mark and the name, then the tagline."""
    logo = build_logo(logo_bytes)
    name = getattr(owner, "document_name", None)
    flow: list[Flowable] = []
    if logo is not None:
        flow.append(logo)
        if name:
            flow.append(Spacer(1, 1.5 * mm))
            flow.append(Paragraph(escape(name), text_style("BrandName", 11, bold=True)))
    elif name := (name or getattr(owner, "full_name", None) or "").strip():
        flow.append(_wordmark(name, width))
    if tagline := getattr(owner, "tagline", None):
        flow.append(Paragraph(escape(tagline), BODY))
    return flow


def _wordmark(name: str, width: float) -> Table:
    """The first letter on a brand-coloured square, then the name beside it."""
    first, _, rest = name.partition(" ")
    side, gap = 10 * mm, 2.6 * mm
    room = width - side - gap
    words = [
        Paragraph(
            escape(first),
            text_style(
                "Wordmark",
                shrink_to(first, room, 18),
                bold=True,
                colour=primary_colour(),
                leading=1.05,
            ),
        )
    ]
    if rest:
        words.append(
            Paragraph(
                escape(rest),
                text_style("WordmarkRest", 8.5, colour=accent_colour(), leading=1.3),
            )
        )
    return grid(
        [[_Mark(name[0].upper(), side), "", words]],
        [side, gap, room],
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        hAlign="LEFT",
    )


class _Mark(Flowable):
    def __init__(self, letter: str, side: float) -> None:
        super().__init__()
        self._letter = letter
        self.width = self.height = side

    def draw(self) -> None:
        side = self.width
        self.canv.saveState()
        path = self.canv.beginPath()
        path.roundRect(0, 0, side, side, side * 0.25)
        self.canv.clipPath(path, stroke=0, fill=0)
        self.canv.linearGradient(0, side, side, 0, (primary_colour(), accent_colour()))
        self.canv.restoreState()
        self.canv.setFillColor(colors.white)
        self.canv.setFont(FONT_BOLD, 13.5)
        self.canv.drawCentredString(side / 2, side / 2 - 4.7, self._letter)


def build_logo(logo_bytes: bytes | None) -> Any:
    """The logo scaled to fit the header, or ``None`` when there is none.

    An image that cannot be read gives ``None`` too, so a broken logo never
    stops a document. SVG is drawn as vectors, which stay sharp in print.
    """
    if not logo_bytes:
        return None
    try:
        return _svg_logo(logo_bytes) or _raster_logo(logo_bytes)
    except Exception:
        logger.warning("Logo could not be embedded in a PDF", exc_info=True)
        return None


def _logo_scale(width: float, height: float) -> float:
    return min(_LOGO_MAX_WIDTH / width, _LOGO_MAX_HEIGHT / height)


def _raster_logo(logo_bytes: bytes) -> Image | None:
    width, height = ImageReader(io.BytesIO(logo_bytes)).getSize()
    if width <= 0 or height <= 0:
        return None
    scale = _logo_scale(width, height)
    image = Image(io.BytesIO(logo_bytes), width=width * scale, height=height * scale)
    image.hAlign = "LEFT"
    return image


def _svg_logo(logo_bytes: bytes) -> Any:
    """The SVG as a drawing, or ``None`` when the bytes are not SVG.

    The content decides: a stored logo need not have a file extension.
    """
    if b"<svg" not in logo_bytes[:512]:
        return None
    # An image inside an SVG may name a file or an address to load.
    if b"<image" in logo_bytes or b"<!ENTITY" in logo_bytes:
        logger.warning("SVG logo with embedded images or entities was not drawn")
        return None
    from svglib.svglib import svg2rlg

    drawing = svg2rlg(io.BytesIO(logo_bytes))
    if drawing is None or not drawing.width or not drawing.height:
        return None
    scale = _logo_scale(drawing.width, drawing.height)
    drawing.scale(scale, scale)
    drawing.width *= scale
    drawing.height *= scale
    drawing.hAlign = "LEFT"
    return drawing


# How to pay


def payment_details_rows(details: dict[str, Any] | None) -> list[tuple[str, str]]:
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


def payment_lines(owner: Any) -> list[str]:
    """How to pay the organisation, one line for each detail it has set."""
    rows = payment_details_rows(getattr(owner, "payment_details", None))
    return [f"{label}: {value}" for label, value in rows if value]
