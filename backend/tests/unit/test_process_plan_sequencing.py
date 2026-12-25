"""
Module 4, Phase C: setups and step order (sequencing.py), on the seed rule book (no database).
"""

import random

import pytest

from app.schemas.part_model import (
    AxialPosition,
    BoundingBox,
    Feature,
    FeatureLocation,
    FeatureParams,
    PartFeatures,
    PartMaterial,
    Stock,
)
from app.schemas.process_plan import PlannedOperation, ToolChoice
from app.services.process_plan.operations import part_operations
from app.services.process_plan.rulebook import RuleBook
from app.services.process_plan.sequencing import (
    EITHER_END,
    MILL_ORDER,
    NO_FACE,
    NO_LENGTH,
    NO_POSITION,
    OUTSIDE_EDGE,
    ROUND_PART_FACE,
    TURN_AND_MILL,
    WHICH_END,
    feature_places,
    order_setup,
    sequence_plan,
    setup_place,
)
from tests.process_plan_seed import (
    feat,
    reference_scenarios,
    scenario_feature,
    seed_book,
    seed_fastener_holes,
    seed_materials,
    seed_operation_tool_types,
    seed_operation_types,
    seed_ream_allowances,
    seed_rules,
    seed_steps,
    seed_threads,
    seed_tool_type_kinds,
)

BOOK = seed_book()
EN8 = seed_materials()["EN8_C40"]
BUSH_BOX = BoundingBox(x=64, y=64, z=76)  # round, length 76 along z
BLOCK = Stock(
    shape="block",
    dimensions={"x": 100, "y": 75, "z": 40},
    material_code="EN8_C40",
    source="user",
)
BAR = Stock(
    shape="round_bar",
    dimensions={"diameter": 70, "length": 82},
    material_code="EN8_C40",
    source="user",
)


def turned(type_, fid, end=None, distance=0.0, **params) -> Feature:
    axial = AxialPosition(from_end=end, distance_mm=distance) if end else None
    return Feature(
        id=fid,
        type=type_,
        params=FeatureParams(**params),
        location=FeatureLocation(face="unknown", axial_position=axial),
        confidence="high",
        origin="user",
    )


def milled(type_, fid, face, **params) -> Feature:
    f = feat(type_, fid, **params)
    return f.model_copy(update={"location": FeatureLocation(face=face)})


def plan(features, bbox=None, stock=None, book=BOOK, material=EN8):
    part = PartFeatures(
        material=PartMaterial(material_code=material.material_code),
        bounding_box=bbox,
        features=features,
    )
    return sequence_plan(part_operations(part, book, material), part, stock)


def steps_in_order(result):
    return sorted(
        ((o, f.feature_id) for f in result.features for o in f.operations),
        key=lambda x: x[0].step_no,
    )


def line(result):
    return [(fid, o.operation, o.setup_no) for o, fid in steps_in_order(result)]


def feature(result, fid):
    return next(f for f in result.features if f.feature_id == fid)


# ── the two checks the spec asks for ─────────────────────────────────────────
def assert_dependencies_hold(result):
    """No step before one it depends on: a feature's steps in rule order; turning setups
    before milling, milling before external; MANUAL_REVIEW last; numbers 10, 20, ..."""
    kind = {s.number: s.kind for s in result.setups}
    rank = {"turning": 0, "milling": 1, "external": 2}
    for f in result.features:
        by_rule = sorted(f.operations, key=lambda o: o.order_in_feature)
        assert [o.step_no for o in by_rule] == sorted(o.step_no for o in by_rule), f.feature_id
    ordered = steps_in_order(result)
    assert [o.step_no for o, _ in ordered] == [10 * (i + 1) for i in range(len(ordered))]
    setup_seq = [o.setup_no for o, _ in ordered]
    placed = [n for n in setup_seq if n is not None]
    assert placed == sorted(placed)  # setups are contiguous and in order
    assert [rank[kind[n]] for n in placed] == sorted(rank[kind[n]] for n in placed)
    assert all(n is not None for n in setup_seq[: len(placed)])  # unplaced steps last
    assert [s.number for s in result.setups] == list(range(1, len(result.setups) + 1))


