"""Unit tests for the code checks and the priority table (rules_version 6)."""

import copy

import pytest

from app.services.extraction.checks import (
    is_general_tolerance,
    parse_span_end,
    parse_thread_nominal,
    run_checks,
    span_order_problem,
    text_numbers,
)
from tests.fakes import sample_extraction


def _codes(result, item_id=None):
    return [f["code"] for f in result["flags"] if item_id is None or f["item_id"] == item_id]


def _data(**changes):
    d = copy.deepcopy(sample_extraction())
    d.update(changes)
    return d


def test_clean_extraction_has_no_flags():
    r = run_checks(sample_extraction())
    assert r["rules_version"] == "6"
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
    d["dimensions"].append({"id": "d9", "dim_type": "diameter", "unit": "mm",
                            "value": text_numbers(raw)[0], "raw_text": raw,
                            "source": "drawing_area"})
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


# ── rules_version 4: 18 VALUE_NOT_IN_TEXT, 19 VALUE_OUTSIDE_TOLERANCE ─────────
def _dim(value, raw, unit="mm", **over):
    return {"id": "d9", "dim_type": "diameter", "value": value, "unit": unit, "raw_text": raw,
            "source": "drawing_area", "is_reference": True, **over}


def _with_dim(dim, *tolerances):
    d = _data()
    d["dimensions"].append(dim)
    d["tolerances"].extend(tolerances)
    return d


def test_edited_value_whose_text_was_left_is_flagged():
    # 5.jpeg: d3 read as 2.766 (limits 2.766-2.770), the value then edited to 3.0
    tol = {"id": "t9", "tol_type": "limits", "upper": 2.770, "lower": 2.766,
           "dimension_ref": "d9", "raw_text": "2.766-2.770", "source": "drawing_area"}
    r = run_checks(_with_dim(_dim(3.0, "Ø2.766-2.770", "inch", is_reference=None), tol))
    assert _codes(r, "d9") == ["VALUE_NOT_IN_TEXT", "VALUE_OUTSIDE_TOLERANCE"]
    assert all(f["priority"] == "P1" for f in r["flags"])


@pytest.mark.parametrize("value, raw, unit", [
    (2.766, "Ø2.766-2.770", "inch"),          # as written
    (2.77, "Ø2.766-2.770", "inch"),           # the other limit, trailing zero dropped
    (0.38, "2X Ø.38", "inch"),                # no leading zero
    (0.5, "0,5 x 45°", "mm"),                 # comma decimal
    (70.26, "Ø2.766", "mm"),                  # inch -> mm, rounded
    (70.2564, "Ø2.766", "mm"),                # inch -> mm, exact
    (25.4, "1.00", "mm"),
    (0.984, "Ø25", "inch"),                   # mm -> inch, rounded
    (0.98, "Ø25", "inch"),
    (76, "3.00", "mm"),                       # 76.2 rounded to whole mm (0.26%)
    (2.766, "Ø2.766-2.770 [70.26-70.35]", "inch"),   # 5.jpeg d3 as read
    (0.375, "3/8-16 UNC", "inch"),            # thread fraction
    (9.525, "3/8-16 UNC", "mm"),              # thread fraction, in mm
    (2.875, "2-7/8-12 UN-2B", "inch"),        # mixed number, hyphen
    (1.5, "1 1/2-6 UNC", "inch"),             # mixed number, space
    (0.333, "1/3", "inch"),                   # fraction, rounded
])
def test_value_as_written_or_converted_is_not_flagged(value, raw, unit):
    assert "VALUE_NOT_IN_TEXT" not in _codes(run_checks(_with_dim(_dim(value, raw, unit))))


@pytest.mark.parametrize("value, raw", [
    (2.7, "Ø2.766"),        # a written decimal is never rounded
    (3.0, "Ø2.766"),
    (0.37, "3/8-16 UNC"),
    (0.38, "3/8-16 UNC"),       # 3/8 rounded to 2 decimals: 1.3% off, more than rounding allows
    (12.0, "Ø20"),
    (3.0, "Ø2.766-2.770 [70.26-70.35]"),   # 5.jpeg d3: 70.35 mm = 2.7697 in is not 3.0
    (1.0, "Ø25"),               # 25 mm = 0.984 in: 1.6% off
])
def test_value_not_written_and_not_converted_is_flagged(value, raw):
    assert "VALUE_NOT_IN_TEXT" in _codes(run_checks(_with_dim(_dim(value, raw))), "d9")


