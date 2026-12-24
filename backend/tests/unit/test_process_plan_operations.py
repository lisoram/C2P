"""
Module 4, Phase A: features -> operations, from the tooling rules (seed CSVs, no database).
"""

import random

import pytest

from app.schemas.part_model import (
    FEATURE_TYPES,
    REQUIRED_PARAMS,
    Feature,
    FeatureFinish,
    FeatureTolerance,
    PartFeatures,
    PartMaterial,
)
from app.services.process_plan.inputs import match_thread
from app.services.process_plan.operations import feature_operations, part_operations
from app.services.process_plan.rulebook import Rule, RuleBook
from tests.process_plan_seed import (
    feat,
    material_for_text,
    reference_scenarios,
    scenario_feature,
    seed_book,
    seed_fastener_holes,
    seed_iso_group_names,
    seed_materials,
    seed_operation_tool_types,
    seed_operation_types,
    seed_ream_allowances,
    seed_rules,
    seed_steps,
    seed_threads,
    seed_tool_type_kinds,
    seed_tool_type_names,
)

BOOK = seed_book()
DESCRIPTION = {r.rule_id: r.description for r in seed_rules()}


def finding(result, fact):
    """The feature's finding for a missing fact (wording: one per fact)."""
    return next(f for f in result.findings if f.fact == fact)


EN8 = seed_materials()["EN8_C40"]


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
    assert f2.review_reasons == [
        "The tooling data has no method for an outer thread. Plan this feature by hand."
    ]
    assert not result.features[2].needs_review


def test_manual_review_rule_marks_needs_review():
    # Ø25.005 IT7 falls in the gap between HOLE-020 (dia_max 25) and HOLE-025 (dia_min 25.01)
    r = run(feat("HOLE", diameter=25.005, depth=20, it_grade=7))
    assert r.rule_id == "HOLE-999"
    assert ops(r) == ["MANUAL_REVIEW"]
    assert r.needs_review
    assert r.review_reasons == [
        (
            "The method “No rule matched” leaves this feature to a person: manual process-engineer "
            "review."
        )
    ]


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
    lists = [
        seed_rules(),
        seed_steps(),
        seed_operation_types(),
        seed_threads(),
        seed_fastener_holes(),
        seed_ream_allowances(),
        seed_operation_tool_types(),
    ]
    for rows in lists:
        rng.shuffle(rows)
    kinds = dict(reversed(list(seed_tool_type_kinds().items())))
    names = dict(reversed(list(seed_tool_type_names().items())))
    groups = dict(reversed(list(seed_iso_group_names().items())))
    shuffled = RuleBook(*lists, kinds, names, groups)
    assert shuffled.key() == BOOK.key()
    assert (
        part_operations(part, shuffled, al).model_dump_json()
        == part_operations(part, BOOK, al).model_dump_json()
    )


# ── the Module 3 reference scenarios ─────────────────────────────────────────
SCENARIOS = reference_scenarios()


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
    r = run(scenario_feature(feature), material_for_text(material))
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
    r = run(scenario_feature(feature), material_for_text(material))
    assert r.rule_id == planned_rule != reference_rule


# ── decision 1B: a rule decided by an unknown value -> needs review ──────────
def test_unknown_through_or_blind_needs_review():
    r = run(feat("THREADED_HOLE", thread_designation="M8"))
    assert r.rule_id == "THR-060"
    assert r.needs_review
    f = finding(r, "through or blind")
    assert (f.not_used, f.used) == ([DESCRIPTION["THR-040"], DESCRIPTION["THR-050"]], [])
    # 24 Dec 2026: the method used and what would change; "blind" changes nothing, so it is
    # not named (the methods stay in not_used)
    assert r.review_reasons == [
        (
            "Whether the tapped hole is through or blind is not known, so a spiral-flute tap is "
            "planned. If the tapped hole is through, use a spiral-point tap instead. Check the "
            "drawing."
        )
    ]
    assert f.if_known == r.review_reasons[0]