def _scenario_part():
    features = []
    for i, (_, _, _, spec, _) in enumerate(reference_scenarios()):
        features.append(scenario_feature(spec, f"F{i + 1}"))
    return features


def _random_parts(n=60):
    rng = random.Random(4)
    specs = [s[3] for s in reference_scenarios()]
    for _ in range(n):
        features = []
        for i in range(rng.randint(1, 9)):
            f = scenario_feature(rng.choice(specs), f"F{i + 1}")
            if rng.random() < 0.5:
                axial = AxialPosition(
                    from_end=rng.choice(["left", "right"]), distance_mm=rng.uniform(0, 60)
                )
                face = "unknown"
            else:
                axial, face = None, rng.choice(["top", "bottom", "front", "unknown"])
            f = f.model_copy(update={"location": FeatureLocation(face=face, axial_position=axial)})
            features.append(f)
        yield features, rng.choice([BUSH_BOX, None])


def test_no_step_comes_before_one_it_depends_on():
    assert_dependencies_hold(plan(_scenario_part(), BUSH_BOX))
    for features, bbox in _random_parts():
        assert_dependencies_hold(plan(features, bbox))


def test_the_same_input_gives_the_same_plan():
    features = _scenario_part()
    first = plan(features, BUSH_BOX, BAR).model_dump_json()
    assert plan(features, BUSH_BOX, BAR).model_dump_json() == first
    rng = random.Random(9)
    lists = [
        seed_rules(), seed_steps(), seed_operation_types(), seed_threads(),
        seed_fastener_holes(), seed_ream_allowances(), seed_operation_tool_types(),
    ]  # fmt: skip
    for rows in lists:
        rng.shuffle(rows)
    book = RuleBook(*lists, seed_tool_type_kinds())
    assert plan(features, BUSH_BOX, BAR, book=book).model_dump_json() == first


def test_order_setup_keeps_the_rule_order_against_the_stage_order():
    """A rule whose steps run against the stage table (none in the seed) keeps its order."""

    def step(seq, operation):
        return PlannedOperation(
            feature_ids=["F1"], order_in_feature=seq, operation=operation,
            operation_name=operation, machine_kind="milling", outsourced_by_default=False,
            optional=False, size_rule="ANY",
        )  # fmt: skip

    items = [(0, step(1, "REAM")), (0, step(2, "DRILL")), (1, step(1, "SPOT_DRILL"))]
    assert [s.operation for _, s in order_setup(items)] == ["SPOT_DRILL", "REAM", "DRILL"]


# ── turning setups ───────────────────────────────────────────────────────────
BUSH = [
    turned("OD_CYLINDER", "F1", "left", 8, diameter=64, length=6),
    turned("OD_CYLINDER", "F2", "left", 0, diameter=60, length=8, it_grade=7),
    turned("ID_BORE", "F3", "left", 0, diameter=51, depth=76, through=True),
    turned("OD_CYLINDER", "F4", "right", 0, diameter=55, length=62),
    turned("CHAMFER_EDGE", "F5", size=0.5, angle=45),
    turned("CHAMFER_EDGE", "F6", "left", 8, size=4.5, angle=30),
]


def test_turned_features_go_to_the_end_their_centre_is_nearer():
    r = plan(BUSH, BUSH_BOX, BAR)
    assert [(s.number, s.kind, s.label) for s in r.setups] == [
        (1, "turning", "left end (as drawn)"),
        (2, "turning", "right end (as drawn)"),
    ]  # C1: the chamfers are turned, so no milling setup
    assert r.setups[0].feature_ids == ["F1", "F2", "F3", "F5", "F6"]
    assert r.setups[1].feature_ids == ["F4"]
    assert EITHER_END in feature(r, "F3").review_reasons  # through: either end
    assert r.warnings[0] == WHICH_END and TURN_AND_MILL not in r.warnings
    assert r.warnings[-1].endswith("facing to length and parting off.")


