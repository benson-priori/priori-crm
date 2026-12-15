"""What the customer and vendor statement endpoints have in common."""

import io
import re
from datetime import date
from typing import Annotated

from fastapi import Query
from fastapi.responses import StreamingResponse

from app.common.statement import StatementRange

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# The period of a statement, shared by the statement and its two exports.
PeriodStartParam = Annotated[
    date | None,
    Query(description="First day (default: 12 months before the last day)"),
]
PeriodEndParam = Annotated[date | None, Query(description="Last day (default: today)")]
StatementRangeParam = Annotated[
    StatementRange | None,
    Query(
        alias="range",
        description="Period preset, instead of dates (custom = the two dates)",
    ),
]


def safe_filename_token(value: str, fallback: str) -> str:
    """Reduce a value to a safe Content-Disposition filename token.

    Keeps alphanumerics, dash and underscore; collapses everything else to
    underscores so a value can never break the header or escape the filename.
    """
    return re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_") or fallback


def statement_file(content: bytes, name: str, media_type: str) -> StreamingResponse:
    """``content`` as a download called ``name``."""
    return StreamingResponse(
        io.BytesIO(content),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
