"""
The verification rules: who may be verified, editing, the bot, and confirming.

A drawing can be verified when it is 'extracted'; once confirmed it is 'verified'.
Confirming needs the required sections AND no missing P1 data (gate.py). Each
confirm stores a numbered version. A confirmed verification can be reopened for
editing: the drawing stays 'verified' and the latest version stays valid (also in
the knowledge base) until the next confirm, which stores version n+1, or a discard,
which goes back to version n. The bot never writes: it only returns a proposal,
which the client applies through the same PATCH as manual edits.
"""

import uuid

from app.agents.verification_bot.graph import propose_changes
from app.agents.verification_bot.nodes import Interpreter
from app.core.config import settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.core.timeutils import now_ist, to_ist
from app.schemas.verification import (
    BotRequest,
    BotResponse,
    PatchRequest,
    VerificationOut,
    VerifiedDrawing,
    VersionOut,
    VersionSummary,
)
from app.services.drawing_repository import DrawingRepository
from app.services.extraction.errors import ModelError
from app.services.extraction.service import expire_if_stale
from app.services.verification import gate
from app.services.verification.knowledge_base import KnowledgeBase, KnowledgeBaseError
from app.services.verification.patching import apply_operations
from app.services.verification.repository import VerificationRepository

logger = get_logger(__name__)

VERIFIABLE_STATUSES = ("extracted", "verified")