def test_unknown_depth_needs_review_but_keeps_the_reference_rule():
    r = run(feat("HOLE", diameter=6.6, through=True))
    assert r.rule_id == "HOLE-060"
    assert r.inputs.depth_ratio is None
    f = finding(r, "depth")
    assert f.not_used == [DESCRIPTION["HOLE-040"], DESCRIPTION["HOLE-045"]]
    # 24 Dec 2026: a line per case, shallowest first, in mm (Ø6.6: 5 x D = 33, 12 x D = 79.2);
    # 5-12 x D stops where the method before it (> 12 x D) takes over
    assert r.review_reasons == [
        (
            "Hole depth is not known, so spot drilling and drilling (machining centre) are planned. "
            "Check the drawing.\n"
            "Deeper than 33 mm, up to 79.2 mm: use a solid carbide drill for drilling (machining "
            "centre) and add deep-hole drilling with a solid carbide deep-hole drill (>5xD).\n"
            "Deeper than 79.2 mm: use gun drilling (normally outsourced) instead."
        )
    ]  # one item for the fact, however many rules it touches


def test_missing_ra_and_flatness_are_no_requirement_not_unknown():
    assert not run(feat("HOLE", diameter=9, depth=15, through=True)).needs_review
    face = run(feat("PLANAR_FACE", length=100, width=60))
    assert face.rule_id == "PF-030" and not face.needs_review


def test_unknown_material_group_needs_review():
    r = run(feat("THREADED_HOLE", thread_designation="M8", depth=16, through=False), None)
    assert r.rule_id == "THR-050"
    f = finding(r, "material group")
    assert DESCRIPTION["THR-010"] in f.not_used and DESCRIPTION["THR-015"] in f.not_used
    assert r.review_reasons[0] == (
        "The material group is not known, so drilling (machining centre) and tapping (cutting "
        "tap) are planned. Check the material.\n"
        "Material in groups H (hardened materials) or S (heat-resistant superalloys and "
        "titanium): use a solid carbide drill for drilling (machining centre) and use thread "
        "milling with a solid carbide thread mill instead of tapping (cutting tap).\n"
        "Material in group K (cast iron): use a straight-flute tap instead of a spiral-flute tap."
    )  # material groups cannot overlap: no "Otherwise"


