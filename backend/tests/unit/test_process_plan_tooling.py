"""
Module 4, Phase B: tool sizes (sizing.py) and tool matching (tooling.py), on the seed rule
book and a small in-memory shop (no database).
"""

import asyncio
from dataclasses import dataclass

import pytest

from app.schemas.part_model import PartFeatures, PartMaterial
from app.services.process_plan.inputs import feature_inputs
from app.services.process_plan.operations import part_operations
from app.services.process_plan.sizing import size_step
from app.services.process_plan.tooling import (
    LIGHT_CUTS_NOTE,
    PartnerQuery,
    ToolQuery,
    ToolRow,
    cut_kind,
    match_tools,
)
from tests.process_plan_seed import feat, seed_book, seed_materials, seed_threads

BOOK = seed_book()
EN8 = seed_materials()["EN8_C40"]
AL = seed_materials()["AL_6061_T6"]


# ── sizes ────────────────────────────────────────────────────────────────────
def size(feature, size_rule, size_param=None, material=EN8):
    inputs = feature_inputs(feature, BOOK.threads, material)
    return size_step(size_rule, size_param, feature, inputs.facts, inputs.thread, BOOK)


@pytest.mark.parametrize("thread", seed_threads(), ids=lambda t: t.designation)
def test_tap_drill_for_every_thread_is_the_table_value(thread):
    f = feat("THREADED_HOLE", thread_designation=thread.designation, depth=20, through=False)
    cut, form = size(f, "D_MINUS_P"), size(f, "D_MINUS_HALF_P")
    assert (cut.size_mm, form.size_mm) == (thread.tap_drill_cut_mm, thread.tap_drill_form_mm)
    assert f"tap drill for {thread.designation}, cutting tap" in cut.basis
    assert size(f, "D").size_mm == thread.nominal_d_mm
    assert size(f, "PITCH").basis.startswith(f"pitch {thread.pitch_mm:g}")


def test_inch_thread_has_no_size_and_says_why():
    f = feat("THREADED_HOLE", thread_designation="3/8-16 UNC-2B", depth=12, through=True)
    for rule in ("D", "D_MINUS_P", "SPOT_FOR_D", "CLEARANCE_MEDIUM", "PITCH"):
        s = size(f, rule)
        assert s.size_mm is None
        assert s.problem == (
            "Thread 3/8-16 UNC-2B is not in the metric thread table, so its size is not known. "
            "Choose the sizes and tools by hand."
        )
        assert s.missing == "thread size"  # one review item for the fact (wording)


def test_clearance_and_counterbore_from_the_screw_row():
    m6 = feat("COUNTERBORED_HOLE", thread_designation="M6", depth=20)
    assert size(m6, "CLEARANCE_MEDIUM").size_mm == 6.6
    assert size(m6, "CBORE_DIA").size_mm == 11
    drawn = feat("COUNTERBORED_HOLE", thread_designation="M6", depth=20, cbore_diameter=12)
    assert size(drawn, "CBORE_DIA").size_mm == 12  # the drawing wins
    assert "from the drawing" in size(drawn, "CBORE_DIA").basis


def test_a_fine_thread_uses_the_same_nominal_size_row_and_names_it():
    s = size(feat("COUNTERBORED_HOLE", thread_designation="M8x1", depth=20), "CLEARANCE_MEDIUM")
    assert s.size_mm == 9
    assert "screw clearance hole table, row M8 (same nominal size as M8x1)" in s.basis


def test_no_screw_row_for_that_size_needs_review():
    s = size(feat("COUNTERBORED_HOLE", thread_designation="M14", depth=20), "CLEARANCE_MEDIUM")
    assert s.size_mm is None and s.problem == (
        "The screw clearance hole table has no row for M14. Choose the size by hand."
    )
    fine = size(feat("COUNTERBORED_HOLE", thread_designation="M14x1.5"), "CBORE_DIA")
    assert fine.problem == (
        "The screw clearance hole table has no row for M14x1.5 or M14. Choose the size by hand."
    )


@pytest.mark.parametrize(
    "diameter, expected", [(10, 9.8), (16, 15.7), (20, 19.7), (5, 4.8), (60, 59.5)]
)
def test_ream_pre_drill_is_diameter_minus_mean_allowance_rounded_down(diameter, expected):
    s = size(feat("HOLE", diameter=diameter, depth=20, it_grade=7), "REAM_PREDRILL")
    assert s.size_mm == expected
    assert "(reaming allowance table, general, Ø" in s.basis