def to_out(row) -> VerificationOut:
    """Response for a row. Gate results are computed here, never by the client."""
    confirmed = row.status == "confirmed"
    missing = [] if confirmed else gate.missing_fields(row.verified_json, settings.REQUIRED_FIELDS)
    review = gate.review_checks(row.verified_json)
    blocked = bool(missing) or any(c.blocking for c in review)
    status = row.status
    if not confirmed:
        status = "blocked_missing_fields" if blocked else "pending"
    return VerificationOut(
        verification_id=row.id, drawing_id=row.drawing_id, extraction_id=row.extraction_id,
        status=status, revision=row.revision, verified_json=row.verified_json,
        missing_fields=missing, can_confirm=not confirmed and not blocked,
        warnings=gate.dangling_references(row.verified_json), checks=review,
        confirmed_version=getattr(row, "confirmed_version", None),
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
        draft = gate.with_recheck_reads(extraction.raw_json, extraction.checks_json)
        return await self.verifications.create_if_absent(
            drawing_id=drawing.id, extraction_id=extraction.id,
            verified_json=draft, status=gate.draft_status(draft, settings.REQUIRED_FIELDS))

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
                extraction = await self._extraction(drawing)
                return gate.with_recheck_reads(extraction.raw_json, extraction.checks_json)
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

    async def read_draft(self, drawing_id: uuid.UUID, revision: int):
        """The data on screen, for the assistant. Reads only: it creates no row. A confirmed
        one is returned too. Returns (document, confirmed, confirmed version)."""
        drawing = await self._drawing(drawing_id)
        row = await self.verifications.get_by_drawing(drawing.id)
        if row is None:
            if revision != 1:
                raise AppError(409, "STALE_REVISION",
                               f"The draft is at revision 1, you sent {revision}")
            extraction = await self._extraction(drawing)
            draft = gate.with_recheck_reads(extraction.raw_json, extraction.checks_json)
            return draft, False, None
        if row.revision != revision:
            raise _stale(row, revision)
        return (row.verified_json, row.status == "confirmed",
                getattr(row, "confirmed_version", None))

    async def confirm(
        self,
        drawing_id: uuid.UUID,
        expected_revision: int | None,
        knowledge_base: KnowledgeBase,
        *,
        verified_by: str,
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
                blocking = gate.blocking_checks(row.verified_json)
                if blocking:
                    raise AppError(409, "P1_DATA_MISSING",
                                   f"{len(blocking)} P1 problem(s) must be fixed before "
                                   "confirming",
                                   {"checks": [c.model_dump() for c in blocking]})
                verified_at = now_ist()
                version = (getattr(row, "confirmed_version", None) or 0) + 1
                # Knowledge base first: if it fails, the transaction rolls back.
                await knowledge_base.upsert_verified(
                    verification_id=row.id, drawing_id=drawing.id, file_name=drawing.file_name,
                    file_type=drawing.file_type, verified_at=to_ist(verified_at).isoformat(),
                    verified_json=row.verified_json, version=version,
                    owner_id=drawing.owner_id)
                await lock.confirm(verified_by=verified_by, verified_at=verified_at)
        except KnowledgeBaseError as exc:
            logger.error("Confirm failed: knowledge base unavailable",
                         extra={"drawing_id": str(drawing_id), "error": str(exc)[:500]})
            raise AppError(503, "KNOWLEDGE_BASE_UNAVAILABLE",
                           "The knowledge base is unavailable, please try again") from exc
        logger.info("Verification confirmed", extra={
            "drawing_id": str(drawing_id), "verification_id": str(row.id),
            "version": row.confirmed_version})
        return to_out(row)

    # ── after confirmation: edit again, versions, list ───────────────────────
    async def _existing(self, drawing_id: uuid.UUID):
        row = await self.verifications.get_by_drawing((await self._drawing(drawing_id)).id)
        if row is None:
            raise AppError(409, "VERIFICATION_NOT_CONFIRMED",
                           "This drawing has not been confirmed yet", {})
        return row

    async def reopen(self, drawing_id: uuid.UUID, expected_revision: int | None) -> VerificationOut:
        """Make a confirmed verification editable again. The latest version stays valid."""
        row = await self._existing(drawing_id)
        if row.status != "confirmed":
            raise AppError(409, "VERIFICATION_NOT_CONFIRMED",
                           "Only a confirmed verification can be reopened; this one is "
                           "already editable", {"current": to_out(row).model_dump(mode="json")})
        updated = await self.verifications.reopen(
            row.id, status=gate.draft_status(row.verified_json, settings.REQUIRED_FIELDS),
            expected_revision=expected_revision)
        if updated is None:
            current = await self.verifications.get_by_drawing(drawing_id)
            raise _stale(current, expected_revision or row.revision)
        logger.info("Verification reopened for editing", extra={
            "drawing_id": str(drawing_id), "confirmed_version": updated.confirmed_version})
        return to_out(updated)

    async def discard(self, drawing_id: uuid.UUID, expected_revision: int | None) -> VerificationOut:
        """Throw away the edits of a reopened verification: back to its latest version."""
        row = await self._existing(drawing_id)
        if row.status == "confirmed" or not getattr(row, "confirmed_version", None):
            raise AppError(409, "NOTHING_TO_DISCARD",
                           "Only edits made after reopening a confirmed verification can be "
                           "discarded", {"status": row.status})
        async with self.verifications.locked(row.id) as lock:
            row = lock.row
            if row.status == "confirmed":
                return to_out(row)
            if expected_revision is not None and row.revision != expected_revision:
                raise _stale(row, expected_revision)
            await lock.discard()
        logger.info("Reopened verification discarded", extra={
            "drawing_id": str(drawing_id), "confirmed_version": row.confirmed_version})
        return to_out(row)

    async def versions(self, drawing_id: uuid.UUID) -> list[VersionSummary]:
        row = await self._existing(drawing_id)
        return [VersionSummary(version=v.version, verified_by=v.verified_by,
                               verified_at=v.verified_at)
                for v in await self.verifications.list_versions(row.id)]

    async def version(self, drawing_id: uuid.UUID, version: int) -> VersionOut:
        row = await self._existing(drawing_id)
        found = await self.verifications.get_version(row.id, version)
        if found is None:
            raise AppError(404, "VERSION_NOT_FOUND", f"There is no version {version}",
                           {"version": version, "latest": getattr(row, "confirmed_version", None)})
        return VersionOut(version=found.version, verified_by=found.verified_by,
                          verified_at=found.verified_at, verified_json=found.verified_json)

    async def list_all(
        self, owner_id: uuid.UUID, project_id: uuid.UUID | None = None
    ) -> list[VerifiedDrawing]:
        out = []
        for row, drawing in await self.verifications.list_with_drawings(owner_id, project_id):
            state = to_out(row)
            out.append(VerifiedDrawing(
                drawing_id=drawing.id, verification_id=row.id, file_name=drawing.file_name,
                file_type=drawing.file_type, status=state.status,
                editing=state.status != "confirmed" and bool(state.confirmed_version),
                confirmed_version=state.confirmed_version, verified_at=row.verified_at,
                updated_at=row.updated_at))
        return out
