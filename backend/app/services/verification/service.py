"""
The verification rules: who may be verified, editing, the bot, and confirming.

A drawing can be verified when it is 'extracted'; once confirmed it is 'verified'
and its verification stays readable (and frozen). The bot never writes: it only
returns a proposal, which the client applies through the same PATCH as manual edits.
"""

import uuid

from app.agents.verification_bot.graph import propose_changes
from app.agents.verification_bot.nodes import Interpreter
from app.core.config import settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.timeutils import now_ist, to_ist
from app.schemas.verification import BotRequest, BotResponse, PatchRequest, VerificationOut
from app.services.drawing_repository import DrawingRepository
from app.services.extraction.errors import ModelError
from app.services.extraction.service import expire_if_stale
from app.services.verification import gate
from app.services.verification.knowledge_base import KnowledgeBase, KnowledgeBaseError
from app.services.verification.patching import apply_operations
from app.services.verification.repository import VerificationRepository

logger = get_logger(__name__)

VERIFIABLE_STATUSES = ("extracted", "verified")
ANONYMOUS = "anonymous"  # until auth exists


def to_out(row) -> VerificationOut:
    """Response for a row. Gate results are computed here, never by the client."""
    confirmed = row.status == "confirmed"
    missing = [] if confirmed else gate.missing_fields(row.verified_json, settings.REQUIRED_FIELDS)
    status = row.status
    if not confirmed:
        status = "blocked_missing_fields" if missing else "pending"
    return VerificationOut(
        verification_id=row.id, drawing_id=row.drawing_id, extraction_id=row.extraction_id,
        status=status, revision=row.revision, verified_json=row.verified_json,
        missing_fields=missing, can_confirm=not confirmed and not missing,
        warnings=gate.dangling_references(row.verified_json),
        verified_by=row.verified_by, verified_at=row.verified_at,
        created_at=row.created_at, updated_at=row.updated_at,
    )


def _already_confirmed(row) -> AppError:
    return AppError(409, "VERIFICATION_ALREADY_CONFIRMED",
                    "This verification is confirmed and can no longer be changed",
                    {"verification_id": str(row.id)})


def _stale(row, given: int) -> AppError:
    return AppError(409, "STALE_REVISION",
                    f"The draft has changed: it is at revision {row.revision}, you sent {given}",
                    {"current": to_out(row).model_dump(mode="json")})