def test_ream_pre_drill_beyond_the_table_needs_review():
    s = size(feat("HOLE", diameter=70, depth=20, it_grade=7), "REAM_PREDRILL")
    assert s.problem == "The reaming allowance table has no row for Ø70. Choose the drill by hand."


def test_bore_pre_drill_leaves_stock_per_side():
    assert size(feat("HOLE", diameter=20, depth=30), "BORE_PREDRILL", 0.3).size_mm == 19.4
    assert size(feat("ID_BORE", diameter=51, length=30), "BORE_PREDRILL", 1).size_mm == 49


def test_spot_drill_and_corner_radius_follow_the_schema_comment():
    spot = size(feat("HOLE", diameter=10, depth=20), "SPOT_FOR_D")
    assert spot.size_mm == 10.4
    assert spot.basis == "spot drill at least Ø10 + 2 x 0.2 = 10.4, else the largest up to Ø12"
    pocket = feat("POCKET", length=40, width=20, depth=8, corner_radius=5)
    assert size(pocket, "CORNER_RADIUS_LIMIT").size_mm == 8  # 2 x 5 x 0.8
    no_radius = feat("POCKET", length=40, width=20, depth=8)
    s = size(no_radius, "CORNER_RADIUS_LIMIT")
    assert s.size_mm == 20 and "no corner radius given" in s.basis


def test_limits_that_cannot_be_checked_are_caveats_not_problems():
    s = size(feat("SURFACE_3D", depth=10), "CONCAVE_RADIUS_LIMIT")
    assert (s.size_mm, s.problem) == (None, None) and "not checked" in s.caveat
    nose = size(
        feat("OD_PROFILE", diameter=40, length=30, min_concave_radius=2), "NOSE_RADIUS_LIMIT"
    )
    assert nose.caveat.startswith(
        "The insert nose radius is not checked against the smallest inside radius R2"
    )


@pytest.mark.parametrize("bar, width", [(20, 2), (25, 2), (40, 3), (80, 4), (100, 5)])
def test_parting_width_by_bar_diameter(bar, width):
    assert size(feat("PART_OFF", diameter=bar), "PARTOFF_WIDTH").size_mm == width


def test_missing_width_and_unknown_rule_need_review():
    groove = feat("GROOVE_OD", diameter=25)
    width = size(groove, "WIDTH_LE")
    assert (width.problem, width.missing) == (
        "Outer groove width is not known. Check the drawing.",
        "width",
    )
    assert "NEW_RULE is not one this program knows" in size(groove, "NEW_RULE").problem


# ── matching, on a small in-memory shop ──────────────────────────────────────
@dataclass(frozen=True)
class T:
    code: str
    type: str
    dc: float | None = None
    owned: int = 0
    free: int = 0
    rating: str = "unrated"
    origin: str = "generic_standard"
    cw: float | None = None
    dc_max: float | None = None
    thread: str | None = None
    tp: float | None = None
    lu: float | None = None
    iface: str | None = None
    insert: bool = False
    holder: bool = False
    min_bore: float | None = None
    tol: str | None = None
    cb: str | None = None
    hand: str | None = None

    def row(self) -> ToolRow:
        return ToolRow(
            self.code, self.code, self.type, self.origin, self.dc, self.cw, self.rating,
            self.iface, self.insert, self.holder, self.min_bore, self.owned, self.free,
            self.cb, self.hand,
        )  # fmt: skip


E = 0.0005


def _matches(t: T, q: ToolQuery) -> bool:
    def le(a, b):
        return a is not None and a <= b + E

    checks = [
        t.type == q.tool_type,
        t.rating != "not_recommended",
        q.thread_designation is None or t.thread == q.thread_designation,
        q.pitch is None or (t.tp is not None and abs(t.tp - q.pitch) <= E),
        q.boring_size is None or (le(t.dc, q.boring_size) and le(q.boring_size, t.dc_max or 0)),
        q.hole_tol_in is None or t.tol in q.hole_tol_in,
        q.dc_eq is None or (t.dc is not None and abs(t.dc - q.dc_eq) <= E),
        q.dc_min is None or (t.dc is not None and t.dc >= q.dc_min - E),
        q.dc_max is None or le(t.dc, q.dc_max),
        q.cw_max is None or le(t.cw, q.cw_max),
        q.cw_eq is None or (t.cw is not None and abs(t.cw - q.cw_eq) <= E),
        q.reach_min is None or t.lu is None or t.lu >= q.reach_min - E,
    ]
    return all(checks)


