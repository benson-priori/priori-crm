"""A4 print of any report (handoff §6), in the look of the statements.

Text that a user entered goes through ``_fit``, because ReportLab reads
paragraph text as markup.
"""

import io
from decimal import Decimal
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Paragraph, SimpleDocTemplate, Spacer, Table

from app.common.pdf import (
    _FONT_REGULAR,
    _PAGE_MARGIN_BOTTOM,
    _PAGE_MARGIN_LEFT,
    _PAGE_MARGIN_RIGHT,
    _PAGE_MARGIN_TOP,
    _text,
)
from app.common.report_document import Column, Kind, ReportDocument, ReportTable, Strong
from app.common.reporting_time import reporting_date
from app.common.statement_pdf import (
    _SUB,
    _WIDTH,
    _boxes,
    _day,
    _fit,
    _grid,
    _header,
    _heading,
    _headings,
    _line_tint,
    _money,
    _panel_tint,
    _rows_table,
    _style,
    _total_rule,
)

_SIZE = 7.5
_PAD = 7.0
_CELL = _style("ReportCell", _SIZE)
_CELL_RIGHT = _style("ReportCellRight", _SIZE, right=True)
_STRONG = _style("ReportStrong", _SIZE, bold=True)
_STRONG_RIGHT = _style("ReportStrongRight", _SIZE, bold=True, right=True)
_NOTE = _style("ReportNote", 7.5, colour=_SUB)
_DETAIL = _style("ReportDetail", 8)


def build_report_pdf(
    document: ReportDocument, owner: Any = None, logo_bytes: bytes | None = None
) -> bytes:
    """PDF bytes for a report."""
    buffer = io.BytesIO()
    template = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        # SimpleDocTemplate pads its frame by 6pt on every side.
        leftMargin=_PAGE_MARGIN_LEFT - 6,
        rightMargin=_PAGE_MARGIN_RIGHT - 6,
        topMargin=_PAGE_MARGIN_TOP - 6,
        bottomMargin=_PAGE_MARGIN_BOTTOM - 6,
        title=f"{document.title} {document.currency} {document.period_label}",
    )
    boxed = [figure for figure in document.figures if figure.boxed]
    story: list[Flowable] = [
        *_header(
            document.title, "Period ending", document.period_end, owner, logo_bytes
        ),
        _details(document),
        Spacer(1, 6 * mm),
        _boxes(
            [
                (figure.label, f"{document.currency} {_accounting(figure.amount)}", "")
                for figure in boxed
            ]
        ),
    ]
    for table in document.tables:
        if table.in_pdf:
            story += [
                Spacer(1, 7 * mm),
                _heading(table.title, table.note),
                Spacer(1, 2 * mm),
                _table(document, table),
            ]
    if document.note:
        story += [Spacer(1, 5 * mm), Paragraph(_text(document.note), _NOTE)]

    def footer(canvas: Any, page: Any) -> None:
        canvas.saveState()
        canvas.setFont(_FONT_REGULAR, 7)
        canvas.setFillColor(_SUB)
        y = _PAGE_MARGIN_BOTTOM - 14
        prepared = f"Prepared from recorded transactions · {_day(reporting_date())}"
        canvas.drawString(_PAGE_MARGIN_LEFT, y, prepared)
        canvas.drawRightString(
            A4[0] - _PAGE_MARGIN_RIGHT,
            y,
            f"{document.organisation[:80]} · Page {page.page}",
        )
        canvas.restoreState()

    template.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def _accounting(amount: Decimal) -> str:
    """Negative amounts in brackets."""
    return f"({_money(-amount)})" if amount < 0 else _money(amount)


def _details(document: ReportDocument) -> Table:
    """Period, currency and basis, side by side."""
    details = document.details
    width = _WIDTH / len(details)
    return _grid(
        [
            [
                [
                    Paragraph(_fit(label, width - 20, _NOTE), _NOTE),
                    Paragraph(_fit(value, width - 20, _DETAIL), _DETAIL),
                ]
                for label, value in details
            ]
        ],
        [width] * len(details),
        ("BACKGROUND", (0, 0), (-1, -1), _panel_tint()),
        ("BOX", (0, 0), (-1, -1), 0.75, _line_tint()),
        pad=(10, 6),
        cornerRadii=[6, 6, 6, 6],
    )


def _table(document: ReportDocument, table: ReportTable) -> Table:
    shown = [(i, column) for i, column in enumerate(table.columns) if column.width]
    share = sum(column.width for _, column in shown)
    widths = [_WIDTH * column.width / share for _, column in shown]
    first_number = next(
        (i for i, (_, column) in enumerate(shown) if _is_number(column)), len(shown)
    )

    def cells(values: Any, *, strong: bool = False) -> list[Any]:
        return [
            _cell(values[index], column, width - 2 * _PAD, strong=strong)
            for (index, column), width in zip(shown, widths, strict=True)
        ]

    data = [_headings(*(column.label for _, column in shown), right_from=first_number)]
    for row in document.rows_of(table):
        if isinstance(row, Strong):
            data.append(cells(row.values, strong=True))
        else:
            data.append(cells(row))
    if len(data) == 1:
        data.append(
            [Paragraph("No transactions", _NOTE), *[""] * (len(shown) - 1)],
        )
    if table.total is None:
        return _rows_table(data, widths)
    data.append(cells(table.total, strong=True))
    return _rows_table(data, widths, _total_rule())


def _is_number(column: Column) -> bool:
    return column.kind in (Kind.MONEY, Kind.COUNT)


def _cell(value: Any, column: Column, width: float, *, strong: bool) -> Any:
    if value is None or value == "":
        return ""
    if isinstance(value, Decimal):
        text = _accounting(value)
    elif column.kind is Kind.DATE and not isinstance(value, str):
        text = _day(value)
    else:
        text = str(value)
    if _is_number(column):
        style = _STRONG_RIGHT if strong else _CELL_RIGHT
        return Paragraph(text, style)
    style = _STRONG if strong else _CELL
    return Paragraph(_fit(text, width, style), style)