class VerificationService:
    def __init__(self, drawings: DrawingRepository, verifications: VerificationRepository) -> None:
        self.drawings = drawings
        self.verifications = verifications

    async def _drawing(self, drawing_id: uuid.UUID):
        drawing = await self.drawings.get(drawing_id)
        if drawing is None:
            raise AppError(404, "DRAWING_NOT_FOUND", f"Drawing {drawing_id} does not exist",
                           {"drawing_id": str(drawing_id)})
        drawing = await expire_if_stale(drawing, self.drawings)
        if drawing.status not in VERIFIABLE_STATUSES:
            raise AppError(409, "DRAWING_NOT_EXTRACTED",
                           "Only a drawing with a finished extraction can be verified",
                           {"status": drawing.status})
        return drawing

    async def _extraction(self, drawing):
        extraction = await self.drawings.get_latest_extraction(drawing.id)
        if extraction is None:
            raise AppError(409, "DRAWING_NOT_EXTRACTED", "No extraction stored for this drawing",
                           {"status": drawing.status})
        return extraction

    async def _get_or_create(self, drawing):
        row = await self.verifications.get_by_drawing(drawing.id)
        if row is not None:
            return row
        extraction = await self._extraction(drawing)
        return await self.verifications.create_if_absent(
            drawing_id=drawing.id, extraction_id=extraction.id,
            verified_json=extraction.raw_json,
            status=gate.draft_status(extraction.raw_json, settings.REQUIRED_FIELDS))

    async def get(self, drawing_id: uuid.UUID) -> VerificationOut:
        row = await self._get_or_create(await self._drawing(drawing_id))
        out = to_out(row)
        if out.status != row.status:  # REQUIRED_FIELDS changed since the last write
            await self.verifications.set_status(row.id, row.revision, out.status)
        return out

    async def patch(self, drawing_id: uuid.UUID, request: PatchRequest) -> VerificationOut:
        row = await self._get_or_create(await self._drawing(drawing_id))
        if row.status == "confirmed":
            raise _already_confirmed(row)
        if row.revision != request.expected_revision:
            raise _stale(row, request.expected_revision)
        new_doc, _ = apply_operations(row.verified_json, request.operations)
        updated = await self.verifications.update_draft(
            row.id, expected_revision=request.expected_revision, verified_json=new_doc,
            status=gate.draft_status(new_doc, settings.REQUIRED_FIELDS))
        if updated is None:  # someone else wrote between our read and our update
            current = await self.verifications.get_by_drawing(drawing_id)
            if current.status == "confirmed":
                raise _already_confirmed(current)
            raise _stale(current, request.expected_revision)
        logger.info("Verification draft edited", extra={
            "drawing_id": str(drawing_id), "revision": updated.revision,
            "operations": len(request.operations)})
        return to_out(updated)

    async def ask_bot(
        self, drawing_id: uuid.UUID, request: BotRequest, interpret: Interpreter
    ) -> BotResponse:
        drawing = await self._drawing(drawing_id)

        async def load_draft() -> dict:
            """Read only: without a row yet, the draft is the extraction itself."""
            row = await self.verifications.get_by_drawing(drawing.id)
            if row is None:
                if request.revision != 1:
                    raise AppError(409, "STALE_REVISION",
                                   f"The draft is at revision 1, you sent {request.revision}")
                return (await self._extraction(drawing)).raw_json
            if row.status == "confirmed":
                raise _already_confirmed(row)
            if row.revision != request.revision:
                raise _stale(row, request.revision)
            return row.verified_json

        try:
            return await propose_changes(
                instruction=request.instruction, revision=request.revision,
                load_draft=load_draft, interpret=interpret)
        except ModelError as exc:
            logger.warning("Verification bot: Gemini failed",
                           extra={"drawing_id": str(drawing_id), "error": exc.message})
            raise AppError(503, "AI_UNAVAILABLE",
                           "The AI assistant is unavailable, please try again",
                           {"reason": exc.message[:500]}) from exc

    async def confirm(
        self, drawing_id: uuid.UUID, expected_revision: int | None, knowledge_base: KnowledgeBase
    ) -> VerificationOut:
        drawing = await self._drawing(drawing_id)
        row = await self._get_or_create(drawing)
        if row.status == "confirmed":  # idempotent: no re-embedding
            return to_out(row)
        try:
            async with self.verifications.locked(row.id) as lock:
                row = lock.row  # fresh, and nobody else can change it now
                if row.status == "confirmed":
                    return to_out(row)
                if expected_revision is not None and row.revision != expected_revision:
                    raise _stale(row, expected_revision)
                missing = gate.missing_fields(row.verified_json, settings.REQUIRED_FIELDS)
                if missing:
                    raise AppError(409, "MISSING_REQUIRED_FIELDS",
                                   f"Required data is missing: {', '.join(missing)}",
                                   {"missing_fields": missing})
                verified_at = now_ist()
                # Knowledge base first: if it fails, the transaction rolls back.
                await knowledge_base.upsert_verified(
                    verification_id=row.id, drawing_id=drawing.id, file_name=drawing.file_name,
                    file_type=drawing.file_type, verified_at=to_ist(verified_at).isoformat(),
                    verified_json=row.verified_json)
                await lock.confirm(verified_by=ANONYMOUS, verified_at=verified_at)
        except KnowledgeBaseError as exc:
            logger.error("Confirm failed: knowledge base unavailable",
                         extra={"drawing_id": str(drawing_id), "error": str(exc)[:500]})
            raise AppError(503, "KNOWLEDGE_BASE_UNAVAILABLE",
                           "The knowledge base is unavailable, please try again") from exc
        logger.info("Verification confirmed", extra={
            "drawing_id": str(drawing_id), "verification_id": str(row.id)})
        return to_out(row)
