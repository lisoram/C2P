"""Unit tests for the extraction pipeline (Gemini and CAD steps mocked) and schema sync."""

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.core.timeutils import now_ist
from app.schemas.extraction import ExtractionResult
from app.services.extraction import service
from app.services.extraction.errors import CadParseError, ConversionError, ModelError
from tests.fakes import FakeRepo, FakeStorage, sample_extraction

DOCS = Path(__file__).resolve().parents[3] / "docs" / "modules"


def _out(result, model="test-model"):
    return service.gemini_extractor.ExtractionOutput(result=result, model=model)


def _setup(file_type="png", data=b"img"):
    repo, storage = FakeRepo(), FakeStorage()
    file_id = asyncio.run(storage.save("f", data, None))
    d = repo.add(file_type=file_type, file_name=f"part.{file_type}", mongo_file_id=file_id)
    return repo, storage, d


def _run(repo, storage, d):
    asyncio.run(service.run_extraction(d.id, repo=repo, storage=storage))


def test_success_stores_extraction_and_checks():
    repo, storage, d = _setup()
    result = ExtractionResult.model_validate(sample_extraction())
    with patch.object(service.gemini_extractor, "extract", AsyncMock(return_value=_out(result))):
        _run(repo, storage, d)
    assert d.status == "extracted" and d.extracted_at is not None
    row = repo.extractions[0]
    assert row.raw_json == result.to_storage()
    assert row.checks_json["rules_version"] == "3"
    assert row.checks_json["prompt_version"] == service.gemini_extractor.PROMPT_VERSION == "5"
    assert row.checks_json["model"] == "test-model"


def test_stored_raw_json_has_no_nulls():
    repo, storage, d = _setup()
    result = ExtractionResult.model_validate(sample_extraction())
    with patch.object(service.gemini_extractor, "extract", AsyncMock(return_value=_out(result))):
        _run(repo, storage, d)
    assert "null" not in json.dumps(repo.extractions[0].raw_json)


@pytest.mark.parametrize("exc, code", [
    (ConversionError("oda missing"), "DWG_CONVERSION_FAILED"),
    (CadParseError("bad dxf"), "CAD_PARSE_FAILED"),
    (ModelError("gemini 429"), "EXTRACTION_FAILED"),
    (RuntimeError("boom"), "EXTRACTION_FAILED"),
])
def test_failures_mark_drawing_failed_and_never_raise(exc, code):
    repo, storage, d = _setup()
    with patch.object(service, "build_model_input", AsyncMock(side_effect=exc)):
        _run(repo, storage, d)              # must not raise
    assert d.status == "failed"
    assert d.error_code == code
    assert repo.extractions == []
    assert d.mongo_file_id in storage.files  # raw file is kept


def test_dwg_without_oda_fails_as_conversion_error():
    repo, storage, d = _setup(file_type="dwg", data=b"AC1032...")
    with patch.object(service.settings, "ODA_CONVERTER_PATH", None):
        _run(repo, storage, d)
    assert (d.status, d.error_code) == ("failed", "DWG_CONVERSION_FAILED")


def test_late_result_after_interrupt_is_discarded():
    repo, storage, d = _setup()
    d.status, d.error_code = "failed", "INTERRUPTED"
    result = ExtractionResult.model_validate(sample_extraction())
    with patch.object(service.gemini_extractor, "extract", AsyncMock(return_value=_out(result))):
        _run(repo, storage, d)
    assert (d.status, d.error_code) == ("failed", "INTERRUPTED")
    assert repo.extractions == []


def test_build_model_input_routes():
    vision = asyncio.run(service.build_model_input("pdf", "a.pdf", b"%PDF"))
    assert vision[0].inline_data.mime_type == "application/pdf"

    with patch.object(service.step, "summarize_step_bytes", return_value={"solids": 1}):
        text = asyncio.run(service.build_model_input("step", "a.step", b"x"))
    assert "STEP CAD file" in text[0] and '"solids":1' in text[0]


# ── Stuck uploads ────────────────────────────────────────────────────────────
def test_startup_sweep_only_fails_old_uploads():
    repo = FakeRepo()
    old = repo.add(created_at=now_ist() - timedelta(minutes=11))
    new = repo.add(created_at=now_ist() - timedelta(minutes=2))
    done = repo.add(status="extracted", created_at=now_ist() - timedelta(hours=1))
    asyncio.run(service.sweep_stale_uploads(repo))
    assert (old.status, old.error_code) == ("failed", "INTERRUPTED")
    assert new.status == "uploaded"
    assert done.status == "extracted"


def test_expire_if_stale_on_read():
    repo = FakeRepo()
    stuck = repo.add(created_at=now_ist() - timedelta(minutes=11))
    asyncio.run(service.expire_if_stale(stuck, repo))
    assert stuck.error_code == "INTERRUPTED"


# ── Source-of-truth sync (docs/modules) ──────────────────────────────────────
def test_runtime_prompt_matches_docs():
    from app.services.extraction.gemini_extractor import PROMPT_PATH
    assert PROMPT_PATH.read_text(encoding="utf-8") == \
        (DOCS / "extraction_system_prompt.md").read_text(encoding="utf-8")


def test_pydantic_schema_matches_docs_schema():
    doc = json.loads((DOCS / "extraction_schema.json").read_text(encoding="utf-8"))
    pyd = ExtractionResult.model_json_schema()
    defs = pyd["$defs"]

    def norm(s):
        s = defs[s["$ref"].split("/")[-1]] if "$ref" in s else s
        if "anyOf" in s:
            s = [x for x in s["anyOf"] if x.get("type") != "null"][0]
            s = defs[s["$ref"].split("/")[-1]] if "$ref" in s else s
        return s

    assert list(doc["properties"]) == list(pyd["properties"])
    for top, dspec in doc["properties"].items():
        ditem = dspec.get("items", dspec)
        pspec = norm(pyd["properties"][top])
        pitem = norm(pspec.get("items", pspec))
        assert list(ditem["properties"]) == list(pitem["properties"]), top
        assert set(ditem.get("required", [])) == set(pitem.get("required", [])), top
        for field, fs in ditem["properties"].items():
            assert fs.get("enum") == norm(pitem["properties"][field]).get("enum"), f"{top}.{field}"
