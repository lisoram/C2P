"""
GD&T symbol re-check (on unless GDT_RECHECK_ENABLED=false; off before Module 2.5 Phase B).

Why: Gemini reads numbers and datum letters reliably but misreads GD&T symbols
(◎ and ↗ as ⊥, cylindricity as circularity, symmetry as parallelism). After the first
pass, each feature control frame that has a usable box_2d is cropped from the drawing,
enlarged, and ALL crops go to Gemini in ONE call that asks only for the symbol.

- Images and single-page PDFs only. CAD routes never get here (decided in service.py).
- box_2d is Gemini's documented format: [ymin, xmin, ymax, xmax], 0-1000, origin top-left.
- raw_json is never changed. Results go to checks_json["gdt_recheck"]; which read wins
  (first pass or re-check) is deliberately NOT decided here.
- apply() never raises: any problem is logged and flagged, and the first-pass result stays.
"""

import asyncio
import io
import math
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from google.genai import types
from PIL import Image, ImageOps
from pydantic import ValidationError

from app.core.config import settings
from app.core.logging import get_logger
from app.core.pdfium import PDFIUM_LOCK
from app.schemas.extraction import GdtRecheckResult
from app.services.extraction import checks, gemini_extractor
from app.services.extraction.errors import ModelError

logger = get_logger(__name__)

PROMPT_PATH = Path(__file__).parent / "prompts" / "gdt_recheck_prompt.md"
# Bump whenever prompts/gdt_recheck_prompt.md (or the re-check schema) changes.
RECHECK_PROMPT_VERSION = "1"

MARGIN = 0.15                 # added on each side of the box, as a share of the box size
# A frame is small on a sheet (a 40 x 8 mm frame on A3 is ~13% x 3%): these only reject junk.
MIN_WIDTH_FRAC = 0.01         # box narrower than 1% of the image width = tiny
MIN_HEIGHT_FRAC = 0.004       # box shorter than 0.4% of the image height = tiny
MAX_AREA_FRAC = 0.5           # box covering more than half the sheet = not a frame
# Crops always go at high media resolution, whatever GEMINI_MEDIA_RESOLUTION says:
# the point of zooming in would be lost if Gemini downsampled the crop again.
CROP_MEDIA_RESOLUTION = "MEDIA_RESOLUTION_HIGH"
# Less budget than this left = skip instead of starting a call that would be cut off.
RECHECK_MIN_BUDGET_S = 60.0
# Extra seconds past the budget deadline before the whole re-check is cancelled (covers
# image preparation). Must stay small: the extraction as a whole times out at 8 minutes.
CUTOFF_GRACE_S = 5.0
PDF_RENDER_DPI = 300
MAX_RENDER_SIDE_PX = 6000

Box = tuple[int, int, int, int]  # left, top, right, bottom in pixels


