"""
Pictures of an uploaded drawing, for the side panel. Nothing uploaded is ever handed to the
browser as a document: a JPEG or PNG is sent as it is once its first bytes prove it is one,
and a PDF is drawn here, a page or a region of a page at a time, and sent as a PNG.

The functions are blocking (CPU): call them with asyncio.to_thread.
"""

import io
from dataclasses import dataclass

import pypdfium2 as pdfium
from PIL import Image

from app.core.errors import AppError
from app.core.pdfium import PDFIUM_LOCK
from app.services.extraction.file_types import sniff_vision_mime

PREVIEWABLE = ("jpeg", "png", "pdf")   # drawings.file_type values with a preview
MAX_SIDE_PX = 2400                     # longest side of a rendered picture
MAX_DPI = 1200                         # zooming in past this adds nothing
MIN_REGION = 0.005                     # smallest region, as a fraction of the page
_EXIF_ORIENTATION = 0x0112


@dataclass(frozen=True)
class Region:
    """A part of a page as fractions of it, measured from the top left corner."""

    x: float = 0.0
    y: float = 0.0
    w: float = 1.0
    h: float = 1.0


def _unavailable(reason: str) -> AppError:
    return AppError(409, "PREVIEW_UNAVAILABLE", reason)


def _no_such_page(page: int, pages: int) -> AppError:
    return AppError(404, "PAGE_NOT_FOUND", f"The drawing has no page {page}",
                    {"page": page, "pages": pages})


def _mime(data: bytes) -> str:
    """The real type, from the first bytes. The name and the upload's claim don't count."""
    mime = sniff_vision_mime(data, "")
    if not mime:
        raise _unavailable("This file is not a readable JPEG, PNG or PDF")
    return mime


def _image_size(data: bytes) -> tuple[int, int]:
    """Width and height as a browser shows it (EXIF rotation applied). Reads the header only."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            width, height = image.size
            turned = image.getexif().get(_EXIF_ORIENTATION) in (5, 6, 7, 8)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise _unavailable("This image can't be opened") from exc
    return (height, width) if turned else (width, height)


def describe(data: bytes) -> tuple[str, list[tuple[float, float]]]:
    """("image" | "pdf", the size of each page)."""
    if _mime(data) != "application/pdf":
        return "image", [_image_size(data)]
    with PDFIUM_LOCK:
        try:
            pdf = pdfium.PdfDocument(data)
            try:
                sizes = []
                for index in range(len(pdf)):
                    page = pdf[index]
                    sizes.append(page.get_size())
                    page.close()
            finally:
                pdf.close()
        except pdfium.PdfiumError as exc:
            raise _unavailable("This PDF can't be opened (damaged or password-protected)") from exc
    return "pdf", sizes


def _render(data: bytes, number: int, region: Region, width: int) -> Image.Image:
    with PDFIUM_LOCK:
        try:
            pdf = pdfium.PdfDocument(data)
            try:
                if not 1 <= number <= len(pdf):
                    raise _no_such_page(number, len(pdf))
                page = pdf[number - 1]
                page_w, page_h = page.get_size()
                x, y = region.x, region.y
                w, h = min(region.w, 1 - x), min(region.h, 1 - y)
                # pixels per point: what was asked for, within the two limits
                scale = min(width / (w * page_w), MAX_SIDE_PX / (h * page_h), MAX_DPI / 72)
                # what to cut off each side, in points: left, bottom, right, top
                crop = (x * page_w, max(0.0, 1 - y - h) * page_h,
                        max(0.0, 1 - x - w) * page_w, y * page_h)
                bitmap = page.render(scale=scale, crop=crop)
                image = bitmap.to_pil().convert("RGB")  # a copy: the bitmap can go
                bitmap.close()
                page.close()
                return image
            finally:
                pdf.close()
        except pdfium.PdfiumError as exc:
            raise _unavailable("This PDF page can't be drawn") from exc


def picture(data: bytes, page: int, region: Region, width: int) -> tuple[bytes, str]:
    """(bytes, media type) of one page. `region` and `width` apply to PDFs: an image is sent
    whole and unchanged, and the browser does the zooming."""
    mime = _mime(data)
    if mime != "application/pdf":
        if page != 1:
            raise _no_such_page(page, 1)
        _image_size(data)  # refuse one that can't be opened
        return data, mime
    out = io.BytesIO()
    _render(data, page, region, width).save(out, format="PNG")  # outside the lock
    return out.getvalue(), "image/png"
