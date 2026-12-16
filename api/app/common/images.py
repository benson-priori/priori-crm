"""Uploaded images (logos, app icons, profile pictures) sent to the browser.

The API always sends the bytes itself, whichever storage holds them. The web
app's security policy only allows images from its own address, and a storage
link would work for anyone who had it.
"""

from contextlib import closing
from dataclasses import dataclass
from typing import Any

from fastapi import Response

from app.lib.storage import StorageService

# Raster only: icons and pictures are shown to every member, and an SVG can
# carry script.
RASTER_IMAGE_TYPES = {
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
}


@dataclass(frozen=True)
class StoredImage:
    """An uploaded image, read from storage."""

    content: bytes
    media_type: str


def read_image(storage: StorageService, key: str) -> StoredImage:
    """Read an image whole; 404 when the stored file is missing.

    Uploads are size-limited, and reading first means a missing file is a
    clean 404 instead of a response that breaks off.
    """
    extension = key.rsplit(".", 1)[-1].lower() if "." in key else ""
    with closing(storage.open_file(key)) as handle:
        content = handle.read()
    return StoredImage(
        content=content,
        media_type=RASTER_IMAGE_TYPES.get(extension, "application/octet-stream"),
    )


def image_response(image: StoredImage) -> Response:
    return Response(content=image.content, media_type=image.media_type)


def image_responses(missing: str) -> dict[int | str, dict[str, Any]]:
    """OpenAPI ``responses`` for a route that serves an image."""
    return {
        200: {"content": {media: {} for media in RASTER_IMAGE_TYPES.values()}},
        404: {"description": missing},
    }
