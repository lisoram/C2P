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


# ── P1 checks re-run on the draft ────────────────────────────────────────────
def codes(doc, blocking_only=True):
    found = gate.blocking_checks(doc) if blocking_only else gate.review_checks(doc)
    return sorted(c.code for c in found)


def test_clean_draft_has_no_checks():
    assert gate.review_checks(sample_extraction()) == []


def test_missing_p1_data_blocks_even_with_required_sections_filled():
    doc = sample_extraction()
    doc["material"][0]["grade"] = "STEEL"           # family word only
    doc["threads"][0].pop("pitch", None)
    doc["metadata"] = []                            # no units
    assert gate.missing_fields(doc, REQUIRED) == []
    assert codes(doc) == ["MATERIAL_GRADE_MISSING", "THREAD_PITCH_ASSUMED", "UNITS_ASSUMED_MM"]
    assert gate.draft_status(doc, REQUIRED) == "blocked_missing_fields"


def test_fixing_the_draft_clears_the_check():
    doc = sample_extraction()
    doc["material"][0]["grade"] = None
    assert codes(doc) == ["MATERIAL_GRADE_MISSING"]
    doc["material"][0]["grade"] = "C45"
    assert codes(doc) == [] and gate.draft_status(doc, REQUIRED) == "pending"


def test_heat_treatment_question_answered_by_supply_condition():
    doc = sample_extraction()
    doc["material"] = doc["material"][:1]           # steel, no heat treatment
    assert codes(doc) == ["HEAT_TREATMENT_UNCONFIRMED"]
    doc["material"][0]["condition"] = "as rolled, not heat treated"
    assert codes(doc) == []


def test_unreadable_category_resolved_once_the_section_has_data():
    doc = sample_extraction()
    doc["p1_check"]["gdt"] = "unreadable"
    doc["gdt"] = []
    assert codes(doc) == ["CATEGORY_UNREADABLE"]
    doc["gdt"] = [{"id": "g9", "kind": "datum", "datum_label": "A", "raw_text": "A",
                   "source": "drawing_area"}]
    assert codes(doc) == []


def test_possible_misreads_are_warnings_not_blockers():
    doc = sample_extraction()
    doc["threads"][0]["nominal_diameter"] = 12      # text says another size
    found = gate.review_checks(doc)
    assert [c.code for c in found] == ["THREAD_PARSE_MISMATCH"]
    assert found[0].blocking is False and gate.blocking_checks(doc) == []


def test_value_checks_block_until_value_and_text_agree():
    doc = sample_extraction()
    doc["dimensions"][0]["value"] = 22              # text says "Ø20 H7"
    assert codes(doc) == ["VALUE_NOT_IN_TEXT"]
    doc["dimensions"][0]["raw_text"] = "Ø22 H7"     # or correct the text
    assert codes(doc) == []
    doc["dimensions"][0]["unit"] = "inch"
    doc["dimensions"][0]["value"] = 0.866           # 22 mm in inch: a conversion agrees
    assert codes(doc) == []


def test_value_outside_tolerance_blocks():
    doc = sample_extraction()
    doc["tolerances"][0] = {"id": "t1", "tol_type": "limits", "upper": 20.02, "lower": 19.98,
                            "dimension_ref": "d1", "raw_text": "20.02-19.98",
                            "source": "drawing_area"}
    doc["dimensions"][0]["raw_text"] = "Ø20 20.02-19.98"
    doc["dimensions"][0]["value"] = 20.02
    assert codes(doc) == []
    doc["tolerances"][0]["upper"] = 20.01
    assert codes(doc) == ["VALUE_OUTSIDE_TOLERANCE"]


# ── GD&T re-check: a disagreement blocks until the symbol is changed or checked ──
def _rechecked(read, symbol="position", checked=None):
    doc = sample_extraction()
    frame = doc["gdt"][0]
    frame["symbol"] = symbol
    if read is not None:
        frame["recheck_symbol"] = read
    if checked is not None:
        frame["symbol_checked"] = checked
    return doc


def test_the_re_check_reads_are_copied_into_the_draft():
    raw = sample_extraction()
    checks_json = {"gdt_recheck": {"results": [
        {"frame_id": "g1", "first_read": "position", "recheck": "concentricity", "agree": False},
        {"frame_id": "g2", "first_read": None, "recheck": "flatness", "agree": False},  # a datum
        {"frame_id": "g9", "first_read": "flatness", "recheck": None, "agree": None},
    ]}}
    draft = gate.with_recheck_reads(raw, checks_json)
    assert draft["gdt"][0]["recheck_symbol"] == "concentricity"
    assert "recheck_symbol" not in draft["gdt"][1]
    assert "recheck_symbol" not in raw["gdt"][0]  # the extraction is not changed
    assert gate.with_recheck_reads(raw, {"rules_version": "4"}) is raw
    assert gate.with_recheck_reads(raw, None) is raw


def test_a_symbol_the_re_check_read_differently_blocks():
    doc = _rechecked("concentricity")
    found = [c for c in gate.review_checks(doc) if c.code == "GDT_SYMBOL_MISMATCH"]
    assert len(found) == 1 and found[0].blocking and found[0].item_id == "g1"
    assert "position now, concentricity in the re-check" in found[0].message
    assert gate.draft_status(doc, REQUIRED) == "blocked_missing_fields"


@pytest.mark.parametrize("read, symbol, checked", [
    ("position", "position", None),            # the two reads agree
    (None, "position", None),                  # no re-check (off, failed, or an old draft)
    ("concentricity", "concentricity", None),  # the reviewer took the re-check's read
    ("concentricity", "position", "position"),  # the reviewer checked the first read
    ("unknown", "position", "position"),       # unreadable for the re-check, checked
])
def test_agreeing_unread_changed_or_checked_frames_do_not_block(read, symbol, checked):
    assert codes(_rechecked(read, symbol, checked)) == []


def test_a_check_counts_only_for_the_symbol_it_checked():
    doc = _rechecked("concentricity", "symmetry", "position")  # edited after it was checked
    assert codes(doc) == ["GDT_SYMBOL_MISMATCH"]


def test_a_datum_never_blocks():
    doc = sample_extraction()
    doc["gdt"][1]["recheck_symbol"] = "flatness"
    assert codes(doc) == []


def test_an_unknown_re_check_read_blocks_until_checked():
    doc = _rechecked("unknown")
    found = [c for c in gate.review_checks(doc) if c.code == "GDT_SYMBOL_MISMATCH"]
    assert len(found) == 1 and found[0].blocking
    assert "could not read its symbol" in found[0].message


def test_an_unreadable_symbol_is_asked_by_gdt_unreadable_only():
    doc = _rechecked("unknown", symbol="unknown")
    assert codes(doc) == ["GDT_UNREADABLE"]


@pytest.mark.parametrize("checks_json", [
    {"gdt_recheck": {"recheck_skipped": "budget", "results": []},
     "flags": [{"code": "GDT_RECHECK_FAILED", "priority": "P2", "item_id": None, "message": "x"}]},
    {"flags": [{"code": "GDT_RECHECK_FAILED", "priority": "P2", "item_id": None, "message": "x"}]},
    {"gdt_recheck": {"results": [{"frame_id": "g1", "first_read": "position", "recheck": None,
                                  "agree": None}]}},  # the frame missing from the reply
])
def test_a_failed_or_skipped_re_check_never_blocks(checks_json):
    draft = gate.with_recheck_reads(sample_extraction(), checks_json)
    assert "recheck_symbol" not in draft["gdt"][0]
    assert codes(draft) == []
