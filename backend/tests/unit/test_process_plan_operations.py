"""
Module 4, Phase A: features -> operations, from the tooling rules (seed CSVs, no database).
"""

import ast
import random

import pytest

from app.schemas.part_model import (
    FEATURE_TYPES,
    REQUIRED_PARAMS,
    Feature,
    FeatureFinish,
    FeatureLocation,
    FeatureParams,
    FeatureTolerance,
    PartFeatures,
    PartMaterial,
)
from app.services.process_plan.inputs import match_thread
from app.services.process_plan.operations import feature_operations, part_operations
from app.services.process_plan.rulebook import Rule, RuleBook
from tests.process_plan_seed import (
    REPO,
    material_for_text,
    seed_book,
    seed_materials,
    seed_operation_types,
    seed_rules,
    seed_steps,
    seed_threads,
)

BOOK = seed_book()
EN8 = seed_materials()["EN8_C40"]


def feat(type_, fid="F1", *, quantity=1, tolerances=(), finishes=(), **params) -> Feature:
    return Feature(
        id=fid,
        type=type_,
        params=FeatureParams(**params),
        tolerances=list(tolerances),
        surface_finishes=list(finishes),
        location=FeatureLocation(face="top"),
        quantity=quantity,
        confidence="high",
        origin="user",
    )


def run(feature: Feature, material=EN8, book=BOOK):
    return feature_operations(feature, book, material)


def ops(result) -> list[str]:
    return [o.operation for o in result.operations]


# ── the four tests the spec asks for ─────────────────────────────────────────
def test_tapped_hole_gives_drill_then_tap_in_rule_order():
    r = run(feat("THREADED_HOLE", thread_designation="M6x1.0-6H", depth=12, through=False))
    assert r.rule_id == "THR-050"
    assert ops(r) == ["SPOT_DRILL", "DRILL", "COUNTERSINK", "TAP"]
    assert [o.order_in_feature for o in r.operations] == [1, 2, 3, 4]
    assert [o.optional for o in r.operations] == [True, False, True, False]
    assert all(o.feature_ids == ["F1"] for o in r.operations)
    drill = r.operations[1]
    assert (drill.size_rule, drill.machine_kind) == ("D_MINUS_P", "milling")
    assert r.inputs.thread.matched == "M6" and r.inputs.D == 6
    assert not r.needs_review, r.review_reasons


def test_turned_diameter_gives_rough_and_finish_turning():
    r = run(feat("OD_CYLINDER", diameter=40, length=60, it_grade=6, ra=0.8))
    assert r.rule_id == "OD-020"
    assert ops(r) == ["TURN_OD_ROUGH", "TURN_OD_FINISH"]
    assert {o.machine_kind for o in r.operations} == {"turning"}
    assert not r.needs_review


def test_feature_with_no_rule_is_kept_as_needs_review():
    book = RuleBook(
        [r for r in seed_rules() if r.feature_type != "THREAD_OD"],
        [s for s in seed_steps() if not s.rule_id.startswith("TO-")],
        seed_operation_types(),
        seed_threads(),
    )
    part = PartFeatures(
        material=PartMaterial(material_code="EN8_C40"),
        features=[
            feat("OD_CYLINDER", "F1", diameter=20, length=30),
            feat("THREAD_OD", "F2", thread_designation="M20x1.5", length=25),
            feat("PART_OFF", "F3", diameter=20),
        ],
    )
    result = part_operations(part, book, EN8)
    assert [f.feature_id for f in result.features] == ["F1", "F2", "F3"]
    f2 = result.features[1]
    assert f2.rule_id is None and f2.operations == []
    assert f2.needs_review
    assert f2.review_reasons == ["no rule in the tooling database for THREAD_OD"]
    assert not result.features[2].needs_review


def test_manual_review_rule_marks_needs_review():
    # Ø25.005 IT7 falls in the gap between HOLE-020 (dia_max 25) and HOLE-025 (dia_min 25.01)
    r = run(feat("HOLE", diameter=25.005, depth=20, it_grade=7))
    assert r.rule_id == "HOLE-999"
    assert ops(r) == ["MANUAL_REVIEW"]
    assert r.needs_review
    assert any(reason.startswith("HOLE-999") for reason in r.review_reasons)


