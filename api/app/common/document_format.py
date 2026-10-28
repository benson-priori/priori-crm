"""How generated documents write dates, currencies and brand colours.

PDFs and Excel exports read the format through ``current_document_format()``:
the format set for the current render with ``use_document_format`` (an issued
document's frozen snapshot), or else the organisation's live settings.

``"default"`` styles keep each call site's original output, so an
organisation that never touched Locale and formats gets byte-identical
documents.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

# The labels each style writes. "default" is resolved per call site.
_SYMBOLS = {"USD": "$", "KES": "Ksh"}

_STRFTIME = {
    "day_month_year": "%d %b %Y",
    "month_day_year": "%b %d, %Y",
    "numeric": "%d/%m/%Y",
    "iso": "%Y-%m-%d",
}

_EXCEL_DATE = {
    "day_month_year": "DD MMM YYYY",
    "month_day_year": "MMM DD, YYYY",
    "numeric": "DD/MM/YYYY",
    "iso": "YYYY-MM-DD",
}


@dataclass(frozen=True)
class DocumentFormat:
    """The date, currency and colour choices for one rendered document.

    Colours of ``None`` keep the original palette: ``header_colour`` fills
    table headers, ``accent_colour`` fills statement summary headers and
    tints highlighted rows.
    """

    date_style: str = "default"
    currency_display: str = "default"
    header_colour: str | None = None
    accent_colour: str | None = None

    @classmethod
    def from_settings(cls, resolved: Any) -> "DocumentFormat":
        """The live organisation settings (``cache.ResolvedSettings``)."""
        from app.modules.settings.sections import (
            DEFAULT_PRIMARY_COLOUR,
            DEFAULT_SECONDARY_COLOUR,
        )

        colours = resolved.colours
        header = colours.document_header or colours.secondary
        accent = colours.document_accent or colours.primary
        return cls(
            date_style=resolved.locale.date_style,
            currency_display=resolved.locale.currency_display,
            header_colour=None if header == DEFAULT_SECONDARY_COLOUR else header,
            accent_colour=None if accent == DEFAULT_PRIMARY_COLOUR else accent,
        )

    @classmethod
    def from_snapshot(cls, snapshot: Any) -> "DocumentFormat":
        """The look frozen on an issued document's owner snapshot."""
        return cls(
            date_style=getattr(snapshot, "date_style", None) or "default",
            currency_display=getattr(snapshot, "currency_display", None) or "default",
            header_colour=getattr(snapshot, "header_colour", None),
            accent_colour=getattr(snapshot, "accent_colour", None),
        )


_current: ContextVar[DocumentFormat | None] = ContextVar(
    "document_format", default=None
)


@contextmanager
def use_document_format(fmt: DocumentFormat | None) -> Iterator[None]:
    """Render with ``fmt`` inside the block (``None`` = live settings)."""
    token = _current.set(fmt)
    try:
        yield
    finally:
        _current.reset(token)


def current_document_format() -> DocumentFormat:
    """The format of the render in progress, else the live settings."""
    fmt = _current.get()
    if fmt is not None:
        return fmt
    from app.modules.settings import cache

    return DocumentFormat.from_settings(cache.current())


def format_document_date(
    value: date | datetime | None, default_pattern: str, empty: str = "—"
) -> str:
    """Write a date in the organisation's style, or ``default_pattern``."""
    if value is None:
        return empty
    pattern = _STRFTIME.get(current_document_format().date_style, default_pattern)
    return value.strftime(pattern)


def currency_label(code: str | None, default_labels: dict[str, str]) -> str:
    """The label written before an amount in ``code``.

    ``default_labels`` is the call site's original mapping, used when the
    organisation keeps the default display.
    """
    code = (code or "").upper()
    display = current_document_format().currency_display
    if display == "symbol":
        return _SYMBOLS.get(code, code)
    if display == "code":
        return code
    return default_labels.get(code, code)


def excel_date_format(default_format: str) -> str:
    """The Excel number format for dates in the organisation's style."""
    return _EXCEL_DATE.get(current_document_format().date_style, default_format)
