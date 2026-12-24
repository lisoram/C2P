"""
Module 4, B2 (24 Dec 2026): one lathe drill for the coaxial bores of an end, rough boring when
the drill leaves more than the method allows, and the boring bar's reach. On a sleeve that is in
neither test drawing, the seed rule book and a small in-memory shop (no database).
"""

import asyncio
from dataclasses import replace

from app.schemas.part_model import BoundingBox, PartFeatures, PartMaterial
from app.services.process_plan.lathe import merge_lathe_predrills
from app.services.process_plan.operations import part_operations
from app.services.process_plan.sequencing import reach_from_end, sequence_plan, step_reach
from app.services.process_plan.tooling import match_tools
from tests.unit.test_process_plan_tooling import BOOK, EN8, FakeShop, T, _turned

# a sleeve 120 long, Ø80: from the left a Ø30 H7 bore (precision method, rough boring optional)
# then a Ø36 Ra 1.6 bore (fine-finish method, no rough boring); from the right an M30x2 thread
# (bored to its tap drill size 28) then a Ø45 bore (general method, rough boring required)
SLEEVE = {"x": 120, "y": 80, "z": 80}
LEFT_H7 = _turned("ID_BORE", "F1", "left", 0, diameter=30, depth=40, it_grade=7)
LEFT_FINE = _turned("ID_BORE", "F2", "left", 40, diameter=36, depth=30, ra=1.6)
RIGHT_M30 = _turned("THREAD_ID", "F3", "right", 0, thread_designation="M30x2", depth=20)
RIGHT_BORE = _turned("ID_BORE", "F4", "right", 20, diameter=45, depth=30)
FEATURES = [LEFT_H7, LEFT_FINE, RIGHT_M30, RIGHT_BORE]
BASIS = "maximum overhang OHX 100 mm (tooling data, source TEST)"
TOOLS = [
    T("DRL-28", "DRILL_HSS", 28, owned=1, free=1, lu=80),
    T("UDRL-40", "DRILL_INDEXABLE", 40, owned=1, free=1, lu=120),
    T("INS-C09", "TURN_INSERT_POS", iface="C-09", insert=True, owned=1, free=1, cb="F"),
    T("BAR-LONG", "BORING_BAR", iface="C-09", holder=True, owned=1, free=1, min_bore=20,
      kapr=95, reach=100, reach_basis=BASIS),
    T("THR-INS", "THREAD_INSERT", tp=2.0, iface="16IR", insert=True, owned=1, free=1),
    T("THR-BAR", "THREAD_TURN_BAR_INT", iface="16IR", holder=True, owned=1, free=1),
]  # fmt: skip


def run(features=FEATURES, tools=TOOLS, bbox=SLEEVE, merge=True):
    part = PartFeatures(
        material=PartMaterial(material_code="EN8_C40"),
        bounding_box=BoundingBox(**bbox) if bbox else None,
        features=features,
    )
    result = part_operations(part, BOOK, EN8)
    if merge:
        result = merge_lathe_predrills(result, part, BOOK, EN8)
    matched = asyncio.run(match_tools(result, part, BOOK, EN8, FakeShop(tools)))
    return sequence_plan(matched, part)


def ops(result, fid):
    fo = next(f for f in result.features if f.feature_id == fid)
    return [(s.order_in_feature, s.operation, s.optional) for s in fo.operations]


def op(result, fid, operation):
    fo = next(f for f in result.features if f.feature_id == fid)
    return next(s for s in fo.operations if s.operation == operation)


def test_the_depth_from_an_end_is_the_far_end_of_the_feature():
    assert reach_from_end(LEFT_FINE, "left", 120) == 70  # 40 + 30
    assert reach_from_end(RIGHT_BORE, "right", 120) == 50
    assert reach_from_end(LEFT_FINE, "right", 120) == 80  # 120 - 40
    assert reach_from_end(LEFT_FINE, "right", None) is None  # the length is not known
    assert reach_from_end(_turned("ID_BORE", "F9", diameter=20, depth=10), "left", 120) is None


