"""
Accepted upload types and how each is routed to Gemini.

  vision : file bytes go to Gemini directly (images, PDF)
  dxf    : parsed with ezdxf -> JSON summary -> Gemini (text input)
  dwg    : ODA File Converter -> DXF -> same as dxf. DWT (AutoCAD template) is
           stored in the binary DWG format, which ezdxf can't read, so it goes here too.
  step   : parsed with OpenCascade (cadquery-ocp-novtk) -> JSON summary -> Gemini
"""

from dataclasses import dataclass
from pathlib import PurePath
from typing import Literal

Route = Literal["vision", "dxf", "dwg", "step"]


@dataclass(frozen=True)
class FileTypeInfo:
    file_type: str          # canonical name stored in drawings.file_type
    route: Route
    mime_type: str


_CANONICAL: dict[str, FileTypeInfo] = {
    "jpeg": FileTypeInfo("jpeg", "vision", "image/jpeg"),
    "png": FileTypeInfo("png", "vision", "image/png"),
    "pdf": FileTypeInfo("pdf", "vision", "application/pdf"),
    "dxf": FileTypeInfo("dxf", "dxf", "image/vnd.dxf"),
    "dwg": FileTypeInfo("dwg", "dwg", "image/vnd.dwg"),
    "dwt": FileTypeInfo("dwt", "dwg", "application/octet-stream"),
    "step": FileTypeInfo("step", "step", "model/step"),
}

# Extension -> canonical type. ".jpg" and ".stp" are the common spellings of the same formats.
_EXTENSIONS: dict[str, str] = {
    ".jpeg": "jpeg", ".jpg": "jpeg",
    ".png": "png",
    ".pdf": "pdf",
    ".dxf": "dxf",
    ".dwg": "dwg",
    ".dwt": "dwt",
    ".step": "step", ".stp": "step",
}

ACCEPTED_EXTENSIONS: tuple[str, ...] = tuple(_EXTENSIONS)


def detect_file_type(file_name: str) -> FileTypeInfo | None:
    """Return the type info for a file name, or None if the extension isn't accepted."""
    ext = PurePath(file_name).suffix.lower()
    canonical = _EXTENSIONS.get(ext)
    return _CANONICAL[canonical] if canonical else None


_SIGNATURES: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"%PDF-", "application/pdf"),
)


def sniff_vision_mime(data: bytes, fallback: str) -> str:
    """
    Real MIME type of an image/PDF from its first bytes. Files are often renamed
    (sample 2.jpeg is really a PNG), so the extension alone can't be trusted.
    Returns `fallback` (the extension's type) if the signature isn't recognised.
    """
    for signature, mime in _SIGNATURES:
        if data.startswith(signature):
            return mime
    return fallback


def info_for(file_type: str) -> FileTypeInfo:
    """Type info for a canonical file_type already stored in Postgres."""
    return _CANONICAL[file_type]