class FakeShop:
    shop_code = "TEST"

    def __init__(self, tools, machines=None):
        self.tools = list(tools)
        # every operation has a catalogue machine unless the test says otherwise
        self.machines = machines

    async def find_tools(self, query: ToolQuery, iso_group):
        return [t.row() for t in self.tools if _matches(t, query)]

    async def partner_rows(self, q: PartnerQuery):
        return [
            t.row()
            for t in self.tools
            if (t.holder if q.want_holder else t.insert)
            and t.iface in q.interfaces
            and (q.holder_types is None or t.type in q.holder_types)
            and (q.bore_upto is None or t.min_bore is None or t.min_bore <= q.bore_upto)
            and t.rating != "not_recommended"
        ]

    async def largest_drill(self, tool_types):
        drills = [t for t in self.tools if t.type in tool_types and t.dc is not None]
        top = max(drills, key=lambda t: t.dc, default=None)
        return (top.dc, top.code) if top else None

    async def owned_machines(self, operation):
        if self.machines is None:
            return [("VMC-1", "catalogue")]
        return self.machines.get(operation, [])


def plan(features, tools, material=EN8, machines=None):
    part = PartFeatures(
        material=PartMaterial(material_code=material.material_code if material else None),
        features=features,
    )
    result = part_operations(part, BOOK, material)
    return asyncio.run(match_tools(result, part, BOOK, material, FakeShop(tools, machines)))


def step(result, operation, feature=0):
    return next(o for o in result.features[feature].operations if o.operation == operation)


H7 = feat("HOLE", diameter=10, depth=20, through=True, it_grade=7)  # HOLE-020
REAMERS = [
    T("REAM-A-10", "REAMER", 10, owned=1, free=0, rating="first_choice"),
    T("REAM-B-10", "REAMER", 10, owned=1, free=1, rating="good_choice"),
    T("REAM-C-10", "REAMER", 10),
]


def test_status_is_ready_waiting_outsource_and_ready_wins():
    ream = step(plan([H7], REAMERS), "REAM")
    assert (ream.tool.tool_code, ream.status) == ("REAM-B-10", "ready")
    ream = step(plan([H7], REAMERS[:1] + REAMERS[2:]), "REAM")
    assert (ream.tool.tool_code, ream.status) == ("REAM-A-10", "waiting")
    ream = step(plan([H7], REAMERS[2:]), "REAM")
    assert (ream.tool.tool_code, ream.status) == ("REAM-C-10", "outsource")
    assert ream.size_mm == 10 and ream.size_basis == "feature diameter Ø10"


def test_no_catalogue_tool_is_needs_review_not_outsource():
    ream = step(plan([H7], []), "REAM")
    assert (ream.status, ream.tool) == ("needs_review", None)
    assert (
        ream.review_reason
        == "There is no tool for 10 mm in the catalogue. Searched: machine reamer."
    )
    feature = plan([H7], []).features[0]
    assert (
        "Reaming: there is no tool for 10 mm in the catalogue. Searched: machine reamer."
        in feature.review_reasons
    )
    assert feature.needs_review


def test_ream_pre_drill_takes_the_largest_drill_first_even_unowned():
    drills = [
        T("DRL-HSS-09.80", "DRILL_HSS", 9.8),
        T("DRL-HM-09.00", "DRILL_SOLID_CARBIDE", 9.0, owned=1, free=1, rating="first_choice"),
    ]
    drill = step(plan([H7], drills), "DRILL")
    assert (drill.size_mm, drill.tool.tool_code, drill.status) == (
        9.8,
        "DRL-HSS-09.80",
        "outsource",
    )


def test_bore_pre_drill_prefers_an_owned_drill_within_1_mm():
    bore = feat("HOLE", diameter=20, depth=30, through=True, it_grade=5)  # HOLE-010
    drills = [
        T("DRL-19.40", "DRILL_SOLID_CARBIDE", 19.4),
        T("DRL-19.00", "DRILL_HSS", 19.0, owned=1, free=0),
        T("DRL-18.00", "DRILL_HSS", 18.0, owned=1, free=1),  # more than 1 mm under
    ]
    drill = step(plan([bore], drills), "DRILL")
    assert (drill.size_mm, drill.tool.tool_code, drill.status) == (19.4, "DRL-19.00", "waiting")