def test_chamfer_angle_is_checked_without_unit_conversion():
    d = _data()
    d["dimensions"][1]["secondary_value"] = 30          # "1x45°"
    assert _codes(run_checks(d), "d2") == ["VALUE_NOT_IN_TEXT"]
    assert run_checks(d)["flags"][0]["priority"] == "P2"   # the chamfer's own priority


def test_text_without_numbers_and_title_block_dims_are_skipped():
    assert _codes(run_checks(_with_dim(_dim(20, "Ø BORE"))), "d9") == []
    r = run_checks(_with_dim(_dim(5, "SCALE 1:1", source="title_block")))
    assert _codes(r, "d9") == ["DIMENSION_IN_TITLE_BLOCK"]


def _finish(value, raw, unit="um", parameter="Ra"):
    d = _data()
    d["surface_finish"][0].update(value=value, raw_text=raw, unit=unit, parameter=parameter)
    return d


@pytest.mark.parametrize("value, raw, unit, parameter", [
    (3.2, "N8", "um", "N_grade"),             # N grade read as Ra µm
    (8, "N8", None, "N_grade"),               # the grade number itself
    (125, "N8", "uin", "Ra"),                 # N8 = Ra 3.2 µm = 125 µin
    (1.6, "63", "um", "Ra"),                  # µin -> µm, Ra series
    (3.2, "125", "um", "Ra"),
    (6.3, "250", "um", "Ra"),
    (1.6002, "63", "um", "Ra"),               # µin -> µm, x 0.0254
    (63, "Ra 1.6", "uin", "Ra"),              # µm -> µin, Ra series
    (0.8, "Ra 0.8", "um", "Ra"),
])
def test_roughness_as_written_or_converted_is_not_flagged(value, raw, unit, parameter):
    assert _codes(run_checks(_finish(value, raw, unit, parameter)), "s1") == []


@pytest.mark.parametrize("value, raw", [(0.8, "63"), (6.3, "N8"), (1.6, "Ra 3.2")])
def test_roughness_not_written_and_not_converted_is_flagged(value, raw):
    assert _codes(run_checks(_finish(value, raw)), "s1") == ["VALUE_NOT_IN_TEXT"]


def test_gdt_value_is_checked_with_inch_mm_conversion():
    d = _data()
    d["gdt"][0].update(value=0.2)                       # "⌖ Ø0.1 A"
    assert _codes(run_checks(d), "g1") == ["VALUE_NOT_IN_TEXT"]
    d["gdt"][0].update(value=0.005, raw_text="⌖ Ø.005 A")
    assert _codes(run_checks(d), "g1") == []
    d["gdt"][0].update(value=0.127)                     # .005 in in mm
    assert _codes(run_checks(d), "g1") == []


def _limits(upper, lower, **over):
    return {"id": "t9", "tol_type": "limits", "upper": upper, "lower": lower,
            "dimension_ref": "d9", "raw_text": "limits", "source": "drawing_area", **over}


@pytest.mark.parametrize("value, upper, lower", [
    (2.766, 2.770, 2.766),       # on a limit
    (2.768, 2.770, 2.766),
    (2.766, 2.766, 2.770),       # limits swapped
    (70.26, 2.770, 2.766),       # value in mm, limits in inch (rounded)
    (2.766, 70.358, 70.2564),    # value in inch, limits in mm
    (20, 0.02, -0.01),           # deviations stored as limits: left to Module 2.5
    (20, 0.02, 0.01),            # both far smaller than the size: deviations
])
def test_value_inside_or_deviation_like_limits_is_not_flagged(value, upper, lower):
    raw = "Ø2.766-2.770 70.26 70.2564 70.358 20"
    r = run_checks(_with_dim(_dim(value, raw, is_reference=None), _limits(upper, lower)))
    assert "VALUE_OUTSIDE_TOLERANCE" not in _codes(r)


