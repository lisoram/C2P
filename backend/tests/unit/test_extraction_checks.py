"""Unit tests for the 14 code checks and the priority table (rules_version 3)."""

import copy

import pytest

from app.services.extraction.checks import parse_thread_nominal, run_checks
from tests.fakes import sample_extraction


def _codes(result, item_id=None):
    return [f["code"] for f in result["flags"] if item_id is None or f["item_id"] == item_id]


def _data(**changes):
    d = copy.deepcopy(sample_extraction())
    d.update(changes)
    return d


def test_clean_extraction_has_no_flags():
    r = run_checks(sample_extraction())
    assert r["rules_version"] == "3"
    assert r["flags"] == []
    assert r["excluded_items"] == []


def test_is_deterministic():
    assert run_checks(sample_extraction()) == run_checks(sample_extraction())


def test_priorities_follow_table():
    p = run_checks(sample_extraction())["priorities"]
    assert p["f1"] == "P1" and p["d1"] == "P1" and p["t1"] == "P1"
    assert p["g1"] == "P1" and p["th1"] == "P1" and p["m1"] == "P1" and p["m2"] == "P1"
    assert p["d2"] == "P2"                    # chamfer
    assert p["s1"] == "P2" and p["s2"] == "P2"  # both surface-finish scopes
    assert p["n1"] == "P1" and p["n2"] == "P3"  # manufacturing vs marking


def test_dimension_other_is_p1():
    d = _data()
    d["dimensions"][0]["dim_type"] = "other"
    assert run_checks(d)["priorities"]["d1"] == "P1"


# 1, 2
def test_material_missing():
    r = run_checks(_data(material=[]))
    assert "MATERIAL_MISSING" in _codes(r)


def test_material_grade_missing():
    d = _data()
    del d["material"][0]["grade"]
    assert _codes(run_checks(d), "m1") == ["MATERIAL_GRADE_MISSING"]


# 3
def test_dimensions_missing():
    d = _data(dimensions=[], tolerances=[])
    assert "DIMENSIONS_MISSING" in _codes(run_checks(d))


# 4
def test_tolerance_missing_only_without_general_tolerance():
    d = _data()
    d["tolerances"] = [d["tolerances"][0]]           # drop general tolerance; d1 still has H7
    r = run_checks(d)
    assert _codes(r, "d2") == ["TOLERANCE_MISSING"]
    assert "TOLERANCE_MISSING" not in _codes(r, "d1")


def test_general_tolerance_covers_untoleranced_dims():
    assert "TOLERANCE_MISSING" not in _codes(run_checks(_data()))


@pytest.mark.parametrize("flag", ["is_basic", "is_reference"])
def test_basic_and_reference_dims_need_no_tolerance(flag):
    d = _data()
    d["tolerances"] = [d["tolerances"][0]]
    d["dimensions"][1][flag] = True
    assert "TOLERANCE_MISSING" not in _codes(run_checks(d))


# 5
def test_heat_treatment_unconfirmed_for_steel():
    d = _data()
    d["material"] = [d["material"][0]]
    assert _codes(run_checks(d), "m1") == ["HEAT_TREATMENT_UNCONFIRMED"]


def test_no_heat_treatment_question_for_aluminium():
    d = _data()
    d["material"] = [{**d["material"][0], "family": "aluminium", "grade": "6061"}]
    assert "HEAT_TREATMENT_UNCONFIRMED" not in _codes(run_checks(d))


# 6
def test_datum_reference_missing():
    d = _data()
    d["gdt"][0]["datums"] = ["A", "B"]
    r = run_checks(d)
    assert _codes(r, "g1") == ["DATUM_REFERENCE_MISSING"]
    assert "B" in r["flags"][0]["message"]


def test_compound_and_modified_datums_are_resolved():
    d = _data()
    d["gdt"][0]["datums"] = ["A-A", "A(M)"]
    assert "DATUM_REFERENCE_MISSING" not in _codes(run_checks(d))