def test_one_drill_per_end_sized_for_the_smallest_bore():
    r = run()
    left = op(r, "F1", "DRILL_LATHE")
    assert (left.feature_ids, left.size_mm, left.reach_mm) == (["F1", "F2"], 28, 70)
    assert left.tool.tool_code == "DRL-28"
    assert left.note.endswith(
        "One drill for F1 and F2 (on the turning axis, from the left end (as drawn)): sized for "
        "the smallest, F1."
    )
    assert "DRILL_LATHE" not in [o for _, o, _ in ops(r, "F2")]
    right = op(r, "F3", "DRILL_LATHE")  # the thread's bore (28) - 2 x 1 = 26 < Ø45's 43
    assert (right.feature_ids, right.size_mm, right.reach_mm) == (["F3", "F4"], 26, 50)
    assert "DRILL_LATHE" not in [o for _, o, _ in ops(r, "F4")]
    # one pre-drill per end: two left in the plan, so the "may be enough" warning stays
    assert any("2 steps drill on the turning axis" in w for w in r.warnings)


def test_rough_boring_is_added_where_the_method_has_none_and_the_drill_leaves_too_much():
    r = run()
    # F2's fine-finish method: drill, finish bore. The Ø28 drill leaves 4 mm per side on Ø36.
    assert ops(r, "F2") == [(2, "TURN_ID_ROUGH", False), (3, "TURN_ID_FINISH", False)]
    rough = op(r, "F2", "TURN_ID_ROUGH")
    assert rough.note.startswith(
        "Added by the plan (the method has no rough boring): the drill (Ø28) leaves 4 mm per "
        "side on Ø36, more than the 1 mm the method leaves for finish boring."
    )
    assert rough.tool.tool_code == "INS-C09" and rough.partner.tool_code == "BAR-LONG"
    # F1: the drill is its own size (28 for Ø30), so its optional rough boring stays optional
    assert (2, "TURN_ID_ROUGH", True) in ops(r, "F1")
    # F3 (thread, no rough boring in its method): no drill from Ø25 to Ø26 in the catalogue
    assert [o for _, o, _ in ops(r, "F3")] == [
        "DRILL_LATHE", "TURN_ID_ROUGH", "TURN_ID_FINISH", "THREAD_TURN_ID",
    ]  # fmt: skip
    assert op(r, "F3", "TURN_ID_ROUGH").note.startswith(
        "Added by the plan (the method has no rough boring): the catalogue has no drill within "
        "1 mm under Ø26, so the drill leaves more than the 1 mm per side the method leaves for "
        "finish boring on Ø28 (the bore for thread M30x2, its tap drill size)."
    )
    # F4's general method already requires rough boring: unchanged
    assert ops(r, "F4") == [(2, "TURN_ID_ROUGH", False), (3, "TURN_ID_FINISH", True)]


def test_an_optional_rough_boring_step_is_made_required_with_the_reason():
    """A Ø50 H7 bore alone (precision method, rough boring optional): the largest drill is
    Ø40, 7 mm under its pre-drill size 48."""
    bore = _turned("ID_BORE", "F1", "left", 0, diameter=50, depth=30, it_grade=7)
    r = run([bore])
    rough = op(r, "F1", "TURN_ID_ROUGH")
    assert not rough.optional
    assert rough.note.startswith(
        "Not optional here: the drill can be at most Ø40 (the largest in the catalogue), which "
        "leaves 5 mm per side on Ø50, more than the 1 mm the method leaves for finish boring."
    )
    drill = op(r, "F1", "DRILL_LATHE")
    assert drill.feature_ids == ["F1"] and drill.reach_mm == 30 and drill.tool is None


