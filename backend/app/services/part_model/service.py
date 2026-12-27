"""
Module 2.5, Step 5: generate, read, edit, suggest stock for and confirm a part model.

Generation is synchronous (up to PART_MODEL_TIMEOUT_S, 180 s): the request waits for
Gemini. Only one generation per drawing runs at a time (repository.generation_lock); a
failed generation writes nothing, so the previous version stays as it was.

A confirmed part model is final: PATCH and stock-suggestion answer 409
PART_MODEL_CONFIRMED; to change it, generate a new version.
"""

import uuid
from collections.abc import Awaitable, Callable
from typing import get_args

from app.core.config import settings
from app.core.errors import AppError
from app.core.logging import get_logger
from app.models.drawing import Drawing
from app.models.part_model import PartModel
from app.schemas.part_model import (
    FEATURE_TYPE_NAMES,
    FEATURE_TYPES,
    OPTIONAL_PARAMS,
    REQUIRED_PARAMS,
    ROTATIONAL_TYPES,
    Face,
    FeatureTypeInfo,
    GateIssue,
    GenerateRequest,
    MaterialInfo,
    PartFeatures,
    PartModelConfirmRequest,
    PartModelGenerated,
    PartModelOut,
    PartModelPatchRequest,
    PartModelVocabulary,
    PartModelWithSuggestion,
    RejectedFeature,
    Stock,
    StockCatalogItemOut,
    StockSuggestion,
    StockSuggestionRequest,
)
from app.services.extraction.errors import ModelError
from app.services.part_model.failures import classify
from app.services.part_model.gate import gate_issues, overlap_warnings
from app.services.part_model.material import MaterialLookup
from app.services.part_model.patching import apply_part_patch
from app.services.part_model.repository import PartModelRepository, Snapshot
from app.services.part_model.stock import is_round_part, suggest_stock
from app.services.part_model.structuring import StructuringResult, structure_features

logger = get_logger(__name__)

# (drawing, confirmed verified_json, material lookup) -> result; raises ModelError
Structurer = Callable[[Drawing, dict, MaterialLookup], Awaitable[StructuringResult]]


async def structure_from_file(
    drawing: Drawing, verified: dict, aliases: MaterialLookup
) -> StructuringResult:
    """The real structurer: the original file (as Module 1 sends it to Gemini, without
    Module 1's extraction instruction) + the verified facts."""
    from app.services.extraction.service import VISION_INSTRUCTION, build_model_input
    from app.services.storage import get_file_storage

    data = await get_file_storage().read(drawing.mongo_file_id)
    contents = await build_model_input(drawing.file_type, drawing.file_name, data)
    contents = [c for c in contents if c != VISION_INSTRUCTION]
    return await structure_features(verified, contents, aliases)


def get_structurer() -> Structurer:
    """FastAPI dependency (tests replace it with a fake)."""
    return structure_from_file


def _status(issues: list[GateIssue]) -> str:
    return "blocked_missing_fields" if issues else "draft"


def _issues(row: PartModel) -> list[GateIssue]:
    stock = Stock.model_validate(row.stock_json) if row.stock_json else None
    return gate_issues(PartFeatures.model_validate(row.features_json), stock)


def to_out(row: PartModel) -> PartModelOut:
    gen = row.generation_json or {}
    issues = _issues(row)
    warnings = overlap_warnings(PartFeatures.model_validate(row.features_json))
    return PartModelOut(
        part_model_id=row.id,
        drawing_id=row.drawing_id,
        verification_id=row.verification_id,
        verification_version=row.verification_version,
        version=row.version,
        status=row.status,
        revision=row.revision,
        features_json=PartFeatures.model_validate(row.features_json),
        stock_json=Stock.model_validate(row.stock_json) if row.stock_json else None,
        missing_fields=issues,
        warnings=warnings,
        can_confirm=not issues and row.status != "confirmed",
        rejected_features=[
            RejectedFeature.model_validate(r) for r in gen.get("rejected_features", [])
        ],
        generation_notes=gen.get("notes", []),
        generated_by=row.generated_by,
        generation_model=gen.get("model"),
        prompt_version=gen.get("prompt_version"),
        created_at=row.created_at,
        updated_at=row.updated_at,
        confirmed_at=row.confirmed_at,
        confirmed_by=row.confirmed_by,
    )


def _confirmed(row: PartModel) -> AppError:
    return AppError(
        409,
        "PART_MODEL_CONFIRMED",
        f"Part model version {row.version} is confirmed and can no longer be changed; "
        "generate a new version to change it",
        {"part_model_id": str(row.id), "version": row.version},
    )


def _stale(row: PartModel, given: int) -> AppError:
    return AppError(
        409,
        "STALE_REVISION",
        f"The part model has changed: it is at revision {row.revision}, you sent {given}",
        {"current": to_out(row).model_dump(mode="json")},
    )