# 7
@pytest.mark.parametrize("change", [{"symbol": "unknown"}, {"symbol": None}, {"value": None}])
def test_gdt_unreadable(change):
    d = _data()
    d["gdt"][0].update(change)
    if d["gdt"][0]["symbol"] is None:
        del d["gdt"][0]["symbol"]
    if d["gdt"][0].get("value", 0) is None:
        del d["gdt"][0]["value"]
    assert "GDT_UNREADABLE" in _codes(run_checks(d), "g1")


# 8
def test_thread_pitch_assumed():
    d = _data()
    del d["threads"][0]["pitch"]
    assert _codes(run_checks(d), "th1") == ["THREAD_PITCH_ASSUMED"]


# 9
def test_thread_parse_mismatch_trusts_regex():
    d = _data()
    d["threads"][0]["nominal_diameter"] = 1.25   # the "M10 lost its 10" style bug
    r = run_checks(d)
    assert _codes(r, "th1") == ["THREAD_PARSE_MISMATCH"]
    assert "Using 8" in r["flags"][0]["message"]


@pytest.mark.parametrize("raw, standard, expected", [
    ("M10", "metric", 10.0),
    ("4X M8x1.25-6H", "metric", 8.0),
    ("M 6", "metric", 6.0),
    ("1/4-20 UNC-2B", "unified", 0.25),
    ("1 1/2-6 UNC", "unified", 1.5),
    ("2-7/8-12 UN-2B", "unified", 2.875),        # US mixed number (sample 5.jpeg)
    ("3 X 3/8-16 UNC-2B TAP THRU", "unified", 0.375),
    ("#10-32 UNF", "unified", 10.0),
    ("1-1/2 NPT", "pipe", 1.5),
    ("G1/4", "pipe", 0.25),
    ("Rp 1/2", "pipe", 0.5),
    ("1/8 NPT", "pipe", 0.125),
    ("TAPPED HOLE", "metric", None),
])
def test_parse_thread_nominal(raw, standard, expected):
    assert parse_thread_nominal(raw, standard) == expected


# 10
def test_dimension_in_title_block_is_excluded():
    d = _data()
    d["dimensions"].append({"id": "d9", "dim_type": "length", "value": 4, "unit": "mm",
                            "raw_text": "A4", "source": "title_block"})
    r = run_checks(d)
    assert r["excluded_items"] == ["d9"]
    assert _codes(r, "d9") == ["DIMENSION_IN_TITLE_BLOCK"]
    assert "d9" not in r["priorities"]


def test_only_title_block_dims_counts_as_missing():
    d = _data(dimensions=[{"id": "d1", "dim_type": "length", "value": 3, "unit": "mm",
                           "raw_text": "A3", "source": "title_block"}], tolerances=[])
    assert "DIMENSIONS_MISSING" in _codes(run_checks(d))


# 11
def test_broken_feature_and_dimension_refs():
    d = _data()
    d["dimensions"][0]["feature_ref"] = "f99"
    d["tolerances"][0]["dimension_ref"] = "d99"
    r = run_checks(d)
    # d1 ("Ø20 H7") also loses its tolerance link, so v2 adds TOLERANCE_UNLINKED
    assert sorted(_codes(r, "d1")) == ["BROKEN_REFERENCE", "TOLERANCE_UNLINKED"]
    assert _codes(r, "t1") == ["BROKEN_REFERENCE"]


# 12
def test_category_unreadable():
    d = _data()
    d["p1_check"]["gdt"] = "unreadable"
    d["p1_check"]["threads"] = "not_present"     # not_present is fine
    r = run_checks(d)
    assert _codes(r) == ["CATEGORY_UNREADABLE"]
    assert "gdt" in r["flags"][0]["message"]


# 13
def test_units_assumed_mm():
    r = run_checks(_data(metadata=[]))
    assert _codes(r) == ["UNITS_ASSUMED_MM"]
    assert r["flags"][0]["item_id"] is None