def test_a_boring_bar_that_does_not_reach_is_a_review_item_with_its_source():
    short = [t for t in TOOLS if t.code != "BAR-LONG"] + [
        T("BAR-SHORT", "BORING_BAR", iface="C-09", holder=True, owned=1, free=1, min_bore=20,
          kapr=95, reach=64, reach_basis="maximum overhang in steel 4 × shank Ø16 = 64 mm "
          "(tooling data, source DIN-TOOL-STANDARDS, nominal_rule)"),
    ]  # fmt: skip
    r = run(tools=short)
    finish = op(r, "F2", "TURN_ID_FINISH")  # Ø36, 40 to 70 mm from the left end
    assert [f.text for f in finish.findings] == [
        (
            "No boring bar that takes this insert reaches 70 mm from the left end (as drawn): "
            "BAR-SHORT reaches 64 mm (maximum overhang in steel 4 × shank Ø16 = 64 mm (tooling "
            "data, source DIN-TOOL-STANDARDS, nominal_rule)). Use a longer bar, or bore from the "
            "other end."
        )
    ]
    assert op(r, "F1", "TURN_ID_FINISH").findings == []  # Ø30 goes 40 mm deep: 64 reaches


def test_a_bar_that_reaches_wins_over_a_busy_one_that_does_not():
    both = [*TOOLS, T("BAR-FREE-SHORT", "BORING_BAR", iface="C-09", holder=True, owned=2,
                      free=2, min_bore=25, kapr=95, reach=50)]  # fmt: skip
    r = run(tools=both)
    assert op(r, "F2", "TURN_ID_FINISH").partner.tool_code == "BAR-LONG"


def test_an_unknown_reach_or_depth_is_a_review_item():
    unknown = [t for t in TOOLS if t.code != "BAR-LONG"] + [
        T("BAR-X", "BORING_BAR", iface="C-09", holder=True, owned=1, free=1, min_bore=20)
    ]
    r = run(tools=unknown)
    assert [f.text for f in op(r, "F1", "TURN_ID_FINISH").findings] == [
        (
            "The catalogue gives no reach for boring bar BAR-X, so it is not checked against the "
            "40 mm this goes from the left end (as drawn). Check it."
        )
    ]
    nowhere = _turned("ID_BORE", "F1", None, diameter=30, depth=40, it_grade=7)
    r = run([nowhere])
    assert [f.text for f in op(r, "F1", "TURN_ID_FINISH").findings] == [
        (
            "How deep this goes from the left end (as drawn) is not known (its position along the "
            "part or its depth is missing), so the reach of boring bar BAR-LONG is not checked. "
            "Check it."
        )
    ]


def test_drills_sized_to_the_finished_hole_are_never_merged():
    """Small bores drilled to size (no boring) keep their own drills."""
    a = _turned("ID_BORE", "F1", "left", 0, diameter=10, depth=20)
    b = _turned("ID_BORE", "F2", "left", 20, diameter=12, depth=20)
    tools = [*TOOLS, T("DRL-10", "DRILL_HSS", 10, owned=1, free=1),
             T("DRL-12", "DRILL_HSS", 12, owned=1, free=1)]  # fmt: skip
    r = run([a, b], tools)
    assert op(r, "F1", "DRILL_LATHE").feature_ids == ["F1"]
    assert op(r, "F2", "DRILL_LATHE").feature_ids == ["F2"]


def test_a_bore_with_no_boring_bar_chosen_says_the_reach_is_not_checked():
    """An insert whose holder the catalogue does not give (as the locknut's Ø76.2 bore)."""
    loose = [t for t in TOOLS if t.code not in ("INS-C09", "BAR-LONG")] + [
        T("INS-LOOSE", "TURN_INSERT_POS", insert=True, owned=1, free=1, cb="F")
    ]
    r = run(tools=loose)
    assert [f.text for f in op(r, "F2", "TURN_ID_FINISH").findings] == [
        (
            "The catalogue does not say which holder takes insert INS-LOOSE, so no holder was "
            "chosen. Choose the holder by hand."
        ),
        (
            "No boring bar is chosen, so the reach is not checked against the 70 mm this goes from "
            "the left end (as drawn). Check it."
        ),
    ]