@pytest.mark.parametrize("value, upper, lower", [(2.771, 2.770, 2.766), (2.76, 2.770, 2.766),
                                                 (3.0, 2.770, 2.766)])
def test_value_outside_its_limits_is_flagged(value, upper, lower):
    raw = "2.771 2.76 3.0 2.766-2.770"
    r = run_checks(_with_dim(_dim(value, raw, is_reference=None), _limits(upper, lower)))
    assert _codes(r, "d9") == ["VALUE_OUTSIDE_TOLERANCE"]


def test_outside_tolerance_ignores_other_types_and_missing_limits():
    for tol in (_limits(2.770, None), _limits(0.1, -0.1, tol_type="plus_minus"),
                {"id": "t9", "tol_type": "fit", "fit_code": "H7", "dimension_ref": "d9",
                 "raw_text": "H7", "source": "drawing_area"}):
        r = run_checks(_with_dim(_dim(3.0, "3.0", is_reference=None), tol))
        assert "VALUE_OUTSIDE_TOLERANCE" not in _codes(r)


# ── v5 (Module 2.5 Phase B): counterbores, counts, unlinked finishes ─────────
def _cbore(text, typ="counterbore", count=2, dims=()):
    d = _data()
    d["features"].append({"id": "f9", "feature_type": typ, "count": count, "raw_text": text,
                          "source": "drawing_area"})
    for i, (dim_type, value, part) in enumerate(dims):
        dim = {"id": f"d9{i}", "dim_type": dim_type, "value": value, "unit": "mm",
               "feature_ref": "f9", "raw_text": f"{value}", "source": "drawing_area"}
        if part:
            dim["hole_part"] = part
        d["dimensions"].append(dim)
    return d


FULL = [("diameter", 11, "counterbore"), ("depth", 6.4, "counterbore"),
        ("diameter", 6.6, "hole"), ("depth", 20, "hole")]


@pytest.mark.parametrize("text", [
    "2X ⌴Ø11 Ø6.6 TO DEPTHS SHOWN",
    "4X Ø6.6 THRU C'BORE Ø11 x 6.4 DEEP",
    "2X Ø6.6 CBORE Ø11",
    "Ø6.6 COUNTERBORE Ø11 X 6.4",
    "Ø6.6 COUNTER-BORE Ø11",
])
def test_a_counterbore_typed_otherwise_is_suspect(text):
    count = int(text[0]) if text[0].isdigit() else 1
    r = run_checks(_cbore(text, "threaded_hole", count))
    assert _codes(r, "f9") == ["COUNTERBORE_TYPE_SUSPECT"]
    assert all(f["priority"] == "P2" for f in r["flags"])


@pytest.mark.parametrize("text", ["Ø6.6 ⌴Ø11 SF", "Ø8 SPOTFACE Ø16", "Ø8 S'FACE Ø16", "Ø8 THRU"])
def test_spotfaces_and_plain_holes_are_not_counterbores(text):
    assert _codes(run_checks(_cbore(text, "hole", 1)), "f9") == []


def test_a_complete_counterbore_has_no_flags():
    assert _codes(run_checks(_cbore("2X ⌴Ø11 Ø6.6 TO DEPTHS SHOWN", dims=FULL)), "f9") == []


@pytest.mark.parametrize("dims, words", [
    (FULL[1:], "diameters are not both linked"),
    ([FULL[0], FULL[2]], "no depth is linked"),
    ([*FULL[:3], ("depth", 20, None)], "does not say whether"),
    ([*FULL, ("depth", 8, "hole")], "two depths are marked as the hole's"),
    ([FULL[0], ("diameter", 6.6, "counterbore"), *FULL[1::2]], "two diameters are marked as the counterbore's"),
])
def test_an_incomplete_counterbore_is_a_warning(dims, words):
    r = run_checks(_cbore("2X ⌴Ø11 Ø6.6", dims=dims))
    flags = [f for f in r["flags"] if f["item_id"] == "f9"]
    assert [f["code"] for f in flags] == ["COUNTERBORE_INCOMPLETE"]
    assert words in flags[0]["message"] and flags[0]["priority"] == "P2"