def test_no_drill_within_1_mm_needs_review():
    drill = step(plan([H7], [T("DRL-HSS-08.50", "DRILL_HSS", 8.5, owned=1, free=1)]), "DRILL")
    assert drill.status == "needs_review"
    assert drill.review_reason.startswith("There is no drill from Ø8.8 to Ø9.8 in the catalogue.")


def test_a_bore_larger_than_every_drill_suggests_tube_stock():
    bush = feat("ID_BORE", diameter=51, length=30, it_grade=9)
    drills = [T("UDRL-40", "DRILL_INDEXABLE", 40, owned=1, free=1)]
    first = plan([bush], drills).features[0].operations[0]
    assert first.status == "needs_review" and first.size_mm == 49
    assert first.review_reason == (
        "There is no drill from Ø48 to Ø49 in the catalogue. Searched: solid carbide drill; twist "
        "drill, HSS / HSS-E; indexable insert drill (U-drill). The largest catalogue drill is Ø40 "
        "(UDRL-40). Drill the largest size, then rough bore, or start from tube stock."
    )


def test_partner_status_is_the_worse_of_the_two_and_an_insert_needs_a_holder():
    od = feat("OD_CYLINDER", diameter=40, length=60, it_grade=7)  # OD-020
    insert = T("INS-CNMG", "TURN_INSERT_NEG", owned=5, free=5, iface="C-N-12", insert=True)
    holder = T("TH-PCLN", "TURN_HOLDER_EXT", owned=1, free=0, iface="C-N-12", holder=True)
    rough = step(plan([od], [insert, holder]), "TURN_OD_ROUGH")
    assert (rough.tool.tool_code, rough.partner.tool_code) == ("INS-CNMG", "TH-PCLN")
    assert (rough.partner.status, rough.status) == ("waiting", "waiting")

    unowned_holder = T("TH-PCLN", "TURN_HOLDER_EXT", iface="C-N-12", holder=True)
    assert step(plan([od], [insert, unowned_holder]), "TURN_OD_ROUGH").status == "outsource"

    alone = step(plan([od], [insert]), "TURN_OD_ROUGH")  # no holder: insert skipped
    assert alone.status == "needs_review" and alone.tool is None


def test_an_insert_with_no_interface_is_kept_with_a_note():
    groove = feat("GROOVE_OD", diameter=25, width=1.6)  # GO-010, WIDTH_LE
    ins = T("SV-GROOVE-1.5", "GROOVE_PART_INSERT", cw=1.5, insert=True)
    g = step(plan([groove], [ins]), "GROOVE_OD")
    assert (g.tool.tool_code, g.status, g.partner) == ("SV-GROOVE-1.5", "outsource", None)
    assert g.review_reason == (
        "The catalogue does not say which holder takes insert SV-GROOVE-1.5, so no holder was "
        "chosen. Choose the holder by hand."
    )


def test_partner_insert_follows_the_material():
    od = feat("OD_CYLINDER", diameter=40, length=60, it_grade=7)
    holder = T("TH-PCLN", "TURN_HOLDER_EXT", owned=1, free=1, iface="C-N-12", holder=True)
    p25 = T("INS-P25", "TURN_INSERT_NEG", owned=1, free=1, iface="C-N-12", insert=True,
            rating="first_choice")  # fmt: skip
    k20 = T("INS-K20", "TURN_INSERT_NEG", owned=1, free=1, iface="C-N-12", insert=True,
            rating="good_choice")  # fmt: skip
    rough = step(plan([od], [holder, k20, p25]), "TURN_OD_ROUGH")
    assert rough.tool.tool_code == "INS-P25"