# ── rules_version 2 ──────────────────────────────────────────────────────────
@pytest.mark.parametrize("grade", ["STEEL", "Steel", "steel.", "ALUMINUM", "Aluminium",
                                   "BRASS", "BRONZE", "COPPER", "CAST IRON", "cast  iron",
                                   "TITANIUM", "PLASTIC"])
def test_family_word_grade_counts_as_missing(grade):
    d = _data()
    d["material"][0]["grade"] = grade
    r = run_checks(d)
    assert _codes(r, "m1") == ["MATERIAL_GRADE_MISSING"]
    assert "only a family" in r["flags"][0]["message"]


@pytest.mark.parametrize("grade", ["EN8", "C45", "ASTM A276 Tp.431", "6061-T6", "STEEL C45"])
def test_real_grades_pass(grade):
    d = _data()
    d["material"][0]["grade"] = grade
    assert "MATERIAL_GRADE_MISSING" not in _codes(run_checks(d))


@pytest.mark.parametrize("raw", [
    "Ø3.524-3.525 [89.51-89.53]",   # limits (sample 5.jpeg)
    "20.02-19.98",
    "Ø20 ±0.02", "60 +/- 0.1",
    "Ø20 +0.02/-0.01", "12 +.002 -.001",
    "Ø140 n6", "Ø20H7", "8 js6",
])
def test_tolerance_unlinked_fires_even_with_general_tolerance(raw):
    d = _data()                                   # has ISO 2768-m general tolerance
    d["dimensions"].append({"id": "d9", "dim_type": "diameter", "value": 20, "unit": "mm",
                            "raw_text": raw, "source": "drawing_area"})
    assert _codes(run_checks(d), "d9") == ["TOLERANCE_UNLINKED"]


@pytest.mark.parametrize("raw", [
    "44", "Ø122", "1x45°", ".03 X 45° 3 PLACES", "R0.6", "2-7/8", "Ø.38 [9.7]",
    "4X M8x1.25", "2X Ø.38", "8.54",
])
def test_plain_dimensions_are_not_tolerance_text(raw):
    d = _data()
    d["dimensions"].append({"id": "d9", "dim_type": "length", "value": 1, "unit": "mm",
                            "raw_text": raw, "source": "drawing_area"})
    assert "TOLERANCE_UNLINKED" not in _codes(run_checks(d))


def test_linked_tolerance_text_is_fine():
    assert "TOLERANCE_UNLINKED" not in _codes(run_checks(_data()))   # d1 "Ø20 H7" -> t1


def test_unlinked_replaces_tolerance_missing_without_general():
    d = _data()
    d["tolerances"] = []                          # no general, no links
    codes = _codes(run_checks(d), "d1")           # d1 is "Ø20 H7"
    assert codes == ["TOLERANCE_UNLINKED"]        # not also TOLERANCE_MISSING


# ── check 15: GDT_FORM_WITH_DATUM ────────────────────────────────────────────
@pytest.mark.parametrize("symbol", ["flatness", "straightness", "circularity", "cylindricity"])
def test_form_tolerance_with_datum_is_flagged(symbol):
    data = sample_extraction()
    data["gdt"] = [
        {"id": "g1", "kind": "frame", "symbol": symbol, "value": 0.02, "datums": ["C"],
         "raw_text": "x 0.02 C", "source": "drawing_area"},
        {"id": "g2", "kind": "datum", "datum_label": "C", "raw_text": "C", "source": "drawing_area"},
    ]
    flags = [f for f in run_checks(data)["flags"] if f["code"] == "GDT_FORM_WITH_DATUM"]
    assert len(flags) == 1 and flags[0]["item_id"] == "g1" and flags[0]["priority"] == "P1"
    assert "C" in flags[0]["message"]