def _picked(operation, fid, codes, tools, feature, end="left", need=None, why=None):
    from datetime import UTC, datetime

    from app.schemas.process_plan import ChangeToolEdit, PlanStep
    from app.services.process_plan.editing import check_tool
    from app.services.process_plan.inputs import feature_inputs
    from tests.unit.test_process_plan_editing import CheckShop

    part = PartFeatures(material=PartMaterial(material_code="EN8_C40"), features=[feature])
    o = next(o for o in part_operations(part, BOOK, EN8).features[0].operations
             if o.operation == operation)  # fmt: skip
    step = PlanStep(step_key=f"{fid}.{o.order_in_feature}", step_no=10, setup_no=1,
                    **o.model_dump(exclude={"step_no", "setup_no"}))  # fmt: skip
    edit = ChangeToolEdit(op="change_tool", step=step.step_key, tool_code=codes[0],
                          partner_code=codes[1])  # fmt: skip
    inputs = feature_inputs(feature, BOOK.threads, EN8)
    now = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
    return asyncio.run(check_tool(CheckShop(tools), BOOK, EN8, feature, inputs, step, edit, False,
                                  now, "turning", (end, need, why))).warnings  # fmt: skip


def test_a_boring_bar_picked_by_hand_is_checked_for_reach():
    short = [*TOOLS, T("BAR-SHORT", "BORING_BAR", iface="C-09", holder=True, owned=1, free=1,
                       min_bore=20, kapr=95, reach=64, reach_basis=BASIS)]  # fmt: skip
    warnings = _picked("TURN_ID_FINISH", "F2", ("INS-C09", "BAR-SHORT"), short, LEFT_FINE,
                       need=70)  # fmt: skip
    assert warnings[-1].startswith(
        "No boring bar that takes this insert reaches 70 mm from the left end (as drawn): "
        "BAR-SHORT reaches 64 mm"
    )
    ok = _picked("TURN_ID_FINISH", "F2", ("INS-C09", "BAR-LONG"), short, LEFT_FINE, need=70)
    assert not any("reach" in w for w in ok)


def test_a_chamfer_insert_and_holder_picked_by_hand_are_checked():
    from tests.unit.test_process_plan_tooling import BUSH_CHAMFER_TEXT, CHAMFER_TOOLS

    chamfer = _turned("CHAMFER_EDGE", "F6", "left", 8, size=4.5, angle=30)
    warnings = _picked("CHAMFER_EDGE", "F6", ("INS-POS", "TH-09"), CHAMFER_TOOLS, chamfer)
    assert warnings == [BUSH_CHAMFER_TEXT]


# ── the depth must be one the part model can be trusted with (24 Dec 2026) ──────────
# A tube 200 long, Ø100, in neither drawing.
TUBE = {"x": 200, "y": 100, "z": 100}
LONG_BORE = _turned("ID_BORE", "F1", "left", 20, diameter=30, depth=120)  # 20 to 140 from left


def _part(*features, bbox=TUBE):
    return PartFeatures(material=PartMaterial(material_code="EN8_C40"),
                        bounding_box=BoundingBox(**bbox), features=list(features))  # fmt: skip


def test_the_depth_is_from_the_entry_face_to_the_far_end_of_the_bore():
    part = _part(LONG_BORE)
    assert step_reach([LONG_BORE], "left", part) == (140, None)  # 20 + 120
    assert step_reach([LONG_BORE], "right", part) == (180, None)  # 200 - 20