def test_an_owned_other_type_replaces_an_unowned_preferred_type():
    pocket = feat("POCKET", length=40, width=20, depth=8, corner_radius=5, ra=1.6)  # PK-010
    rough_mill = T("EM-ROUGH-08", "END_MILL_ROUGHING", 8)
    square = T("EM-SQ-08", "END_MILL_SQUARE", 8, owned=1, free=1)
    r = step(plan([pocket], [rough_mill, square], AL), "POCKET_ROUGH")
    assert (r.tool.tool_code, r.status, r.tool.substitute_for) == (
        "EM-SQ-08",
        "ready",
        "END_MILL_ROUGHING",
    )
    # nothing owned: the preferred type stays, outsource
    unowned_square = T("EM-SQ-08", "END_MILL_SQUARE", 8)
    r = step(plan([pocket], [rough_mill, unowned_square], AL), "POCKET_ROUGH")
    assert (r.tool.tool_code, r.status, r.tool.substitute_for) == ("EM-ROUGH-08", "outsource", None)
    # no tool of the preferred type at all: the other type's, noted as a substitute
    r = step(plan([pocket], [unowned_square], AL), "POCKET_ROUGH")
    assert (r.tool.tool_code, r.status, r.tool.substitute_for) == (
        "EM-SQ-08",
        "outsource",
        "END_MILL_ROUGHING",
    )


def test_spot_drill_status_first_then_the_smallest_big_enough():
    spots = [
        T("SPOT-08", "SPOT_DRILL", 8),
        T("SPOT-12", "SPOT_DRILL", 12, owned=1, free=1),
        T("SPOT-16", "SPOT_DRILL", 16, owned=1, free=1),
        T("SPOT-10", "SPOT_DRILL", 10, owned=1, free=1),
    ]
    hole = feat("HOLE", diameter=6.6, depth=10, through=True)  # spot >= 7.0
    assert step(plan([hole], spots), "SPOT_DRILL").tool.tool_code == "SPOT-10"
    big = feat("HOLE", diameter=16, depth=10, through=True)  # >= 16.4: none -> largest <= 12
    assert step(plan([big], spots), "SPOT_DRILL").tool.tool_code == "SPOT-12"


def test_outsourced_and_manual_steps():
    bore = feat("HOLE", diameter=20, depth=30, through=True, it_grade=5)
    hone = step(plan([bore], []), "HONE")
    assert (hone.status, hone.tool, hone.size_mm) == ("outsource", None, 20)


def test_unknown_material_skips_suitability_and_says_so():
    ream = step(plan([H7], REAMERS, material=None), "REAM")
    assert ream.status == "ready"
    assert ream.review_reason == "The material group is not known. Check the material."
    reasons = plan([H7], REAMERS, material=None).features[0].review_reasons
    assert reasons[-1] == (  # one item for the fact, naming the steps it touches
        "The material group is not known. Check the material. Tools not checked against the "
        "material for: reaming."
    )


def test_machine_warnings_for_no_owned_machine_and_user_entered_only():
    bore = feat("HOLE", diameter=20, depth=30, through=True, it_grade=5)  # HONE: outsourced
    machines = {"DRILL": [("USR-VMC", "user_entered")], "SPOT_DRILL": [("VMC-1", "catalogue")]}
    result = plan([bore], [], machines=machines)
    assert result.warnings == [
        "No machine owned in shop TEST can do fine boring (milling). Needed for: F1.",
        (
            "Drilling (machining centre) can only be done on machines entered by users, whose "
            "specs are not checked. Needed for: F1."
        ),
    ]


# ── tie-breaks: chipbreaker by rough / finish, holder hand (never above status) ─
OD = feat("OD_CYLINDER", diameter=40, length=60, it_grade=7)  # OD-020: NEG rough, POS finish


def _insert(code, type_, cb, owned=1, free=1):
    return T(code, type_, owned=owned, free=free, iface="C-N-12", insert=True, cb=cb,
             rating="first_choice")  # fmt: skip


def _holder(code, hand, owned=1, free=1):
    return T(code, "TURN_HOLDER_EXT", owned=owned, free=free, iface="C-N-12", holder=True,
             hand=hand)  # fmt: skip


def test_rough_and_finish_operations_from_the_code():
    assert [cut_kind(o) for o in ("TURN_OD_ROUGH", "TURN_ID_FINISH", "TURN_FACE")] == [
        "rough", "finish", None
    ]  # fmt: skip


def test_roughing_prefers_chipbreaker_r_then_m_then_f():
    inserts = [_insert("INS-A-F", "TURN_INSERT_NEG", "F"), _insert("INS-B-M", "TURN_INSERT_NEG", "M"),
               _insert("INS-C-R", "TURN_INSERT_NEG", "R")]  # fmt: skip
    holder = _holder("TH-R", "R")
    rough = step(plan([OD], [*inserts, holder]), "TURN_OD_ROUGH")
    assert rough.tool.tool_code == "INS-C-R" and rough.note is None
    rough = step(plan([OD], [*inserts[:2], holder]), "TURN_OD_ROUGH")
    assert rough.tool.tool_code == "INS-B-M"