def _mounting_block() -> PartFeatures:
    return PartFeatures(
        material=PartMaterial(material_code="AL_6061_T6"),
        features=[
            feat("HOLE", "F1", diameter=6.6, through=True, position_tol=0.2, quantity=4),
            feat("POCKET", "F2", length=40, width=20, depth=8, corner_radius=5, floor_ra=1.6),
            feat("THREADED_HOLE", "F3", thread_designation="M6x1.0-6H", quantity=2),
            feat("HOLE", "F4", diameter=10, depth=20, through=False, it_grade=7, ra=0.8),
            feat("SLOT", "F5", width=12, depth=5, length=60, open=True),
            feat("CHAMFER_EDGE", "F6", size=1, angle=45),
        ],
    )


def test_same_input_gives_the_same_output_twice():
    part, al = _mounting_block(), seed_materials()["AL_6061_T6"]
    first = part_operations(part, BOOK, al).model_dump_json()
    second = part_operations(part, BOOK, al).model_dump_json()
    assert first == second


def test_row_order_of_the_rule_tables_does_not_matter():
    part, al = _mounting_block(), seed_materials()["AL_6061_T6"]
    rng = random.Random(4)
    lists = [seed_rules(), seed_steps(), seed_operation_types(), seed_threads()]
    for rows in lists:
        rng.shuffle(rows)
    shuffled = RuleBook(*lists)
    assert shuffled.key() == BOOK.key()
    assert (
        part_operations(part, shuffled, al).model_dump_json()
        == part_operations(part, BOOK, al).model_dump_json()
    )