def test_rule_with_a_condition_key_this_service_does_not_know_is_skipped():
    rules = seed_rules() + [Rule("TO-001", "THREAD_OD", 1, {"knurl": True}, "test")]
    book = RuleBook(rules, seed_steps(), seed_operation_types(), seed_threads())
    r = run(feat("THREAD_OD", thread_designation="M20x1.5", length=25), book=book)
    assert r.rule_id == "TO-010"
    assert r.review_reasons == [
        (
            "The method “test” has a condition this program cannot read (knurl), so it was not used. "
            "Report this to whoever maintains the tooling data."
        )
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


def test_an_inch_thread_is_read_from_its_designation_and_always_needs_review():
    """B1: D and P from the designation; one review item says it was not checked against a
    standard thread table. The method is chosen on the size (Ø9.525, so not THR-020)."""
    r = run(feat("THREADED_HOLE", thread_designation="3/8-16 UNC-2B", depth=15, through=False))
    assert r.rule_id == "THR-050"
    t = r.inputs.thread
    assert (t.matched, t.nominal_d_mm, t.pitch_mm, t.series) == ("3/8-16 UNC", 9.525, 1.5875, "UNC")
    assert r.inputs.D == 9.525
    assert r.review_reasons == [
        (
            "Thread 3/8-16 UNC-2B is an inch thread. Its size was read from the designation (ASME "
            "B1.1): Ø9.525 mm (3/8 in × 25.4) and pitch 1.5875 mm (25.4 / 16 threads per inch). It "
            "was not checked against a standard thread table: check the size, the pitch and the tap "
            "drill."
        )
    ]
    # a numbered size and a size over M24 on a lathe (not in either drawing)
    n10 = run(feat("THREADED_HOLE", thread_designation="#10-32 UNF-2B", depth=10, through=True))
    assert (n10.inputs.D, n10.inputs.thread.pitch_mm) == (4.826, 0.7938)
    big = run(feat("THREAD_ID", thread_designation="1-1/2-6 UNC-2B", depth=30))
    assert (big.rule_id, big.inputs.D) == ("TI-020", 38.1)


def test_an_inch_thread_that_cannot_be_read_is_planned_but_needs_review():
    r = run(feat("THREADED_HOLE", thread_designation="3/8-16 UNJC-3B", depth=15, through=False))
    assert r.rule_id == "THR-050"
    assert r.inputs.thread.matched is None and r.inputs.D is None
    assert finding(r, "thread size").not_used == [DESCRIPTION["THR-020"]]
    assert r.review_reasons[0] == (
        "Thread 3/8-16 UNJC-3B is not in the metric thread table and was not read as an inch "
        "thread, so its size is not known and "
        "spot drilling, drilling (machining centre) and tapping (cutting tap) are planned. If its "
        "diameter is Ø25 or more, use indexable drilling with an indexable insert drill (U-drill) "
        "instead of spot drilling and drilling (machining centre) and use thread milling with a "
        "solid carbide thread mill instead of tapping (cutting tap). Choose the sizes and tools "
        "by hand."
    )


def test_inch_lathe_thread_needs_review():
    r = run(feat("THREAD_ID", thread_designation="2-7/8-12 UN-2B", depth=20))
    assert r.rule_id == "TI-020" and r.inputs.D == 73.025
    assert r.needs_review and r.review_reasons[0].startswith(
        "Thread 2-7/8-12 UN-2B is an inch thread."
    )
    # a bare whole number that can be a numbered size or inches is not read
    amb = run(feat("THREADED_HOLE", thread_designation="4-40 UNC", depth=6, through=False))
    assert amb.inputs.D is None
    assert (
        "Thread 4-40 UNC: the size 4 can be read as the numbered size #4 or as 4 in, so its size "
        "is not known. Check the drawing." in amb.review_reasons
    )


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
            "The tolerance grade is given more than once and the values differ (part model IT8, fit "
            "code H7 (drawing tolerance 1)). The tightest, IT7, is used. Check it."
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
    assert (
        "Fit code H7/g6 (drawing tolerance 1) could not be read as a tolerance grade. Check it."
        in r.review_reasons
    )


@pytest.mark.parametrize(
    "tolerance, shown",
    [
        (FeatureTolerance(source_ref="tolerances[1]", tol_type="plus_minus", upper_mm=0.1,
                          lower_mm=-0.1, text="±0.1"), "±0.1 (drawing tolerance 2)"),
        (FeatureTolerance(source_ref="tolerances[1]", tol_type="limits", upper_mm=10.015,
                          lower_mm=10.0), "10.015 / 10 mm (drawing tolerance 2)"),
    ],
)  # fmt: skip
def test_deviation_tolerance_without_grade_keeps_it12_and_needs_review(tolerance, shown):
    r = run(feat("HOLE", diameter=10, depth=20, tolerances=[tolerance]))
    assert r.inputs.it_grade == 12 and r.rule_id == "HOLE-060"
    assert r.review_reasons == [
        f"Tolerance {shown} has no tolerance grade or fit code, so IT12 is used. Check it."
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
            "The surface finish is given more than once and the values differ (part model Ra 1.6, "
            "drawing Ra 0.8 (drawing finish 1)). The smallest, Ra 0.8 µm, is used. Check it."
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
        (
            "Surface finish Rz 6.3 (drawing finish 1) is not an Ra value, and the methods read Ra "
            "only. Check the finish."
        )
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
