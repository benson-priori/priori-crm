"""Files a person downloads: their names and their responses."""

import io
import re

from fastapi.responses import StreamingResponse

PDF_MEDIA_TYPE = "application/pdf"
XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def safe_filename_token(value: str, fallback: str) -> str:
    """Reduce a value to a safe Content-Disposition filename token.

    Keeps alphanumerics, dash and underscore; collapses everything else to
    underscores so a value can never break the header or escape the filename.
    """
    return re.sub(r"[^A-Za-z0-9_-]+", "_", value).strip("_") or fallback


def pdf_file_name(number: str) -> str:
    """A document's file is called by its number, such as ``INV-0001.pdf``."""
    return f"{safe_filename_token(number, 'document')}.pdf"


def file_download(content: bytes, name: str, media_type: str) -> StreamingResponse:
    """``content`` as a download called ``name``."""
    return StreamingResponse(
        io.BytesIO(content),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def pdf_download(content: bytes, number: str) -> StreamingResponse:
    """The PDF of the document ``number`` as a download."""
    return file_download(content, pdf_file_name(number), PDF_MEDIA_TYPE)
