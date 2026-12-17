"""What a report prints, apart from how.

Each report describes itself once as a :class:`ReportDocument`;
``report_pdf.py`` draws it on A4 and ``ExcelExporter.export_report`` writes it
to a workbook. Rows may come from a generator, so a document is used once.
"""

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any

from app.common.exceptions import BadRequestException


class ReportFormat(StrEnum):
    """A file a report can be downloaded as."""

    PDF = "pdf"
    EXCEL = "xlsx"

    @property
    def media_type(self) -> str:
        if self is ReportFormat.PDF:
            return "application/pdf"
        return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class Kind(StrEnum):
    """How a column's values read; all but text and dates align right."""

    TEXT = "text"
    DATE = "date"
    MONEY = "money"
    COUNT = "count"


@dataclass(frozen=True, slots=True)
class Column:
    """One column. ``width`` is its share of the page; 0 leaves it to Excel."""

    label: str
    kind: Kind = Kind.TEXT
    width: float = 0.0


@dataclass(frozen=True, slots=True)
class Strong:
    """A heading or total row among the others."""

    values: Sequence[Any]


type Row = Sequence[Any] | Strong


@dataclass(frozen=True, slots=True)
class ReportTable:
    """A titled table; ``total`` is its last row."""

    title: str
    columns: Sequence[Column]
    rows: Iterable[Row]
    total: Sequence[Any] | None = None
    note: str = ""
    #: Excel: on the transactions sheet rather than the summary.
    is_transactions: bool = False
    in_pdf: bool = True


@dataclass(frozen=True, slots=True)
class ReportFigure:
    """A key amount. The PDF shows those with ``boxed`` at the top."""

    label: str
    amount: Decimal
    previous: Decimal | None = None
    boxed: bool = True


@dataclass(slots=True)
class ReportDocument:
    """Everything a report prints."""

    title: str
    #: Start of the file name, such as ``sales-report``.
    slug: str
    organisation: str
    period_start: date
    period_end: date
    period_label: str
    compare_label: str | None
    currency: str
    details: Sequence[tuple[str, str]]
    figures: Sequence[ReportFigure]
    tables: Sequence[ReportTable]
    note: str = ""
    #: What the PDF writes above ``period_end``.
    date_label: str = "Period ending"
    #: Rows known before any is read, to refuse a large export up front.
    known_rows: int = 0
    rows_written: int = field(default=0, init=False)
    _max_rows: int | None = field(default=None, init=False)
    _advice: str = field(default="", init=False)

    def limit_rows(self, maximum: int, advice: str) -> None:
        """Refuse to print more than ``maximum`` rows, now or while printing."""
        self._max_rows = maximum
        self._advice = advice
        if self.known_rows > maximum:
            self._refuse()

    def rows_of(self, table: ReportTable) -> Iterator[Row]:
        """The rows of a table, counted against the limit."""
        for row in table.rows:
            self.rows_written += 1
            if self._max_rows is not None and self.rows_written > self._max_rows:
                self._refuse()
            yield row

    def _refuse(self) -> None:
        raise BadRequestException(
            f"{self.title} has more than {self._max_rows:,} rows; {self._advice}"
        )

    def file_name(self, file_format: ReportFormat) -> str:
        days = f"{self.period_start}-{self.period_end}"
        if self.period_start == self.period_end:
            days = f"{self.period_end}"
        return f"{self.slug}-{self.currency}-{days}.{file_format.value}"