@pytest.mark.parametrize("symbol, datums", [
    ("flatness", None), ("flatness", []), ("flatness", [" "]),
    ("parallelism", ["A"]), ("position", ["A", "B"]), ("circular_runout", ["A"]),
])
def test_no_form_flag_without_a_datum_or_for_other_symbols(symbol, datums):
    data = sample_extraction()
    frame = {"id": "g1", "kind": "frame", "symbol": symbol, "value": 0.02,
             "raw_text": "x", "source": "drawing_area"}
    if datums is not None:
        frame["datums"] = datums
    data["gdt"] = [frame, {"id": "g2", "kind": "datum", "datum_label": "A", "raw_text": "A",
                           "source": "drawing_area"}]
    assert "GDT_FORM_WITH_DATUM" not in [f["code"] for f in run_checks(data)["flags"]]


# ── check 16: TEXT_CORRUPTED ─────────────────────────────────────────────────
def test_control_characters_are_flagged_per_item_and_not_edited():
    data = sample_extraction()
    data["features"][0]["raw_text"] = chr(0x13) + "20 H7"
    data["dimensions"][0]["raw_text"] = chr(0x17) + chr(0xD8) + "20 H7"
    data["notes"][0]["raw_text"] = "TOL " + chr(0x10) + chr(0x11) + "0.1"
    before = copy.deepcopy(data)
    flags = [f for f in run_checks(data)["flags"] if f["code"] == "TEXT_CORRUPTED"]
    assert sorted(f["item_id"] for f in flags) == ["d1", "f1", "n1"]
    assert all(f["priority"] == "P1" for f in flags)
    assert all(chr(0x13) not in f["message"] for f in flags)
    assert data == before


def test_normal_symbols_tabs_and_newlines_are_not_flagged():
    data = sample_extraction()
    data["notes"][0]["raw_text"] = "Feature\tTolerance\nØ32 ±0.1 10 µm 45°"
    assert "TEXT_CORRUPTED" not in [f["code"] for f in run_checks(data)["flags"]]


# ── check 17: GDT_DUPLICATE_FRAME ────────────────────────────────────────────
def _dup_frame(fid, box, **over):
    f = {"id": fid, "kind": "frame", "symbol": "position", "value": 0.25, "datums": ["A"],
         "raw_text": "x", "source": "drawing_area"}
    if box is not None:
        f["box_2d"] = box
    f.update(over)
    return f


def _dups(*frames):
    data = sample_extraction()
    data["gdt"] = [*frames, {"id": "g9", "kind": "datum", "datum_label": "A", "raw_text": "A",
                             "source": "drawing_area"}]
    return [f["item_id"] for f in run_checks(data)["flags"] if f["code"] == "GDT_DUPLICATE_FRAME"]


def test_same_content_and_overlapping_boxes_is_flagged_once():
    assert _dups(_dup_frame("g1", [95, 28, 140, 138]),
                 _dup_frame("g2", [95, 28, 140, 138])) == ["g2"]
    assert _dups(_dup_frame("g1", [95, 28, 140, 138]),
                 _dup_frame("g2", [120, 100, 170, 200])) == ["g2"]


def test_repeat_in_another_view_is_not_flagged():
    assert _dups(_dup_frame("g1", [95, 28, 140, 138]),
                 _dup_frame("g2", [457, 896, 502, 994])) == []


def test_touching_edges_do_not_count_as_overlap():
    assert _dups(_dup_frame("g1", [95, 28, 140, 138]),
                 _dup_frame("g2", [140, 28, 185, 138])) == []


@pytest.mark.parametrize("over", [{"symbol": "perpendicularity"}, {"value": 0.03},
                                  {"datums": ["B"]}, {"diameter_zone": True}, {"modifier": "MMC"}])
def test_overlap_with_different_content_is_not_flagged(over):
    box = [95, 28, 140, 138]
    assert _dups(_dup_frame("g1", box), _dup_frame("g2", box, **over)) == []


@pytest.mark.parametrize("box", [None, [1, 2, 3]])
def test_no_usable_box_means_no_duplicate_flag(box):
    assert _dups(_dup_frame("g1", box), _dup_frame("g2", box)) == []
