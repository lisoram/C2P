"""The minimum-requirement gate, reference warnings and the related settings."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.services.verification import gate
from tests.fakes import sample_extraction

REQUIRED = ["dimensions", "material"]


def test_full_extraction_passes():
    doc = sample_extraction()
    assert gate.missing_fields(doc, REQUIRED) == []
    assert gate.draft_status(doc, REQUIRED) == "pending"


def test_empty_sections_are_missing_in_configured_order():
    doc = sample_extraction() | {"dimensions": [], "material": []}
    assert gate.missing_fields(doc, REQUIRED) == ["dimensions", "material"]
    assert gate.draft_status(doc, REQUIRED) == "blocked_missing_fields"


def test_material_needs_a_base_material():
    doc = sample_extraction()
    doc["material"] = [m for m in doc["material"] if m["item_kind"] == "heat_treatment"]
    assert gate.missing_fields(doc, REQUIRED) == ["material"]


def test_title_block_dimensions_do_not_count():
    doc = sample_extraction()
    for d in doc["dimensions"]:
        d["source"] = "title_block"
    assert gate.missing_fields(doc, REQUIRED) == ["dimensions"]
    doc["dimensions"][0]["source"] = "drawing_area"  # reviewer corrects the source
    assert gate.missing_fields(doc, REQUIRED) == []


def test_other_sections_only_need_to_be_non_empty():
    doc = sample_extraction()
    assert gate.missing_fields(doc, ["threads", "unclassified"]) == ["unclassified"]


def test_dangling_references_are_reported():
    doc = sample_extraction()
    assert gate.dangling_references(doc) == []
    doc["features"] = []
    doc["dimensions"] = doc["dimensions"][1:]  # d1 gone, tolerance t1 still points at it
    found = {(w.item_id, w.field, w.ref) for w in gate.dangling_references(doc)}
    assert ("t1", "dimension_ref", "d1") in found
    assert ("th1", "feature_ref", "f2") in found
    assert ("s1", "feature_ref", "f1") in found


def test_required_fields_from_env(monkeypatch):
    monkeypatch.setenv("REQUIRED_FIELDS", "dimensions, threads")
    assert Settings(_env_file=None).REQUIRED_FIELDS == ["dimensions", "threads"]
    monkeypatch.setenv("REQUIRED_FIELDS", '["gdt"]')
    assert Settings(_env_file=None).REQUIRED_FIELDS == ["gdt"]


@pytest.mark.parametrize("value", ["dimensions,colour", "p1_check"])
def test_unknown_required_field_is_rejected(monkeypatch, value):
    monkeypatch.setenv("REQUIRED_FIELDS", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_cors_origins(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    assert Settings(_env_file=None).CORS_ORIGINS == ["http://localhost:3000"]
    monkeypatch.setenv("CORS_ORIGINS", "http://a.test/, http://b.test")
    assert Settings(_env_file=None).CORS_ORIGINS == ["http://a.test", "http://b.test"]
    for wildcard in ("*", "http://a.test,*", "https://*.example.com"):
        monkeypatch.setenv("CORS_ORIGINS", wildcard)
        with pytest.raises(ValidationError):
            Settings(_env_file=None)