class RecheckSkipped(Exception):
    """The re-check cannot run for this file (reason is stored as recheck_skipped)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class Crop:
    frame_id: str
    image: Image.Image


@dataclass
class Prepared:
    crops: list[Crop]
    invalid: list[tuple[str, str]]  # (frame_id, why)


@dataclass
class RecheckOutcome:
    block: dict           # goes to checks_json["gdt_recheck"]
    flags: list[dict]


@lru_cache(maxsize=1)
def load_recheck_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


# ── Boxes ────────────────────────────────────────────────────────────────────
def box_to_pixels(box, width: int, height: int) -> Box | None:
    """
    Gemini box [ymin, xmin, ymax, xmax] (0-1000) -> pixel (left, top, right, bottom).
    None if the box is unusable: not 4 numbers, outside 0-1000, min >= max, tiny,
    or covering most of the sheet.
    """
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        return None
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in box):
        return None
    ymin, xmin, ymax, xmax = box
    if min(box) < 0 or max(box) > 1000 or ymin >= ymax or xmin >= xmax:
        return None
    w_frac, h_frac = (xmax - xmin) / 1000, (ymax - ymin) / 1000
    if w_frac < MIN_WIDTH_FRAC or h_frac < MIN_HEIGHT_FRAC or w_frac * h_frac > MAX_AREA_FRAC:
        return None
    left, right = round(xmin / 1000 * width), round(xmax / 1000 * width)
    top, bottom = round(ymin / 1000 * height), round(ymax / 1000 * height)
    if right <= left or bottom <= top:
        return None
    return left, top, right, bottom


def crop_frame(image: Image.Image, px: Box, margin: float, min_height: int) -> Image.Image:
    """Crop with `margin` on each side (clamped to the image), upscale to >= min_height."""
    left, top, right, bottom = px
    mx, my = (right - left) * margin, (bottom - top) * margin
    box = (
        max(0, math.floor(left - mx)), max(0, math.floor(top - my)),
        min(image.width, math.ceil(right + mx)), min(image.height, math.ceil(bottom + my)),
    )
    crop = image.crop(box)
    if crop.height < min_height:
        scale = min_height / crop.height
        crop = crop.resize((math.ceil(crop.width * scale), min_height), Image.Resampling.LANCZOS)
    return crop


# ── Loading the drawing as one image ─────────────────────────────────────────
def load_page_image(data: bytes, mime: str) -> Image.Image:
    """Image file or single-page PDF -> RGB image. Multi-page PDFs raise RecheckSkipped."""
    if mime == "application/pdf":
        import pypdfium2 as pdfium

        with PDFIUM_LOCK:
            pdf = pdfium.PdfDocument(data)
            try:
                if len(pdf) != 1:
                    raise RecheckSkipped("multi_page")
                page = pdf[0]
                w_pt, h_pt = page.get_size()
                scale = min(PDF_RENDER_DPI / 72, MAX_RENDER_SIDE_PX / max(w_pt, h_pt))
                return page.render(scale=scale).to_pil().convert("RGB")
            finally:
                pdf.close()
    image = Image.open(io.BytesIO(data))
    return ImageOps.exif_transpose(image).convert("RGB")


def prepare_crops(data: bytes, mime: str, frames: list[dict],
                  min_height: int, margin: float = MARGIN) -> Prepared:
    """Blocking (CPU): load the drawing and cut one crop per frame with a usable box."""
    image = load_page_image(data, mime)
    crops, invalid = [], []
    for frame in frames:
        px = box_to_pixels(frame.get("box_2d"), image.width, image.height)
        if px is None:
            invalid.append((frame["id"], "missing or unusable box_2d"))
            continue
        crops.append(Crop(frame["id"], crop_frame(image, px, margin, min_height)))
    return Prepared(crops, invalid)


# ── The Gemini request ───────────────────────────────────────────────────────
def build_contents(crops: list[Crop]) -> list:
    """One request for all crops: 'Frame <id>:' label, then the image, for each frame."""
    contents: list = []
    for crop in crops:
        buf = io.BytesIO()
        crop.image.save(buf, format="PNG")
        contents.append(f"Frame {crop.frame_id}:")
        contents.append(types.Part.from_bytes(
            data=buf.getvalue(), mime_type="image/png",
            media_resolution=CROP_MEDIA_RESOLUTION,
        ))
    contents.append("Give the symbol of each frame.")
    return contents


def merge_reads(frames: list[dict], reads: dict[str, str]) -> list[dict]:
    """first_read vs re-check per frame. A frame missing from the reply has recheck null."""
    results = []
    for f in frames:
        first, again = f.get("symbol"), reads.get(f["id"])
        results.append({
            "frame_id": f["id"],
            "first_read": first,
            "recheck": again,
            "agree": None if again is None else first == again,
        })
    return results


def _flag(code: str, message: str, item_id: str | None = None, priority: str = "P1") -> dict:
    return {"code": code, "priority": priority, "item_id": item_id, "message": message}


def failed_flag(why: str, item_id: str | None = None) -> dict:
    """Drawing level (item_id None) when the re-check did not run; per frame when one is missing."""
    return _flag("GDT_RECHECK_FAILED",
                 f"GD&T symbol re-check problem: {why}. First-pass symbols are unchanged.",
                 item_id, priority="P2")


# ── Orchestration ────────────────────────────────────────────────────────────
async def run(raw_json: dict, data: bytes, mime: str, deadline: float | None) -> RecheckOutcome | None:
    """
    Re-check every frame in raw_json. None if there is nothing to do (no frames).
    Raises on failure; use apply() for the never-raising version.
    """
    frames = [g for g in raw_json.get("gdt", []) if g.get("kind") == "frame"]
    if not frames:
        return None
    if deadline is None:
        deadline = time.monotonic() + gemini_extractor.TOTAL_BUDGET_S

    def skipped(reason: str, flag: dict | None) -> RecheckOutcome:
        return RecheckOutcome(
            {"recheck_prompt_version": RECHECK_PROMPT_VERSION, "recheck_skipped": reason,
             "results": []}, [flag] if flag else [])

    if deadline - time.monotonic() < RECHECK_MIN_BUDGET_S:
        return skipped("budget", failed_flag("not enough of the Gemini time budget was left"))
    try:
        prepared = await asyncio.to_thread(
            prepare_crops, data, mime, frames, settings.GDT_RECHECK_MIN_HEIGHT_PX)
    except RecheckSkipped as exc:
        # Known v1 limit (boxes are only trusted on single-page PDFs): recorded, not an error.
        return skipped(exc.reason, failed_flag(f"skipped ({exc.reason})"))

    flags = [
        _flag("GDT_BOX_INVALID", f"GD&T frame '{fid}' has no usable box ({why}); "
                                 "it was not re-checked.", fid)
        for fid, why in prepared.invalid
    ]
    block = {"recheck_prompt_version": RECHECK_PROMPT_VERSION, "results": []}
    if not prepared.crops:
        return RecheckOutcome(block, flags)

    started = time.monotonic()
    budget_left_s = deadline - started
    try:
        response, model = await gemini_extractor.generate(
            build_contents(prepared.crops), deadline=deadline,
            system_prompt=load_recheck_prompt(), schema=GdtRecheckResult, purpose="gdt_recheck")
    finally:
        # Latency of the whole call (retries and waits included) vs the budget it started
        # with: the data for tuning RECHECK_MIN_BUDGET_S.
        logger.info("GD&T re-check call finished", extra={
            "latency_s": round(time.monotonic() - started, 2),
            "budget_left_at_start_s": round(budget_left_s, 1),
            "crops": len(prepared.crops),
        })
    try:
        parsed = GdtRecheckResult.model_validate_json(response.text)
    except ValidationError as exc:
        raise ModelError(f"GD&T re-check reply does not match its schema: "
                         f"{exc.error_count()} error(s)") from exc

    sent_ids = {c.frame_id for c in prepared.crops}
    reads: dict[str, str] = {}
    for item in parsed.frames:
        if item.frame_id in sent_ids:
            reads.setdefault(item.frame_id, item.symbol)
    sent = [f for f in frames if f["id"] in sent_ids]
    results = merge_reads(sent, reads)
    block["model"] = model
    block["results"] = results
    for r in results:
        if r["recheck"] is None:
            flags.append(failed_flag(
                f"frame '{r['frame_id']}' is missing from the re-check reply",
                item_id=r["frame_id"]))
        elif r["agree"] is False:
            flags.append(_flag(
                "GDT_SYMBOL_MISMATCH",
                f"GD&T frame '{r['frame_id']}': first read {r['first_read']}, "
                f"re-check read {r['recheck']}.", r["frame_id"]))
    return RecheckOutcome(block, flags)


async def apply(checks_json: dict, raw_json: dict, data: bytes, mime: str,
                deadline: float | None) -> None:
    """
    Run the re-check and write its results into checks_json (block + flags).
    Never raises (cancellation excepted): on any error, log, flag, keep the first pass.
    """
    timeout = (deadline - time.monotonic() + CUTOFF_GRACE_S) if deadline is not None \
        else gemini_extractor.TOTAL_BUDGET_S
    try:
        outcome = await asyncio.wait_for(run(raw_json, data, mime, deadline), max(timeout, 1))
    except Exception as exc:  # incl. ModelError, bad image, asyncio timeout
        why = f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__
        logger.warning("GD&T re-check failed; keeping first-pass result", extra={"error": why})
        checks_json["flags"].append(failed_flag(why[:300]))
        return
    if outcome is None:
        return
    checks_json["gdt_recheck"] = outcome.block
    checks_json["flags"].extend(outcome.flags)
    checks.refresh_form_flags(
        checks_json, raw_json,
        {r["frame_id"]: r["recheck"] for r in outcome.block["results"] if r["recheck"]})
    logger.info("GD&T re-check done", extra={
        "frames": len(outcome.block["results"]),
        "disagreements": sum(1 for f in outcome.flags if f["code"] == "GDT_SYMBOL_MISMATCH"),
        "skipped": outcome.block.get("recheck_skipped"),
    })