class PartModelService:
    def __init__(self, repo: PartModelRepository) -> None:
        self.repo = repo

    # ── lookups ──────────────────────────────────────────────────────────────
    async def _drawing(self, drawing_id: uuid.UUID) -> Drawing:
        drawing = await self.repo.drawing(drawing_id)
        if drawing is None:
            raise AppError(
                404,
                "DRAWING_NOT_FOUND",
                f"Drawing {drawing_id} does not exist",
                {"drawing_id": str(drawing_id)},
            )
        return drawing

    async def _latest(self, drawing_id: uuid.UUID) -> PartModel:
        await self._drawing(drawing_id)
        row = await self.repo.latest(drawing_id)
        if row is None:
            raise AppError(
                404,
                "PART_MODEL_NOT_FOUND",
                "No part model has been generated for this drawing yet",
                {"drawing_id": str(drawing_id)},
            )
        return row

    async def _catalog(self) -> list[StockCatalogItemOut]:
        return [
            StockCatalogItemOut.model_validate(i, from_attributes=True)
            for i in await self.repo.stock_catalog()
        ]

    async def _check_materials(self, *codes: str | None) -> None:
        unknown = sorted({c for c in codes if c} - await self.repo.material_codes())
        if unknown:
            raise AppError(
                422,
                "UNKNOWN_MATERIAL",
                f"Not a tooling material code: {', '.join(unknown)}",
                {"material_codes": unknown},
            )

    # ── generate ─────────────────────────────────────────────────────────────
    async def generate(
        self, drawing_id: uuid.UUID, request: GenerateRequest, structurer: Structurer
    ) -> PartModelGenerated:
        drawing = await self._drawing(drawing_id)
        snapshot: Snapshot | None = await self.repo.confirmed_snapshot(drawing_id)
        if snapshot is None:
            raise AppError(
                409,
                "VERIFICATION_NOT_CONFIRMED",
                "Confirm the drawing's verification before generating a part model",
                {"drawing_id": str(drawing_id)},
            )
        if request.stock is not None:
            await self._check_materials(request.stock.material_code)
        aliases = await self.repo.material_lookup()
        catalog = await self._catalog()
        allowance = (
            request.allowance_per_side_mm
            if request.allowance_per_side_mm is not None
            else settings.STOCK_ALLOWANCE_PER_SIDE_MM
        )

        async with self.repo.generation_lock(drawing_id) as generation:
            try:
                result = await structurer(drawing, snapshot.verified_json, aliases)
            except ModelError as exc:
                # the API answer is the same for every failure; the log says which it was
                failure = classify(exc)
                logger.error(
                    "Part-model generation failed",
                    extra={
                        "drawing_id": str(drawing_id),
                        "error": str(exc)[:500],
                        "failure": failure.as_dict(),
                    },
                )
                raise AppError(
                    503,
                    "AI_UNAVAILABLE",
                    "The AI service is unavailable or answered badly; nothing was "
                    "changed. Please try again.",
                ) from exc

            part = result.part
            notes = list(result.notes)
            suggestion: StockSuggestion | None = None
            if request.stock is not None:
                stock = request.stock
            else:
                suggestion = suggest_stock(
                    part.bounding_box,
                    part.material.material_code,
                    catalog,
                    allowance,
                    round_part=is_round_part(part.features),
                )
                stock = suggestion.stock
                if stock is None and suggestion.reason:
                    notes.append(f"Stock not suggested: {suggestion.reason}")

            issues = gate_issues(part, stock)
            row = await generation.insert(
                verification_id=snapshot.verification_id,
                verification_version=snapshot.version,
                features_json=part.model_dump(mode="json"),
                stock_json=stock.model_dump(mode="json") if stock else None,
                status=_status(issues),
                generated_by=result.generated_by,
                generation_json={
                    "model": result.model,
                    "prompt_version": result.prompt_version,
                    "rejected_features": [
                        r.model_dump(mode="json") for r in result.rejected_features
                    ],
                    "notes": notes,
                    "temperature": result.temperature,
                    # Gemini's answer exactly as returned, before any check (not in the API)
                    "raw_output": result.raw_output,
                },
            )
        logger.info(
            "Part model generated",
            extra={
                "drawing_id": str(drawing_id),
                "version": row.version,
                "features": len(part.features),
                "rejected_features": len(result.rejected_features),
                "status": row.status,
            },
        )
        return PartModelGenerated(**to_out(row).model_dump(), stock_suggestion=suggestion)

    # ── read ─────────────────────────────────────────────────────────────────
    async def get(self, drawing_id: uuid.UUID) -> PartModelOut:
        return to_out(await self._latest(drawing_id))

    async def vocabulary(self) -> PartModelVocabulary:
        return PartModelVocabulary(
            feature_types=[
                FeatureTypeInfo(
                    code=t,
                    name=FEATURE_TYPE_NAMES[t],
                    rotational=t in ROTATIONAL_TYPES,
                    required_params=list(REQUIRED_PARAMS[t]),
                    optional_params=list(OPTIONAL_PARAMS[t]),
                )
                for t in FEATURE_TYPES
            ],
            faces=list(get_args(Face)),
            materials=[MaterialInfo(**m) for m in await self.repo.materials()],
        )

    async def list_stock(
        self, material_code: str | None, shape: str | None
    ) -> list[StockCatalogItemOut]:
        return [
            StockCatalogItemOut.model_validate(i, from_attributes=True)
            for i in await self.repo.stock_catalog(material_code=material_code, shape=shape)
        ]

    # ── edit ─────────────────────────────────────────────────────────────────
    async def _write(
        self, row: PartModel, expected: int, part: PartFeatures, stock: Stock | None
    ) -> PartModel:
        updated = await self.repo.update_draft(
            row.id,
            expected_revision=expected,
            features_json=part.model_dump(mode="json"),
            stock_json=stock.model_dump(mode="json") if stock else None,
            status=_status(gate_issues(part, stock)),
        )
        if updated is None:
            current = await self._latest(row.drawing_id)
            if current.id == row.id and current.status == "confirmed":
                raise _confirmed(current)
            raise _stale(current, expected)
        return updated

    def _check_editable(self, row: PartModel, expected: int | None) -> None:
        if row.status == "confirmed":
            raise _confirmed(row)
        if expected is not None and row.revision != expected:
            raise _stale(row, expected)

    def _check_version(self, row: PartModel, expected: int | None) -> None:
        """A change made on an older version must not land on a newer one with the same
        revision number."""
        if expected is not None and row.version != expected:
            raise _stale(row, row.revision)

    async def assistant_data(self, drawing_id: uuid.UUID, version: int, revision: int) -> dict:
        """What the assistant may look at for the model on screen. Reads only."""
        row = await self._latest(drawing_id)
        if (row.version, row.revision) != (version, revision):
            raise _stale(row, revision)
        latest = await self.repo.confirmed_snapshot(drawing_id)
        gen = row.generation_json or {}
        return dict(
            features_json=row.features_json,
            stock_json=row.stock_json,
            version=row.version,
            revision=row.revision,
            confirmed=row.status == "confirmed",
            verification_version=row.verification_version,
            verified=await self.repo.snapshot(row.verification_id, row.verification_version),
            latest_verification=latest.version if latest else None,
            rejected=gen.get("rejected_features", []),
            notes=gen.get("notes", []),
            materials=await self.repo.materials(),
            catalog=await self._catalog(),
        )

    async def patch(self, drawing_id: uuid.UUID, request: PartModelPatchRequest) -> PartModelOut:
        row = await self._latest(drawing_id)
        self._check_version(row, request.expected_version)
        self._check_editable(row, request.expected_revision)
        verified = await self.repo.snapshot(row.verification_id, row.verification_version)
        part, stock = apply_part_patch(
            row.features_json,
            row.stock_json,
            request.operations,
            verified=verified,
            material_codes=await self.repo.material_codes(),
        )
        updated = await self._write(row, request.expected_revision, part, stock)
        logger.info(
            "Part model edited",
            extra={
                "drawing_id": str(drawing_id),
                "version": updated.version,
                "revision": updated.revision,
                "operations": len(request.operations),
            },
        )
        return to_out(updated)

    async def suggest_stock(
        self, drawing_id: uuid.UUID, request: StockSuggestionRequest
    ) -> PartModelWithSuggestion:
        """Suggest stock for the current draft; a suggestion found is stored as its stock
        (anything else leaves the draft unchanged)."""
        row = await self._latest(drawing_id)
        self._check_version(row, request.expected_version)
        self._check_editable(row, request.expected_revision)
        part = PartFeatures.model_validate(row.features_json)
        allowance = (
            request.allowance_per_side_mm
            if request.allowance_per_side_mm is not None
            else settings.STOCK_ALLOWANCE_PER_SIDE_MM
        )
        suggestion = suggest_stock(
            part.bounding_box,
            part.material.material_code,
            await self._catalog(),
            allowance,
            round_part=is_round_part(part.features),
        )
        if suggestion.stock is not None:
            row = await self._write(row, row.revision, part, suggestion.stock)
        return PartModelWithSuggestion(**to_out(row).model_dump(), stock_suggestion=suggestion)

    # ── confirm ──────────────────────────────────────────────────────────────
    async def confirm(
        self, drawing_id: uuid.UUID, request: PartModelConfirmRequest, confirmed_by: str
    ) -> PartModelOut:
        """Idempotent: confirming the confirmed latest version returns it unchanged."""
        row = await self._latest(drawing_id)
        if row.status == "confirmed":
            return to_out(row)
        if request.expected_revision is not None and row.revision != request.expected_revision:
            raise _stale(row, request.expected_revision)
        issues = _issues(row)
        if issues:
            raise AppError(
                409,
                "PART_MODEL_INCOMPLETE",
                f"{len(issues)} problem(s) must be fixed before confirming",
                {
                    "issues": [i.model_dump() for i in issues],
                    "part_model_id": str(row.id),
                    "revision": row.revision,
                },
            )
        confirmed = await self.repo.confirm(
            row.id, expected_revision=row.revision, confirmed_by=confirmed_by
        )
        if confirmed is None:
            current = await self._latest(drawing_id)
            if current.id == row.id and current.status == "confirmed":
                return to_out(current)  # confirmed by a concurrent request
            raise _stale(current, row.revision)
        logger.info(
            "Part model confirmed",
            extra={"drawing_id": str(drawing_id), "version": confirmed.version},
        )
        return to_out(confirmed)