def test_where_each_feature_is_for_the_warning_on_a_moved_step():
    """24 Dec 2026: the end or face a feature was placed by; None when it was placed for want
    of one (F3 through: either end; F5 no axial position)."""
    part = PartFeatures(
        material=PartMaterial(material_code="EN8_C40"), bounding_box=BUSH_BOX, features=BUSH
    )
    r = sequence_plan(part_operations(part, BOOK, EN8), part, BAR)
    kind = {s.number: s.kind for s in r.setups}
    kinds = {f.feature_id: {kind[o.setup_no] for o in f.operations} for f in r.features}
    assert feature_places(kinds, part) == {
        "F1": {"turning": "left"},
        "F2": {"turning": "left"},
        "F3": {"turning": None},
        "F4": {"turning": "right"},
        "F5": {"turning": None},
        "F6": {"turning": "left"},
    }
    assert [setup_place(s) for s in r.setups] == ["left", "right"]
    holes = [milled("HOLE", "F1", "top", diameter=6), milled("HOLE", "F2", "unknown", diameter=6)]
    part = PartFeatures(material=PartMaterial(material_code="EN8_C40"), features=holes)
    assert feature_places({"F1": {"milling"}, "F2": {"milling"}}, part) == {
        "F1": {"milling": "top"},
        "F2": {"milling": None},
    }
    r = plan(holes)
    assert [(s.label, setup_place(s)) for s in r.setups] == [
        ("top face", "top"),
        ("face not known", None),
    ]


def test_rough_before_finish_and_tool_grouping_in_a_turning_setup():
    r = plan(BUSH, BUSH_BOX)
    assert [x for x in line(r) if x[2] == 1] == [
        ("F1", "TURN_OD_ROUGH", 1),
        ("F2", "TURN_OD_ROUGH", 1),
        ("F3", "DRILL_LATHE", 1),
        ("F3", "TURN_ID_ROUGH", 1),
        ("F1", "TURN_OD_FINISH", 1),
        ("F2", "TURN_OD_FINISH", 1),
        ("F3", "TURN_ID_FINISH", 1),
        ("F5", "CHAMFER_EDGE", 1),  # C1: chamfers last (stage 70)
        ("F6", "CHAMFER_EDGE", 1),
    ]


def test_an_edge_chamfer_on_a_turned_part_is_turned_and_needs_review():
    """C1 (K3a): F6 by its axial position (left end); F5 has none, so the first turning
    setup with the usual review. Both: assumed outside edge (needs review)."""
    r = plan(BUSH, BUSH_BOX)
    for fid in ("F5", "F6"):
        step = feature(r, fid).operations[0]
        assert (step.operation, step.machine_kind, step.setup_no) == ("CHAMFER_EDGE", "both", 1)
        reasons = feature(r, fid).review_reasons
        assert OUTSIDE_EDGE in reasons and feature(r, fid).needs_review
        assert NO_FACE not in reasons and ROUND_PART_FACE not in reasons
    assert NO_POSITION in feature(r, "F5").review_reasons
    assert NO_POSITION not in feature(r, "F6").review_reasons
    assert OUTSIDE_EDGE == (  # the wording approved for C1, as a sentence (23 Dec 2026)
        "Assumed to be on an outside edge; if it is inside a bore, the external holder will "
        "not reach it."
    )


def test_a_chamfer_with_a_known_face_or_on_a_milled_part_is_milled():
    flat = milled("CHAMFER_EDGE", "F7", "top", size=1, angle=45)
    r = plan([*BUSH, flat], BUSH_BOX)
    assert [(s.kind, s.label) for s in r.setups][-1] == ("milling", "top face")
    assert feature(r, "F7").operations[0].setup_no == 3
    assert OUTSIDE_EDGE not in feature(r, "F7").review_reasons
    block = plan([milled("CHAMFER_EDGE", "F1", "top", size=1, angle=45)])
    assert [(s.kind, s.label) for s in block.setups] == [("milling", "top face")]
    assert block.features[0].review_reasons == [] and block.features[0].operations[0].note is None
    # a turned part's chamfer whose face is not known: turned even at the right end
    right = turned("CHAMFER_EDGE", "F8", "right", 0, size=1, angle=45)
    r = plan([*BUSH[:4], right], BUSH_BOX)
    assert (feature(r, "F8").operations[0].setup_no, r.setups[1].feature_ids) == (2, ["F4", "F8"])