def test_finishing_prefers_chipbreaker_f_then_m_then_r():
    inserts = [_insert("INS-A-R", "TURN_INSERT_POS", "R"), _insert("INS-B-M", "TURN_INSERT_POS", "M"),
               _insert("INS-C-F", "TURN_INSERT_POS", "F")]  # fmt: skip
    finish = step(plan([OD], [*inserts, _holder("TH-R", "R")]), "TURN_OD_FINISH")
    assert finish.tool.tool_code == "INS-C-F"
    finish = step(plan([OD], [*inserts[:2], _holder("TH-R", "R")]), "TURN_OD_FINISH")
    assert finish.tool.tool_code == "INS-B-M"


def test_chipbreaker_never_beats_status_and_an_f_insert_on_roughing_gets_a_note():
    owned_f = _insert("INS-A-F", "TURN_INSERT_NEG", "F")
    unowned_r = _insert("INS-B-R", "TURN_INSERT_NEG", "R", owned=0, free=0)
    rough = step(plan([OD], [owned_f, unowned_r, _holder("TH-R", "R")]), "TURN_OD_ROUGH")
    assert (rough.tool.tool_code, rough.status) == ("INS-A-F", "ready")
    assert rough.note == LIGHT_CUTS_NOTE
    assert rough.review_reason is None  # advice, not a review
    assert not plan([OD], [owned_f, unowned_r, _holder("TH-R", "R")]).features[0].needs_review


def test_holders_prefer_right_hand_then_neutral_then_left_but_never_beat_status():
    ins = _insert("INS-R", "TURN_INSERT_NEG", "R")
    holders = [_holder("TH-A-L", "L"), _holder("TH-B-N", "N"), _holder("TH-C-R", "R")]
    rough = step(plan([OD], [ins, *holders]), "TURN_OD_ROUGH")
    assert rough.partner.tool_code == "TH-C-R"
    rough = step(plan([OD], [ins, *holders[:2]]), "TURN_OD_ROUGH")
    assert rough.partner.tool_code == "TH-B-N"
    unowned_r = _holder("TH-C-R", "R", owned=0, free=0)
    rough = step(plan([OD], [ins, holders[0], unowned_r]), "TURN_OD_ROUGH")
    assert (rough.partner.tool_code, rough.status) == ("TH-A-L", "ready")


# ── C1: tool types that fit the setup (K4a), chamfers on a lathe (23 Dec 2026) ─────
def _turned(type_, fid, end=None, distance=0.0, **params):
    from app.schemas.part_model import AxialPosition, FeatureLocation

    f = feat(type_, fid, **params)
    axial = AxialPosition(from_end=end, distance_mm=distance) if end else None
    return f.model_copy(update={"location": FeatureLocation(face="unknown", axial_position=axial)})


def plan_part(features, tools, bbox):
    from app.schemas.part_model import BoundingBox

    part = PartFeatures(
        material=PartMaterial(material_code="EN8_C40"),
        bounding_box=BoundingBox(**bbox) if bbox else None,
        features=features,
    )
    result = part_operations(part, BOOK, EN8)
    return asyncio.run(match_tools(result, part, BOOK, EN8, FakeShop(tools)))


BUSH_OD = _turned("OD_CYLINDER", "F1", "left", 0, diameter=60, length=8)
LATHE_CHAMFER = _turned("CHAMFER_EDGE", "F6", "left", 8, size=4.5, angle=30)
CHAMFER_TOOLS = [
    T("CHM-6", "CHAMFER_MILL", 6, owned=1, free=1),  # owned, but needs a milling spindle
    T("INS-POS", "TURN_INSERT_POS", iface="C-09", insert=True, owned=1, free=1, cb="F"),
    T("INS-NEG", "TURN_INSERT_NEG", iface="C-12", insert=True, owned=1, free=1, cb="M"),
    T("TH-09", "TURN_HOLDER_EXT", iface="C-09", holder=True, owned=1, free=1, hand="R"),
    T("TH-12", "TURN_HOLDER_EXT", iface="C-12", holder=True, owned=1, free=1, hand="R"),
    T("BB-09", "BORING_BAR", iface="C-09", holder=True, owned=1, free=1, min_bore=10),
    T("CSK-90", "COUNTERSINK", 12, owned=1, free=1),
]
ROUND = {"x": 64, "y": 64, "z": 76}


