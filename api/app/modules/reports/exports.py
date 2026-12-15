"""Turns a report into a download: built off-thread, capped, then deleted."""

import logging
import os
import tempfile
from collections.abc import Callable
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from app.common.excel import ExcelExporter
from app.common.export_limiter import run_export
from app.common.pdf_renderer import DocumentPdfRenderer
from app.common.report_document import ReportDocument, ReportFormat
from app.common.report_pdf import build_report_pdf
from app.constants.enums import Currency
from app.lib.config import settings
from app.modules.reports.documents import ReportRequest
from app.modules.statements.schemas import ReportPeriod

logger = logging.getLogger(__name__)


def _temporary_path(file_format: ReportFormat) -> str:
    handle, path = tempfile.mkstemp(
        prefix="report-export-", suffix=f".{file_format.value}"
    )
    os.close(handle)
    return path


def _remove(path: str) -> None:
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        logger.warning(
            "Failed to remove report export", exc_info=True, extra={"path": path}
        )


async def send_report(
    request: Request,
    db: Session,
    file_format: ReportFormat,
    period: ReportPeriod,
    currency: Currency,
    build: Callable[[ReportRequest], ReportDocument],
    *,
    max_rows: int | None = None,
) -> FileResponse:
    """The report ``build`` describes, as a file that is deleted once sent.

    The audit dependency reads the row count and the path from the request, so
    a download it cannot record is never served.
    """
    path = _temporary_path(file_format)

    def generate() -> ReportDocument:
        owner, logo = DocumentPdfRenderer(db).load_live_branding()
        name = getattr(owner, "full_name", None) or ""
        document = build(ReportRequest(name, period, currency))
        if file_format is ReportFormat.PDF:
            document.limit_rows(
                settings.REPORT_PDF_MAX_ROWS,
                "choose a shorter period or download it as Excel",
            )
            Path(path).write_bytes(build_report_pdf(document, owner, logo))
        else:
            document.limit_rows(
                max_rows or settings.REPORT_EXPORT_MAX_ROWS,
                "choose a shorter period before exporting",
            )
            ExcelExporter().export_report(document, destination=path)
        return document

    try:
        document = await run_export(generate)
    except BaseException:
        _remove(path)
        raise
    request.state.report_export_metrics = {
        "exported_data_row_count": document.rows_written
    }
    request.state.report_export_path = path
    return FileResponse(
        path,
        media_type=file_format.media_type,
        filename=document.file_name(file_format),
        background=BackgroundTask(_remove, path),
    )
