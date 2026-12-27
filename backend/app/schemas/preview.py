"""Response model for /api/v1/drawings/{id}/preview."""

from typing import Literal

from pydantic import BaseModel


class PreviewPage(BaseModel):
    width: float   # image: pixels; PDF: points (1/72 inch)
    height: float


class PreviewOut(BaseModel):
    kind: Literal["image", "pdf", "none"]  # none: this file type has no preview
    file_type: str
    pages: list[PreviewPage]
