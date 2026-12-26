"""
Extraction pipeline, run as a FastAPI background task after upload:

    GridFS file -> route by file type -> (CAD parse / DWG convert) -> Gemini
    -> validate against schema -> code checks -> store extraction -> 'extracted'

Any failure marks the drawing 'failed' with an error_code; the raw file stays in
GridFS. Nothing here may raise out of run_extraction: one bad file must never
affect the service or other uploads.
"""

import asyncio
import json
import uuid
from datetime import timedelta

from google.genai import types

from app.core.config import settings
from app.core.logging import get_logger
from app.core.timeutils import now_ist, to_ist
from app.models.drawing import Drawing
from app.services.drawing_repository import DrawingRepository
from app.services.extraction import checks, gemini_extractor, recheck
from app.services.extraction.errors import ExtractionError
from app.services.extraction.file_types import info_for, sniff_vision_mime
from app.services.extraction.parsers import dwg, dxf, step
from app.services.storage import FileStorage

logger = get_logger(__name__)

# Must stay below STALE_AFTER, so a still-running job is never marked INTERRUPTED.
EXTRACTION_TIMEOUT_S = 8 * 60
STALE_AFTER = timedelta(minutes=10)
INTERRUPTED_DETAIL = (
    "Extraction was interrupted (server restart or crash) and did not finish. "
    "Please upload the file again."
)

VISION_INSTRUCTION = "Extract the manufacturing data from this drawing."
CAD_INSTRUCTION = (
    "This is not an image. It is data read from a {fmt} CAD file named '{name}' by a CAD "
    "parser. Use it in place of looking at the drawing: texts and block attributes on "
    "title-block layers/blocks are title block content; everything else is drawing area. "
    "Extract the manufacturing data from it.\n\n{payload}"
)


async def build_model_input(file_type: str, file_name: str, data: bytes) -> list:
    """Turn the stored file into Gemini `contents` according to its route."""
    info = info_for(file_type)
    if info.route == "vision":
        resolution = settings.GEMINI_MEDIA_RESOLUTION
        part = types.Part.from_bytes(
            data=data,
            mime_type=sniff_vision_mime(data, info.mime_type),
            media_resolution=f"MEDIA_RESOLUTION_{resolution.upper()}" if resolution else None,
        )
        return [part, VISION_INSTRUCTION]

    if info.route == "dwg":
        data = await asyncio.to_thread(dwg.convert_to_dxf, data, settings.ODA_CONVERTER_PATH)

    if info.route in ("dxf", "dwg"):
        summary = await asyncio.to_thread(dxf.summarize_dxf_bytes, data)
        fmt = "DXF" if info.route == "dxf" else f"{file_type.upper()} (converted to DXF)"
    else:  # step
        summary = await asyncio.to_thread(step.summarize_step_bytes, data)
        fmt = "STEP"

    payload = json.dumps(summary, ensure_ascii=False, separators=(",", ":"))
    return [CAD_INSTRUCTION.format(fmt=fmt, name=file_name, payload=payload)]


async def _extract(drawing_id: uuid.UUID, repo: DrawingRepository, storage: FileStorage) -> None:
    drawing = await repo.get(drawing_id)
    if drawing is None:
        logger.error("Extraction: drawing not found", extra={"drawing_id": str(drawing_id)})
        return
    data = await storage.read(drawing.mongo_file_id)
    contents = await build_model_input(drawing.file_type, drawing.file_name, data)
    output = await gemini_extractor.extract(contents)

    raw_json = output.result.to_storage()
    checks_json = checks.run_checks(raw_json)
    # Traceability: which prompt and model produced raw_json (rules_version is set by checks)
    checks_json["prompt_version"] = gemini_extractor.PROMPT_VERSION
    checks_json["model"] = output.model
    # Optional second read of the GD&T symbols (images/PDFs only). Never raises: on any
    # problem it adds a flag and the first-pass result is stored as usual.
    info = info_for(drawing.file_type)
    if settings.GDT_RECHECK_ENABLED and info.route == "vision":
        try:
            await recheck.apply(checks_json, raw_json, data,
                                sniff_vision_mime(data, info.mime_type), output.deadline)
        except Exception as exc:  # apply() guards itself; this is the last line of defence
            logger.exception("GD&T re-check crashed; keeping first-pass result")
            checks_json["flags"].append(recheck.failed_flag(f"{type(exc).__name__}: {exc}"[:300]))
    if not await repo.save_extraction(drawing_id, raw_json, checks_json):
        logger.warning("Extraction finished after drawing left 'uploaded'; result discarded",
                       extra={"drawing_id": str(drawing_id)})
        return
    logger.info("Extraction stored", extra={
        "drawing_id": str(drawing_id),
        "file_type": drawing.file_type,
        "flags": len(checks_json["flags"]),
    })


async def run_extraction(
    drawing_id: uuid.UUID,
    repo: DrawingRepository | None = None,
    storage: FileStorage | None = None,
) -> None:
    """Background-task entry point. Never raises."""
    repo = repo or DrawingRepository()
    storage = storage or FileStorage()
    log_ctx = {"drawing_id": str(drawing_id)}
    try:
        await asyncio.wait_for(_extract(drawing_id, repo, storage), EXTRACTION_TIMEOUT_S)
        return
    except ExtractionError as exc:
        code, detail = exc.code, exc.message
        logger.warning("Extraction failed", extra={**log_ctx, "error_code": code, "error": detail})
    except asyncio.TimeoutError:
        code, detail = "EXTRACTION_FAILED", f"Extraction timed out after {EXTRACTION_TIMEOUT_S}s"
        logger.warning("Extraction timed out", extra=log_ctx)
    except Exception as exc:  # last-resort guard: unexpected bug or storage outage
        code, detail = "EXTRACTION_FAILED", f"Unexpected error: {type(exc).__name__}: {exc}"
        logger.exception("Extraction crashed", extra=log_ctx)

    try:
        await repo.mark_failed(drawing_id, code, detail)
    except Exception:
        logger.exception("Could not mark drawing as failed", extra=log_ctx)


# ── Stuck-upload handling ────────────────────────────────────────────────────
async def sweep_stale_uploads(repo: DrawingRepository | None = None) -> None:
    """On startup: drawings 'uploaded' for > 10 min can't have a live job any more."""
    repo = repo or DrawingRepository()
    try:
        count = await repo.fail_stale_uploads(STALE_AFTER, INTERRUPTED_DETAIL)
        logger.info("Startup sweep of stuck uploads done", extra={"marked_interrupted": count})
    except Exception:
        logger.exception("Startup sweep of stuck uploads failed")


async def expire_if_stale(drawing: Drawing, repo: DrawingRepository) -> Drawing:
    """
    On read: a drawing still 'uploaded' after 10 min is marked INTERRUPTED.
    Covers restarts that happened less than 10 min after upload, which the
    startup sweep alone would leave stuck forever.
    """
    if drawing.status != "uploaded" or now_ist() - to_ist(drawing.created_at) <= STALE_AFTER:
        return drawing
    await repo.mark_failed(drawing.id, "INTERRUPTED", INTERRUPTED_DETAIL)
    return await repo.get(drawing.id) or drawing