@pytest.mark.parametrize("text, count, flagged", [
    ("2X Ø6.6 THRU", 1, True), ("3 X 3/8-16 UNC-2B TAP THRU", 1, True),
    ("Ø6.6 THRU 3 PLACES", 1, True), ("4X Ø6.6", 4, False), ("4XØ6.6", 4, False),
    ("19X GROOVES", 19, False), ("SLOT 12 x 6 THRU", 1, False),
    ("POCKET 40 x 20 x 8 DEEP", 1, False), ("M6x1.0-6H x 12 DEEP", 1, False),
])
def test_a_written_count_must_match_the_feature_count(text, count, flagged):
    codes = _codes(run_checks(_cbore(text, "hole", count)), "f9")
    assert codes == (["COUNT_MISMATCH"] if flagged else [])


def test_an_unlinked_finish_on_a_surface_is_a_warning():
    d = _data()
    d["surface_finish"].append({"id": "s9", "scope": "surface", "parameter": "Ra", "value": 6.3,
                                "unit": "um", "raw_text": "Ra 6.3", "source": "drawing_area"})
    r = run_checks(d)
    assert _codes(r) == ["SURFACE_FINISH_UNLINKED"] and r["flags"][0]["item_id"] == "s9"
    assert r["flags"][0]["priority"] == "P2"
    d["surface_finish"][-1]["feature_ref"] = "f1"
    assert _codes(run_checks(d)) == []


@pytest.mark.parametrize("dims, words", [
    ([("diameter", 6.6, "counterbore"), ("depth", 6.4, "counterbore"),
      ("diameter", 11, "hole"), ("depth", 20, "hole")], "two diameters may be swapped"),
    ([("diameter", 11, "counterbore"), ("depth", 20, "counterbore"),
      ("diameter", 6.6, "hole"), ("depth", 6.4, "hole")], "two depths may be swapped"),
])
def test_a_counterbore_must_be_wider_and_shallower_than_its_hole(dims, words):
    r = run_checks(_cbore("2X ⌴Ø11 Ø6.6", dims=dims))
    flags = [f for f in r["flags"] if f["item_id"] == "f9"]
    assert [f["code"] for f in flags] == ["COUNTERBORE_INCOMPLETE"] and words in flags[0]["message"]


def test_counterbore_sizes_in_inches_compare_in_one_unit():
    d = _cbore("2X ⌴Ø.38 Ø.25 TO DEPTHS SHOWN", dims=[
        ("diameter", 0.38, "counterbore"), ("depth", 0.03, "counterbore"),
        ("diameter", 0.25, "hole"), ("depth", 0.19, "hole")])
    for dim in d["dimensions"]:
        if dim.get("feature_ref") == "f9":
            dim["unit"] = "inch"
    assert _codes(run_checks(d), "f9") == []


# ── v5: a general tolerance table's rows typed plus_minus still count as general ──
def _tol(text, typ="plus_minus", **extra):
    return {"id": "t9", "tol_type": typ, "raw_text": text, "source": "notes_area", **extra}


@pytest.mark.parametrize("text", [
    ".XX = ±.03", ".XXX = ±.005", ".X ±.1", "X.X = ±0.1", "0.XX ±0.05", "ANGLE ±0.5°",
    "ANGLES ± 1°", "ANGULAR ±0° 30'", "IN. .X = ±.1 .XX = ±.03 .XXX = ±.005 ANGLE ±0.5°",
    ".xx: ±.01",
])
def test_rows_of_a_general_table_count_as_general(text):
    assert is_general_tolerance(_tol(text))
    assert is_general_tolerance(_tol(text, "limits"))