def test_a_turned_chamfer_gets_a_turning_insert_in_an_external_holder():
    r = plan_part([BUSH_OD, LATHE_CHAMFER], CHAMFER_TOOLS, ROUND)
    ch = step(r, "CHAMFER_EDGE", feature=1)
    assert (ch.tool.tool_code, ch.tool.substitute_for, ch.status) == (
        "INS-POS", "CHAMFER_MILL", "ready"
    )  # fmt: skip
    assert ch.partner.tool_code == "TH-09"  # never the boring bar of the same interface
    # no positive insert: the negative one, then the countersink; never the chamfer mill
    no_pos = [t for t in CHAMFER_TOOLS if t.code not in ("INS-POS",)]
    ch = step(plan_part([BUSH_OD, LATHE_CHAMFER], no_pos, ROUND), "CHAMFER_EDGE", feature=1)
    assert (ch.tool.tool_code, ch.partner.tool_code) == ("INS-NEG", "TH-12")
    # the first type that fits counts as the preferred one: a busy positive insert is still
    # chosen over a free countersink (another type only when it is not owned)
    busy = [T("INS-POS", "TURN_INSERT_POS", iface="C-09", insert=True, owned=1, free=0, cb="F"),
            *[t for t in CHAMFER_TOOLS if t.code != "INS-POS"]]  # fmt: skip
    ch = step(plan_part([BUSH_OD, LATHE_CHAMFER], busy, ROUND), "CHAMFER_EDGE", feature=1)
    assert (ch.tool.tool_code, ch.status) == ("INS-POS", "waiting")
    only_mill = [CHAMFER_TOOLS[0]]
    ch = step(plan_part([BUSH_OD, LATHE_CHAMFER], only_mill, ROUND), "CHAMFER_EDGE", feature=1)
    assert ch.tool is None and ch.status == "needs_review"


def test_a_milled_chamfer_keeps_the_chamfer_mill_and_never_a_turning_insert():
    flat = feat("CHAMFER_EDGE", "F1", size=1, angle=45)  # face top, not a turned part
    ch = step(plan([flat], CHAMFER_TOOLS), "CHAMFER_EDGE")
    assert (ch.tool.tool_code, ch.tool.substitute_for) == ("CHM-6", None)
    no_mill = [t for t in CHAMFER_TOOLS if t.code != "CHM-6"]
    ch = step(plan([flat], no_mill), "CHAMFER_EDGE")
    assert (ch.tool.tool_code, ch.tool.substitute_for) == ("CSK-90", "CHAMFER_MILL")


def test_the_filter_applies_to_every_both_operation():
    """K4a: a countersink step in a turning setup never takes a chamfer mill as substitute;
    in a milling setup it still may."""
    from app.services.process_plan.inputs import feature_inputs
    from app.services.process_plan.tooling import _Context, _match_step

    hole = feat("THREADED_HOLE", "F1", thread_designation="M8x1.25", depth=16, through=False)
    part = PartFeatures(material=PartMaterial(material_code="EN8_C40"), features=[hole])
    csk = next(
        o for o in part_operations(part, BOOK, EN8).features[0].operations
        if o.operation == "COUNTERSINK"
    )  # fmt: skip
    shop = FakeShop([T("CHM-12", "CHAMFER_MILL", 12, owned=1, free=1)])
    inputs = feature_inputs(hole, BOOK.threads, EN8)

    def match(kind):
        ctx = _Context(source=shop, book=BOOK, material=EN8, cache={}, machines={})
        return asyncio.run(_match_step(ctx, csk, hole, inputs, False, kind))

    milling, turning = match("milling"), match("turning")
    assert (milling.tool.tool_code, milling.status) == ("CHM-12", "ready")
    assert turning.tool is None or turning.tool.tool_type != "CHAMFER_MILL"
    assert BOOK.fits_setup("CHAMFER_MILL", "milling") and not BOOK.fits_setup(
        "CHAMFER_MILL", "turning"
    )
    assert BOOK.fits_setup("CHAMFER_MILL", "external") and BOOK.fits_setup("TURN_INSERT_POS", None)