def test_a_feature_in_the_far_half_goes_to_that_end_whatever_it_is_measured_from():
    box = BoundingBox(x=216.916, y=89.5096, z=89.5096)
    thread = turned("ID_BORE", "F1", "left", 131.826, diameter=60, depth=54)
    near = turned("OD_CYLINDER", "F2", "left", 0, diameter=88, length=20)
    r = plan([near, thread], box)
    assert [(s.label, s.feature_ids) for s in r.setups] == [
        ("left end (as drawn)", ["F2"]),
        ("right end (as drawn)", ["F1"]),
    ]


def test_full_length_and_no_position_go_to_the_first_turning_setup_with_review():
    full = turned("OD_CYLINDER", "F1", "left", 0, diameter=60, length=76)
    right = turned("OD_CYLINDER", "F2", "right", 0, diameter=55, length=20)
    loose = turned("GROOVE_OD", "F3", diameter=50, width=2)
    r = plan([full, right, loose], BUSH_BOX)
    assert [(s.label, s.feature_ids) for s in r.setups] == [
        ("right end (as drawn)", ["F1", "F2", "F3"])
    ]
    assert EITHER_END in feature(r, "F1").review_reasons
    assert NO_POSITION in feature(r, "F3").review_reasons
    assert WHICH_END not in r.warnings  # one turning setup


def test_no_part_length_uses_the_end_it_is_measured_from():
    r = plan([turned("OD_CYLINDER", "F1", "right", 30, diameter=40, length=10)], bbox=None)
    assert r.setups[0].label == "right end (as drawn)"
    assert NO_LENGTH in feature(r, "F1").review_reasons


def test_two_lathe_pre_drills_give_a_warning_and_one_does_not():
    one = turned("ID_BORE", "F1", "left", 0, diameter=30, depth=20, it_grade=7)
    two = turned("ID_BORE", "F2", "right", 0, diameter=32, depth=20, it_grade=7)
    r = plan([one, two], BUSH_BOX)
    warning = next(w for w in r.warnings if "drill on the turning axis" in w)
    assert warning.startswith("2 steps drill on the turning axis: step ")
    assert warning.endswith(". One drill followed by boring may be enough.")
    assert not any("drill on the turning axis" in w for w in plan([one], BUSH_BOX).warnings)


# ── milling setups ───────────────────────────────────────────────────────────
def test_one_milling_setup_per_face_in_the_fixed_face_order():
    r = plan(
        [
            milled("HOLE", "F1", "front", diameter=6.6, depth=10, through=True),
            milled("SLOT", "F2", "bottom", width=12, depth=6, length=50),
            milled("HOLE", "F3", "unknown", diameter=6.6, depth=10, through=True),
            milled("POCKET", "F4", "top", length=40, width=20, depth=8),
        ],
        stock=BLOCK,
    )
    assert [(s.label, s.feature_ids, s.needs_review) for s in r.setups] == [
        ("top face", ["F4"], False),
        ("bottom face", ["F2"], False),
        ("front face", ["F1"], False),
        ("face not known", ["F3"], True),
    ]
    assert NO_FACE in feature(r, "F3").review_reasons
    assert ROUND_PART_FACE not in feature(r, "F3").review_reasons  # not a turned part

    assert r.warnings == [
        MILL_ORDER,
        (
            "Stock preparation is not in the part model, so it is not planned: squaring the "
            "stock to the part's size."
        ),
    ]


def test_a_milled_feature_with_no_face_on_a_turned_part_is_one_review_item():
    """Wording (23 Dec 2026): "face not known" and "on a round part" are one fact."""
    hole = milled("HOLE", "F7", "unknown", diameter=6.6, depth=10, through=True)
    r = plan([*BUSH, hole], BUSH_BOX)
    assert feature(r, "F7").review_reasons == [ROUND_PART_FACE]
    assert ROUND_PART_FACE == (
        "Where this is on the round part is not known: on the diameter (radial) or in an end "
        "face, and at what angle. So its setup is not known. Check the drawing."
    )