# ── the Module 3 reference scenarios ─────────────────────────────────────────
def _reference_scenarios() -> list[tuple]:
    """SCENARIOS from tools/tooling_db/demo_scenarios.py (read, not imported: the script
    parses its command line on import)."""
    tree = ast.parse((REPO / "tools" / "tooling_db" / "demo_scenarios.py").read_text("utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id == "SCENARIOS":
            return ast.literal_eval(node.value)
    raise AssertionError("SCENARIOS not found")


SCENARIOS = _reference_scenarios()


def _scenario_feature(spec: dict) -> Feature:
    params = {k: v for k, v in spec.items() if k != "type"}
    if "thread" in params:
        params["thread_designation"] = params.pop("thread")
    return feat(spec["type"], **params)


def test_there_are_24_reference_scenarios_2_with_hardness():
    assert len(SCENARIOS) == 24
    assert [s[0] for s in SCENARIOS if s[2] is not None] == [
        "M8 thread in EN24 hardened to 50 HRC",
        "Hard-turned OD Ø30 on EN31 at 60 HRC",
    ]


@pytest.mark.parametrize(
    "title, material, feature, expected",
    [(t, m, f, e) for t, m, hrc, f, e in SCENARIOS if hrc is None],
    ids=[s[0] for s in SCENARIOS if s[2] is None],
)
def test_reference_scenario_picks_the_same_rule(title, material, feature, expected):
    r = run(_scenario_feature(feature), material_for_text(material))
    assert r.rule_id == expected
    assert ops(r) == [s.operation for s in BOOK.steps_for(expected)]


@pytest.mark.parametrize(
    "material, feature, reference_rule, planned_rule",
    [
        ("EN24", {"type": "THREADED_HOLE", "thread": "M8", "depth": 16, "through": False},
         "THR-010", "THR-050"),
        ("EN31", {"type": "OD_CYLINDER", "diameter": 30, "length": 20, "it_grade": 7},
         "OD-018", "OD-020"),
    ],
)  # fmt: skip
def test_known_gap_hardness_is_not_in_the_part_model(
    material, feature, reference_rule, planned_rule
):
    """Open item: drawing hardness (50 / 60 HRC) is not in the part model, so these parts
    are planned as the material's supply condition (soft), not as ISO H."""
    r = run(_scenario_feature(feature), material_for_text(material))
    assert r.rule_id == planned_rule != reference_rule


# ── decision 1B: a rule decided by an unknown value -> needs review ──────────
def test_unknown_through_or_blind_needs_review():
    r = run(feat("THREADED_HOLE", thread_designation="M8"))
    assert r.rule_id == "THR-060"
    assert r.needs_review
    assert any("THR-040" in x and "through or blind not known" in x for x in r.review_reasons)
    assert any("THR-050" in x for x in r.review_reasons)


def test_unknown_depth_needs_review_but_keeps_the_reference_rule():
    r = run(feat("HOLE", diameter=6.6, through=True))
    assert r.rule_id == "HOLE-060"
    assert r.inputs.depth_ratio is None
    assert any("HOLE-040" in x and "depth not known" in x for x in r.review_reasons)


def test_missing_ra_and_flatness_are_no_requirement_not_unknown():
    assert not run(feat("HOLE", diameter=9, depth=15, through=True)).needs_review
    face = run(feat("PLANAR_FACE", length=100, width=60))
    assert face.rule_id == "PF-030" and not face.needs_review


def test_unknown_material_group_needs_review():
    r = run(feat("THREADED_HOLE", thread_designation="M8", depth=16, through=False), None)
    assert r.rule_id == "THR-050"
    assert any("THR-010" in x and "material group not known" in x for x in r.review_reasons)


def test_rule_with_a_condition_key_this_service_does_not_know_is_skipped():
    rules = seed_rules() + [Rule("TO-001", "THREAD_OD", 1, {"knurl": True}, "test")]
    book = RuleBook(rules, seed_steps(), seed_operation_types(), seed_threads())
    r = run(feat("THREAD_OD", thread_designation="M20x1.5", length=25), book=book)
    assert r.rule_id == "TO-010"
    assert r.review_reasons == [
        "TO-001: condition knurl is not one this service knows; the rule was skipped"
    ]


# ── threads ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "written, matched",
    [
        ("M8", "M8"),
        ("M8x1.25", "M8"),
        ("M6x1.0-6H", "M6"),
        ("m 10 x 1.25", "M10x1.25"),
        ("M8x1", "M8x1"),
        ("M8x1.5", None),  # pitch not in the table for M8
        ("M7", None),
        ("3/8-16 UNC-2B", None),
        ("2-7/8-12 UN-2B", None),
        ("M8 x 12 DEEP", None),
    ],
)
def test_thread_matches_only_on_diameter_and_pitch(written, matched):
    t = match_thread(written, BOOK.threads)
    assert (t.designation if t else None) == matched


def test_inch_tapped_hole_is_planned_but_needs_review():
    r = run(feat("THREADED_HOLE", thread_designation="3/8-16 UNC-2B", depth=15, through=False))
    assert r.rule_id == "THR-050"
    assert r.inputs.thread.matched is None and r.inputs.D is None
    assert any("THR-020" in x and "thread size not known" in x for x in r.review_reasons)


def test_inch_lathe_thread_needs_review():
    r = run(feat("THREAD_ID", thread_designation="2-7/8-12 UN-2B", depth=20))
    assert r.rule_id == "TI-020"
    assert any("TI-010" in x and "not applied" in x for x in r.review_reasons)


def test_metric_lathe_thread_above_m24_needs_no_review():
    r = run(feat("THREAD_ID", thread_designation="M30x2", depth=20))
    assert r.rule_id == "TI-020" and not r.needs_review


# ── decision 2B: IT grade and Ra ─────────────────────────────────────────────
def fit(code, ref="tolerances[0]"):
    return FeatureTolerance(source_ref=ref, tol_type="fit", fit_code=code, text=code)


def test_fit_code_gives_the_it_grade_when_it_grade_is_empty():
    r = run(feat("HOLE", diameter=10, depth=20, tolerances=[fit("H7")]))
    assert r.inputs.it_grade == 7
    assert r.rule_id == "HOLE-020" and "REAM" in ops(r)
    assert not r.needs_review


def test_tightest_it_grade_wins_and_disagreement_needs_review():
    r = run(feat("HOLE", diameter=10, depth=20, it_grade=8, tolerances=[fit("H7")]))
    assert r.inputs.it_grade == 7
    assert r.review_reasons == [
        (
            "IT grade sources disagree (it_grade 8, fit code H7 [tolerances[0]]); the tightest, "
            "IT7, is used"
        )
    ]


def test_thread_class_is_not_an_it_grade():
    for code in ("6H", "6g", "2B"):
        r = run(feat("THREADED_HOLE", thread_designation="M8", depth=16, through=False,
                     tolerances=[fit(code)]))  # fmt: skip
        assert r.inputs.it_grade == 12 and not r.needs_review


def test_fit_pair_is_not_read():
    r = run(feat("HOLE", diameter=10, depth=20, tolerances=[fit("H7/g6")]))
    assert r.inputs.it_grade == 12
    assert "fit code 'H7/g6' [tolerances[0]] not read as an IT grade" in r.review_reasons


@pytest.mark.parametrize(
    "tolerance, shown",
    [
        (FeatureTolerance(source_ref="tolerances[1]", tol_type="plus_minus", upper_mm=0.1,
                          lower_mm=-0.1, text="±0.1"), "±0.1 [tolerances[1]]"),
        (FeatureTolerance(source_ref="tolerances[1]", tol_type="limits", upper_mm=10.015,
                          lower_mm=10.0), "10.015 / 10 mm [tolerances[1]]"),
    ],
)  # fmt: skip
def test_deviation_tolerance_without_grade_keeps_it12_and_needs_review(tolerance, shown):
    r = run(feat("HOLE", diameter=10, depth=20, tolerances=[tolerance]))
    assert r.inputs.it_grade == 12 and r.rule_id == "HOLE-060"
    assert r.review_reasons == [
        f"tolerance {shown} has no IT grade or fit code; IT12 is used, check it"
    ]


def test_deviation_tolerance_with_an_it_grade_needs_no_review():
    pm = FeatureTolerance(tol_type="plus_minus", upper_mm=0.01, lower_mm=-0.01)
    assert not run(feat("HOLE", diameter=10, depth=20, it_grade=7, tolerances=[pm])).needs_review


def test_general_tolerance_is_it12_without_review():
    general = FeatureTolerance(tol_type="general", text="ISO 2768-m")
    r = run(feat("HOLE", diameter=10, depth=20, tolerances=[general]))
    assert r.inputs.it_grade == 12 and not r.needs_review


def finish(value, parameter="Ra", ref="surface_finish[0]"):
    return FeatureFinish(source_ref=ref, parameter=parameter, value=value, unit="um",
                         text=f"{parameter} {value}")  # fmt: skip


def test_smallest_ra_wins_and_disagreement_needs_review():
    r = run(feat("HOLE", diameter=10, depth=20, ra=1.6, finishes=[finish(0.8)]))
    assert r.inputs.ra == 0.8
    assert r.rule_id == "HOLE-035"
    assert r.review_reasons == [
        (
            "Ra sources disagree (ra 1.6, finish Ra 0.8 [surface_finish[0]]); the smallest, "
            "Ra 0.8 µm, is used"
        )
    ]


def test_ra_from_finish_alone_needs_no_review():
    r = run(feat("HOLE", diameter=10, depth=20, finishes=[finish(1.6)]))
    assert r.inputs.ra == 1.6 and r.rule_id == "HOLE-035" and not r.needs_review


def test_pocket_floor_finish_is_read():
    r = run(feat("POCKET", length=40, width=20, depth=8, corner_radius=5, floor_ra=1.6))
    assert r.inputs.ra == 1.6
    assert r.rule_id == "PK-010"


def test_finish_that_is_not_ra_needs_review():
    r = run(feat("HOLE", diameter=10, depth=20, finishes=[finish(6.3, "Rz")]))
    assert r.inputs.ra is None
    assert r.review_reasons == [
        "finish 'Rz 6.3' [surface_finish[0]] is not an Ra value; the rules read Ra only"
    ]


# ── coverage ─────────────────────────────────────────────────────────────────
def test_every_feature_type_has_rules_ending_in_a_catch_all():
    for t in FEATURE_TYPES:
        rules = BOOK.rules_for(t)
        assert rules, t
        assert rules[-1].conditions == {}, t
        assert all(BOOK.steps_for(r.rule_id) for r in rules), t


VALUES = {"thread_designation": "M10"}


@pytest.mark.parametrize("feature_type", FEATURE_TYPES)
def test_every_feature_type_gets_operations(feature_type):
    params = {p: VALUES.get(p, 10.0) for p in REQUIRED_PARAMS[feature_type]}
    r = run(feat(feature_type, **params))
    assert r.rule_id is not None and r.operations
    assert all(o.feature_ids == ["F1"] for o in r.operations)


def test_quantity_is_carried_not_repeated():
    one = run(feat("HOLE", diameter=6.6, depth=10))
    four = run(feat("HOLE", diameter=6.6, depth=10, quantity=4))
    assert four.quantity == 4
    assert ops(four) == ops(one)


def test_part_result_carries_the_part_model_and_material():
    part = _mounting_block()
    result = part_operations(part, BOOK, seed_materials()["AL_6061_T6"], part_model_version=3)
    assert (result.material_code, result.iso_group, result.part_model_version) == (
        "AL_6061_T6",
        "N",
        3,
    )
    assert [f.feature_id for f in result.features] == ["F1", "F2", "F3", "F4", "F5", "F6"]