@pytest.mark.parametrize("tol", [
    _tol("±0.02"), _tol("+0.1 / 0"), _tol("20 ±0.1"), _tol("Ø2.90-2.92", "limits"),
    _tol("H7", "fit"), _tol(".XX = ±.03 SEE NOTE 4"),
    _tol(".XX = ±.03", dimension_ref="d1"),     # linked to a dimension: never general
    _tol("ANGLE ±0.5°", feature_ref="f1"),
])
def test_a_real_tolerance_is_never_taken_for_a_general_row(tol):
    assert not is_general_tolerance(tol)


def test_a_table_row_typed_plus_minus_stops_tolerance_missing():
    d = _data()
    d["tolerances"] = [t for t in d["tolerances"] if t["tol_type"] != "general"]
    d["dimensions"].append({"id": "d9", "dim_type": "length", "value": 2.75, "unit": "inch",
                            "raw_text": "2.75", "source": "drawing_area"})
    assert "TOLERANCE_MISSING" in _codes(run_checks(d), "d9")
    d["tolerances"].append(_tol(".XX = ±.03"))
    assert "TOLERANCE_MISSING" not in _codes(run_checks(d))
    d["tolerances"][-1]["dimension_ref"] = "d1"   # now a tolerance on a real dimension
    assert "TOLERANCE_MISSING" in _codes(run_checks(d), "d9")


# ── v6: what a dimension spans ───────────────────────────────────────────────
@pytest.mark.parametrize(
    "text, names",
    [
        ("left_end", ["left_end"]),
        ("LEFT_END=f2:Left", ["left_end", "f2:left"]),
        (" f2:right = f3:left ", ["f2:right", "f3:left"]),
        ("f2", None),
        ("f2:middle", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_span_end(text, names):
    assert parse_span_end(text) == names


@pytest.mark.parametrize(
    "start, stop, problem",
    [
        ("left_end", "f1:left", None),
        ("left_end=f1:left", "f1:right=f2:left", None),
        ("f1:right", "f1:left", "reversed"),
        ("right_end", "f1:left", "reversed"),
        ("f1:left", "left_end", "reversed"),
        ("f1:left", "f1:left=f2:right", "the same point"),
        ("left_end=right_end", "f1:left", "both ends"),
        ("f1:left=f1:right", "f2:left", "both ends"),
    ],
)
def test_span_order_problem(start, stop, problem):
    got = span_order_problem(parse_span_end(start), parse_span_end(stop))
    assert (got is None) if problem is None else (problem in got)


def _span_data(*spans):
    data = copy.deepcopy(sample_extraction())
    base = data["dimensions"][0]
    data["dimensions"] = []
    for n, (start, stop) in enumerate(spans):
        d = {**base, "id": f"ds{n}", "dim_type": "length", "feature_ref": None}
        if start is not None:
            d["span_from"] = start
        if stop is not None:
            d["span_to"] = stop
        data["dimensions"].append(d)
    data["tolerances"] = []
    return data


def test_span_checks_are_warnings_on_the_dimension():
    fid = sample_extraction()["features"][0]["id"]
    flags = run_checks(_span_data(
        ("left_end", f"{fid}:left"),      # fine
        ("left_end", None),                # one end only
        ("left_end", "f99:left"),          # no such feature
        ("left end", f"{fid}:left"),       # not the form
        (f"{fid}:right", f"{fid}:left"),   # reversed
    ))["flags"]  # fmt: skip
    got = [(f["code"], f["item_id"], f["priority"]) for f in flags if f["code"].startswith("SPAN")]
    ids = [f"ds{n}" for n in range(5)]
    assert got == [
        ("SPAN_REF_UNKNOWN", ids[1], "P2"),
        ("SPAN_REF_UNKNOWN", ids[2], "P2"),
        ("SPAN_REF_UNKNOWN", ids[3], "P2"),
        ("SPAN_ORDER", ids[4], "P2"),
    ]
    msgs = {f["item_id"]: f["message"] for f in flags if f["code"].startswith("SPAN")}
    assert "only one end" in msgs[ids[1]] and "'f99'" in msgs[ids[2]]
    assert "reversed" in msgs[ids[4]]


def test_dimensions_without_spans_give_no_span_flags():
    assert not [f for f in run_checks(sample_extraction())["flags"] if f["code"].startswith("SPAN")]