def test_bores_over_the_same_stretch_of_the_axis_are_not_trusted():
    """F2 (Ø36, 80 from the right: 120 to 200) lies over F1 (20 to 140): one of them is wrong,
    so neither the drill nor the bar is taken as reaching, and the step says why."""
    over = _turned("ID_BORE", "F2", "right", 0, diameter=36, depth=80)
    why = ("cannot be trusted (the part model puts F2 (120 to 200) over the same stretch of the "
           "axis as F1 (20 to 140), in mm from the left end, which cannot all be right)")  # fmt: skip
    assert step_reach([over], "right", _part(LONG_BORE, over)) == (None, why)
    r = run([LONG_BORE, over], bbox=TUBE)
    assert f"How deep this goes from the right end (as drawn) {why}, so the reach of boring bar " \
           "BAR-LONG is not checked. Check it." in [f.text for f in op(r, "F2", "TURN_ID_FINISH").findings]  # fmt: skip
    drill = op(
        r, "F1", "DRILL_LATHE"
    )  # DRL-28 reaches 80, F1 goes 140 deep: not taken as long enough
    assert drill.reach_mm is None and drill.tool.tool_code == "DRL-28"
    assert drill.findings[-1].text.startswith(
        "How deep this drill goes from the left end (as drawn) cannot be trusted (the part model "
        "puts F1 (20 to 140) over the same stretch of the axis as F2 (120 to 200)"
    )
    assert drill.findings[-1].text.endswith("so the drill's length is not checked. Check it.")
    alone = run([LONG_BORE], bbox=TUBE)  # the same bore alone: the drill does not reach 140
    assert op(alone, "F1", "DRILL_LATHE").tool is None


def test_a_low_confidence_or_overlong_bore_is_not_trusted():
    low = LONG_BORE.model_copy(update={"confidence": "low"})
    assert step_reach([low], "left", _part(low)) == (
        None,
        "cannot be trusted (the part model gives F1 low confidence)",
    )
    past = _turned("ID_BORE", "F1", "left", 100, diameter=30, depth=140)
    assert step_reach([past], "left", _part(past)) == (None, (
        "cannot be trusted (the part model puts F1 at 100 to 240 mm from the left end, past the "
        "part's length (200 mm))"
    ))  # fmt: skip
    r = run([low], bbox=TUBE)
    assert [f.text for f in op(r, "F1", "TURN_ID_FINISH").findings] == [
        (
            "How deep this goes from the left end (as drawn) cannot be trusted (the part model gives "
            "F1 low confidence), so the reach of boring bar BAR-LONG is not checked. Check it."
        )
    ]


def test_bores_that_meet_end_to_end_are_trusted():
    """The sleeve: F1 0 to 40 and F2 40 to 70 from the left share only their boundary."""
    assert step_reach([LEFT_H7, LEFT_FINE], "left", _part(*FEATURES, bbox=SLEEVE)) == (70, None)


def test_a_bar_picked_by_hand_on_an_untrusted_depth_is_not_taken_as_reaching():
    why = "cannot be trusted (the part model gives F2 low confidence)"
    warnings = _picked("TURN_ID_FINISH", "F2", ("INS-C09", "BAR-LONG"), TOOLS, LEFT_FINE,
                       why=why)  # fmt: skip
    assert warnings[-1] == (
        f"How deep this goes from the left end (as drawn) {why}, so the reach of boring bar "
        "BAR-LONG is not checked. Check it."
    )


def test_an_insert_with_no_known_bar_never_ranks_as_reaching():
    """The sleeve's F2 (70 mm from the left): a ready insert whose holder the catalogue does not
    give, against a bar that reaches (100 mm) but is busy. The loose insert is not known to
    reach, so it does not tie with the bar that does and win on status."""
    busy_long = [replace(t, free=0) if t.code == "BAR-LONG" else t for t in TOOLS]
    tools = [*busy_long, T("INS-LOOSE", "TURN_INSERT_POS", insert=True, owned=1, free=1, cb="F")]
    finish = op(run(tools=tools), "F2", "TURN_ID_FINISH")
    assert (finish.tool.tool_code, finish.partner.tool_code, finish.status) == (
        "INS-C09",
        "BAR-LONG",
        "waiting",
    )
    assert finish.findings == []