def test_stage_order_on_one_face():
    r = plan(
        [
            milled("HOLE", "F1", "top", diameter=6.6, depth=10, through=True),
            milled("POCKET", "F2", "top", length=40, width=20, depth=8, ra=1.6),
        ]
    )
    assert line(r) == [
        ("F2", "POCKET_ROUGH", 1),
        ("F1", "SPOT_DRILL", 1),
        ("F1", "DRILL", 1),
        ("F2", "POCKET_FINISH", 1),
    ]


def test_same_tool_steps_are_kept_together_within_a_stage():
    holes = [
        milled("HOLE", "F1", "top", diameter=6.6, depth=10, through=True),
        milled("HOLE", "F2", "top", diameter=8, depth=10, through=True),
        milled("HOLE", "F3", "top", diameter=6.6, depth=10, through=True),
    ]
    part = PartFeatures(material=PartMaterial(material_code="EN8_C40"), features=holes)
    result = part_operations(part, BOOK, EN8)
    spot = {"F1": "SPOT-10", "F2": "SPOT-12", "F3": "SPOT-10"}
    features = []
    for f in result.features:
        ops = [
            o.model_copy(
                update={
                    "tool": ToolChoice(
                        tool_code=spot[f.feature_id] if o.operation == "SPOT_DRILL" else "DRL",
                        name="x",
                        tool_type="x",
                        origin="generic_standard",
                        suitability="unrated",
                    )
                }
            )
            for o in f.operations
        ]
        features.append(f.model_copy(update={"operations": ops}))
    r = sequence_plan(result.model_copy(update={"features": features}), part)
    assert [x[0] for x in line(r) if x[1] == "SPOT_DRILL"] == ["F1", "F3", "F2"]


# ── outsourced, manual, stock ────────────────────────────────────────────────
def test_steps_outsourced_by_default_go_to_one_external_setup_last():
    r = plan([milled("HOLE", "F1", "top", diameter=20, depth=30, through=True, it_grade=5)])
    assert [(s.kind, s.label) for s in r.setups] == [
        ("milling", "top face"),
        ("external", "outsourced"),
    ]
    assert line(r)[-1] == ("F1", "HONE", 2)


def test_manual_review_steps_are_last_in_no_setup():
    odd = milled("HOLE", "F2", "top", diameter=25.005, depth=20, through=True, it_grade=7)
    r = plan([odd, milled("HOLE", "F1", "top", diameter=6.6, depth=10, through=True)])
    assert feature(r, "F2").rule_id == "HOLE-999"
    assert line(r)[-1] == ("F2", "MANUAL_REVIEW", None)
    assert_dependencies_hold(r)


@pytest.mark.parametrize(
    "extra, expected",
    [
        ([], "facing to length and parting off."),
        (["TURNED_FACE"], "parting off."),
        (["TURNED_FACE", "PART_OFF"], None),
    ],
)
def test_bar_stock_warning_names_what_the_part_model_lacks(extra, expected):
    features = [turned("OD_CYLINDER", "F1", "left", 0, diameter=60, length=20)]
    if "TURNED_FACE" in extra:
        features.append(turned("TURNED_FACE", "F2", "left", 0))
    if "PART_OFF" in extra:
        features.append(turned("PART_OFF", "F3", "right", 0, diameter=60))
    warnings = [w for w in plan(features, BUSH_BOX, BAR).warnings if w.startswith("Stock")]
    assert warnings == (
        [f"Stock preparation is not in the part model, so it is not planned: {expected}"]
        if expected
        else []
    )


def test_an_external_threads_span_and_reach_come_from_its_length():
    # merged with Module 2.5 Phase C: an external thread's extent is its length (it was read
    # from depth, which THREAD_OD does not have, so its span and reach were never known)
    from app.services.process_plan.sequencing import axial_span, reach_from_end

    thread = Feature(
        id="F1",
        type="THREAD_OD",
        params=FeatureParams(thread_designation="M20x1.5", length=25),
        location=FeatureLocation(
            face="unknown", axial_position=AxialPosition(from_end="right", distance_mm=0)
        ),
        confidence="high",
        origin="user",
    )
    assert axial_span(thread, 100) == (75, 100)
    assert reach_from_end(thread, "right", 100) == 25
