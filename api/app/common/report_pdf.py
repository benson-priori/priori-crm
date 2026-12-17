"""A4 print of any report (handoff §6), in the look of the statements.

Text that a user entered goes through ``fit``, because ReportLab reads
paragraph text as markup.
"""

from decimal import Decimal
from typing import Any

from reportlab.lib.units import mm
from reportlab.platypus import Flowable, Paragraph, Spacer, Table

from app.common.pdf_layout import (
    RADII,
    SUB,
    WIDTH,
    boxes,
    build_document,
    day,
    escape,
    fit,
    grid,
    headings,
    line_tint,
    money,
    page_footer,
    panel_tint,
    rows_table,
    section_heading,
    shrink_to,
    statement_header,
    text_style,
    total_rule,
)
from app.common.report_document import Column, Kind, ReportDocument, ReportTable, Strong
from app.common.reporting_time import reporting_date

_SIZE = 7.5
_PAD = 7.0
_CELL = text_style("ReportCell", _SIZE)
_CELL_RIGHT = text_style("ReportCellRight", _SIZE, right=True)
_STRONG = text_style("ReportStrong", _SIZE, bold=True)
_STRONG_RIGHT = text_style("ReportStrongRight", _SIZE, bold=True, right=True)
_NOTE = text_style("ReportNote", 7.5, colour=SUB)
_DETAIL = text_style("ReportDetail", 8)


def build_report_pdf(
    document: ReportDocument, owner: Any = None, logo_bytes: bytes | None = None
) -> bytes:
    """PDF bytes for a report."""
    boxed = [figure for figure in document.figures if figure.boxed]
    story: list[Flowable] = [
        *statement_header(
            document.title,
            document.date_label,
            document.period_end,
            owner,
            logo_bytes,
        ),
        _details(document),
        Spacer(1, 6 * mm),
        boxes(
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
                section_heading(table.title, table.note),
                Spacer(1, 2 * mm),
                _table(document, table),
            ]
    if document.note:
        story += [Spacer(1, 5 * mm), Paragraph(escape(document.note), _NOTE)]

    return build_document(
        story,
        title=f"{document.title} {document.currency} {document.period_label}",
        footer=page_footer(
            f"Prepared from recorded transactions · {day(reporting_date())}",
            document.organisation[:80],
        ),
    )


def _accounting(amount: Decimal) -> str:
    """Negative amounts in brackets."""
    return f"({money(-amount)})" if amount < 0 else money(amount)


def _details(document: ReportDocument) -> Table:
    """Period, currency and basis, side by side."""
    details = document.details
    width = WIDTH / len(details)
    return grid(
        [
            [
                [
                    Paragraph(fit(label, width - 20, _NOTE), _NOTE),
                    Paragraph(fit(value, width - 20, _DETAIL), _DETAIL),
                ]
                for label, value in details
            ]
        ],
        [width] * len(details),
        ("BACKGROUND", (0, 0), (-1, -1), panel_tint()),
        ("BOX", (0, 0), (-1, -1), 0.75, line_tint()),
        pad=(10, 6),
        cornerRadii=RADII,
    )


def _table(document: ReportDocument, table: ReportTable) -> Table:
    shown = [(i, column) for i, column in enumerate(table.columns) if column.width]
    share = sum(column.width for _, column in shown)
    widths = [WIDTH * column.width / share for _, column in shown]
    first_number = next(
        (i for i, (_, column) in enumerate(shown) if _is_number(column)), len(shown)
    )

    def cells(values: Any, *, strong: bool = False) -> list[Any]:
        return [
            _cell(values[index], column, width - 2 * _PAD, strong=strong)
            for (index, column), width in zip(shown, widths, strict=True)
        ]

    data = [headings(*(column.label for _, column in shown), right_from=first_number)]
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
        return rows_table(data, widths)
    data.append(cells(table.total, strong=True))
    return rows_table(data, widths, total_rule())


def _is_number(column: Column) -> bool:
    return column.kind in (Kind.MONEY, Kind.COUNT)


def _cell(value: Any, column: Column, width: float, *, strong: bool) -> Any:
    if value is None or value == "":
        return ""
    if isinstance(value, Decimal):
        text = _accounting(value)
    elif column.kind is Kind.DATE and not isinstance(value, str):
        text = day(value)
    else:
        text = str(value)
    if _is_number(column):
        style = _STRONG_RIGHT if strong else _CELL_RIGHT
        # An amount is never cut or broken over two lines: it gets smaller.
        size = shrink_to(text, width, _SIZE, style.fontName)
        if size < _SIZE:
            style = text_style("ReportShrunk", size, bold=strong, right=True)
        return Paragraph(text, style)
    style = _STRONG if strong else _CELL
    return Paragraph(fit(text, width, style), style)
