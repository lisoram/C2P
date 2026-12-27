"""
Module 4, Phase B: tool sizes (sizing.py) and tool matching (tooling.py), on the seed rule
book and a small in-memory shop (no database).
"""

import asyncio
from dataclasses import dataclass, replace

import pytest

from app.schemas.part_model import PartFeatures, PartMaterial
from app.services.process_plan.rulebook import MaterialGroup
from app.services.process_plan.inputs import feature_inputs
from app.services.process_plan.operations import feature_operations, part_operations
from app.services.process_plan.sizing import size_step
from app.services.process_plan.tooling import (
    PartnerQuery,
    ToolQuery,
    ToolRow,
    build_search,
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


def test_a_thread_that_is_not_read_has_no_size_and_says_why():
    f = feat("THREADED_HOLE", thread_designation="3/8-16 UNJC-3B", depth=12, through=True)
    for rule in ("D", "D_MINUS_P", "SPOT_FOR_D", "CLEARANCE_MEDIUM", "PITCH"):
        s = size(f, rule)
        assert s.size_mm is None
        assert s.problem == (
            "Thread 3/8-16 UNJC-3B is not in the metric thread table and was not read as an inch "
            "thread, so its size is not known. Choose the sizes and tools by hand."
        )
        assert s.missing == "thread size"  # one review item for the fact (wording)


@pytest.mark.parametrize(
    "written, D, P, cut, form",
    [
        ("1/2-13 UNC-2B", 12.7, 1.9538, 10.7462, 11.7231),  # not in either drawing
        ("#8-32 UNC", 4.1656, 0.7938, 3.3719, 3.7687),  # numbered: (0.060 + 0.013 x 8) in
        ("No. 6-40 UNF", 3.5052, 0.635, 2.8702, 3.1877),
        ("1-1/4-7 UNC-2B", 31.75, 3.6286, 28.1214, 29.9357),
        ("0.75-16 UNF", 19.05, 1.5875, 17.4625, 18.2563),
        ("3/8-16 UNC-2B", 9.525, 1.5875, 7.9375, 8.7313),  # the locknut's F1
    ],
)
def test_inch_sizes_come_from_the_designation_with_their_formulas(written, D, P, cut, form):
    """B1: D from the nominal size (ASME B1.1), P = 25.4 / TPI, tap drills D - P and D - P/2
    (Sandvik Coromant threading formulas); every basis names its formula and source."""
    f = feat("THREADED_HOLE", thread_designation=written, depth=12, through=True)
    assert size(f, "D").size_mm == D
    c, m = size(f, "D_MINUS_P"), size(f, "D_MINUS_HALF_P")
    assert (c.size_mm, m.size_mm) == (cut, form)
    assert c.basis.endswith(
        "(Sandvik Coromant threading formulas; D and P from the designation, ASME B1.1)"
    )
    assert f"D − P = {D:g} − {P:g} = {cut:g}" in c.basis
    assert "threads per inch)" in size(f, "PITCH").basis


def test_inch_screws_have_no_metric_clearance_hole_unless_the_drawing_gives_it():
    f = feat("COUNTERBORED_HOLE", thread_designation="1/4-20 UNC", depth=10)
    s = size(f, "CLEARANCE_MEDIUM")
    assert s.size_mm is None and s.problem == (
        "The screw clearance hole table is for metric screws (ISO 273, ISO 4762), so it has no "
        "size for inch thread 1/4-20 UNC. Choose the size by hand."
    )
    drawn = feat("COUNTERBORED_HOLE", thread_designation="1/4-20 UNC", depth=10, cbore_diameter=11)
    assert size(drawn, "CBORE_DIA").size_mm == 11


def test_a_lathe_thread_is_pre_drilled_for_its_bore_not_its_major_diameter():
    """B2: M30x3.5's bore (tap drill 26.5) minus 2 x 1 mm, not Ø30 minus 2 x 1 (28 would be
    larger than the bore)."""
    m30 = size(feat("THREAD_ID", thread_designation="M30x3.5", depth=30), "BORE_PREDRILL", 1)
    assert m30.size_mm == 24.5
    assert m30.basis == (
        "Ø26.5 (the bore for thread M30, its tap drill size) minus 2 x 1 stock per side: 24.5"
    )
    unc = size(feat("THREAD_ID", thread_designation="1-1/2-6 UNC", depth=30), "BORE_PREDRILL", 1)
    assert unc.size_mm == 31.9  # 33.8667 - 2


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
    kapr: float | None = None
    reach: float | None = None
    reach_basis: str | None = None
    substrate: str | None = None
    hole_type: str | None = None

    def row(self) -> ToolRow:
        return ToolRow(
            self.code, self.code, self.type, self.origin, self.dc, self.cw, self.rating,
            self.iface, self.insert, self.holder, self.min_bore, self.owned, self.free,
            self.cb, self.hand, self.kapr, self.reach, self.reach_basis, self.substrate,
            f"Ø{self.min_bore:g}, tooling data, source TEST" if self.min_bore is not None else None,
            self.hole_type,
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


def test_roughing_takes_a_tough_insert_before_status():
    """24 Dec 2026 (replaces "chipbreaker never beats status"): roughing never takes a
    finishing or cermet insert when a tough one fits, owned or not."""
    owned_f = _insert("INS-A-F", "TURN_INSERT_NEG", "F")
    unowned_r = _insert("INS-B-R", "TURN_INSERT_NEG", "R", owned=0, free=0)
    rough = step(plan([OD], [owned_f, unowned_r, _holder("TH-R", "R")]), "TURN_OD_ROUGH")
    assert (rough.tool.tool_code, rough.status, rough.findings) == ("INS-B-R", "outsource", [])
    assert rough.note is None  # no "take light cuts" note any more


def test_a_cermet_insert_is_not_one_for_roughing():
    cermet_m = replace(_insert("INS-A-M", "TURN_INSERT_NEG", "M"), substrate="CERMET")
    carbide_m = replace(_insert("INS-B-M", "TURN_INSERT_NEG", "M", free=0), substrate="HM")
    rough = step(plan([OD], [cermet_m, carbide_m, _holder("TH-R", "R")]), "TURN_OD_ROUGH")
    assert (rough.tool.tool_code, rough.status) == ("INS-B-M", "waiting")


def test_an_insert_whose_chipbreaker_is_not_known_comes_before_a_finishing_one():
    plain = _insert("INS-B-X", "TURN_INSERT_NEG", None, owned=0, free=0)
    rough = step(plan([OD], [_insert("INS-A-F", "TURN_INSERT_NEG", "F"), plain,
                             _holder("TH-R", "R")]), "TURN_OD_ROUGH")  # fmt: skip
    assert rough.tool.tool_code == "INS-B-X" and rough.findings == []


def test_no_tough_insert_is_a_review_item_and_the_step_is_not_ready():
    f_only = [_insert("INS-A-F", "TURN_INSERT_NEG", "F"),
              replace(_insert("INS-C-F", "TURN_INSERT_NEG", "F"), substrate="CERMET"),
              _holder("TH-R", "R")]  # fmt: skip
    result = plan([OD], f_only)
    rough = step(result, "TURN_OD_ROUGH")
    assert (rough.tool.tool_code, rough.status) == ("INS-A-F", "needs_review")
    assert [f.text for f in rough.findings] == [
        (
            "No insert for roughing (chipbreaker M or R, not cermet) in the catalogue fits this "
            "step, so INS-A-F, a finishing insert (chipbreaker F), is planned. Choose an insert for "
            "roughing."
        )
    ]
    assert result.features[0].needs_review
    finish = step(result, "TURN_OD_FINISH")
    assert finish.findings == []  # finishing takes F inserts as before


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
    T("TH-09", "TURN_HOLDER_EXT", iface="C-09", holder=True, owned=1, free=1, hand="R", kapr=95),
    T("TH-12", "TURN_HOLDER_EXT", iface="C-12", holder=True, owned=1, free=1, hand="R", kapr=95),
    T("BB-09", "BORING_BAR", iface="C-09", holder=True, owned=1, free=1, min_bore=10),
    T("CSK-90", "COUNTERSINK", 12, owned=1, free=1),
]
ROUND = {"x": 64, "y": 64, "z": 76}


def test_a_turned_chamfer_gets_a_turning_insert_in_an_external_holder():
    r = plan_part([BUSH_OD, LATHE_CHAMFER], CHAMFER_TOOLS, ROUND)
    ch = step(r, "CHAMFER_EDGE", feature=1)
    # B7: chosen because the chamfer mill does not fit a lathe, not in place of it
    assert (ch.tool.tool_code, ch.tool.substitute_for, ch.status) == ("INS-POS", None, "ready")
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


# ── B7: can the lathe chamfer's insert and holder cut it (24 Dec 2026) ───────────
BUSH_CHAMFER_TEXT = (
    "Holder TH-09 (95°) with insert INS-POS (C-shape, 80°, ISO 1832), cutting towards the chuck "
    "from the left end (as drawn), cuts a chamfer facing that end at up to 95° to the axis, and "
    "one facing the other end at up to 5° (180° − 95° − 80°). This chamfer is 30°: to the axis, "
    "or to the end face (60° to the axis). The part model says neither which, nor which way the "
    "chamfer faces.\n"
    "If it faces the other end, it cannot be cut (at most 5° to the axis).\n"
    "Check the drawing; if it cannot be cut from this end, turn it from the other end or choose "
    "a holder that can."
)


def test_the_bush_30_degree_chamfer_cannot_be_cut_if_it_faces_away_from_its_end():
    """The bush's F6 (4.5 x 30°, 8 mm from the left end): a C (80°) insert in a 95° holder
    cuts it facing the left end, never facing the other end (trailing edge 5°)."""
    r = plan_part([BUSH_OD, LATHE_CHAMFER], CHAMFER_TOOLS, ROUND)
    ch = step(r, "CHAMFER_EDGE", feature=1)
    assert [f.text for f in ch.findings] == [BUSH_CHAMFER_TEXT]
    assert ch.status == "ready"  # a review item, not a missing tool


V_TOOLS = [
    T("INS-V", "TURN_INSERT_POS", iface="V-16", insert=True, owned=1, free=0, cb="F"),
    T("TH-V", "TURN_HOLDER_EXT", iface="V-16", holder=True, owned=1, free=1, hand="R", kapr=93),
]


V_READY = [
    T("INS-V", "TURN_INSERT_POS", iface="V-16", insert=True, owned=1, free=1, cb="F"),
    V_TOOLS[1],
]
SHAFT = _turned("OD_CYLINDER", "F1", "left", 0, diameter=40, length=50)
EDGE_45 = _turned("CHAMFER_EDGE", "F2", "left", 0, size=1, angle=45)
C_AWAY = "If it faces the other end, it cannot be cut (at most 5° to the axis)."


def chamfer_step(tools):
    return step(plan_part([SHAFT, EDGE_45], tools, {"x": 50, "y": 40, "z": 40}), "CHAMFER_EDGE",
                feature=1)  # fmt: skip


def test_a_ready_insert_that_cuts_the_chamfer_either_way_is_chosen():
    """Not in either drawing: 1 x 45° on a Ø40 shaft end. C (80°) in 95°: 5° facing the other
    end, so one way only; V (35°) in 93°: 52°, so either way. Both ready: V, and the step says
    why."""
    ch = chamfer_step([*CHAMFER_TOOLS, *V_READY])
    assert (ch.tool.tool_code, ch.partner.tool_code, ch.status) == ("INS-V", "TH-V", "ready")
    assert ch.findings == [] and ch.note.endswith(
        "Chosen so that it can cut this chamfer whichever way it faces."
    )


def test_a_waiting_insert_never_replaces_a_ready_one_that_cuts_one_way():
    """V is waiting (none free), C is ready and cuts the chamfer facing its end: C stays, with
    the review item for the other direction. Only C in the shop: the same."""
    for tools in ([*CHAMFER_TOOLS, *V_TOOLS], CHAMFER_TOOLS):
        ch = chamfer_step(tools)
        assert (ch.tool.tool_code, ch.status) == ("INS-POS", "ready")
        assert ch.findings[0].text.splitlines()[1] == C_AWAY
        assert not (ch.note or "").startswith("Chosen")


def test_the_best_stock_status_that_cuts_one_way_wins_over_a_worse_one_that_cuts_every_way():
    """The same rule a step down: C waiting, V outsourced (not owned): C stays."""
    busy_c = [replace(t, free=0) if t.code in ("INS-POS", "INS-NEG") else t for t in CHAMFER_TOOLS]
    outsourced_v = [replace(V_TOOLS[0], owned=0, free=0), V_TOOLS[1]]
    ch = chamfer_step([*busy_c, *outsourced_v])
    assert (ch.tool.tool_code, ch.status) == ("INS-POS", "waiting")
    assert ch.findings[0].text.splitlines()[1] == C_AWAY


def test_a_ready_pair_that_cannot_be_checked_does_not_keep_a_waiting_one_out():
    """The ready holders give no lead angle, so they are not known to cut it at all; the
    waiting V is known to cut it either way: V."""
    no_kapr = [replace(t, kapr=None) if t.code in ("TH-09", "TH-12") else t for t in CHAMFER_TOOLS]
    ch = chamfer_step([*no_kapr, *V_TOOLS])
    assert (ch.tool.tool_code, ch.status) == ("INS-V", "waiting")
    assert ch.findings == []


def test_the_tool_picker_lists_first_the_insert_the_plan_chose_for_a_chamfer():
    """The first option is the plan's pick, from the end its setup turns."""
    from app.services.process_plan.tooling import step_options

    inputs = feature_inputs(EDGE_45, BOOK.threads, EN8)

    def first(tools, end):
        planned = chamfer_step(tools)
        turn = (end, None, None) if end else None
        found = asyncio.run(step_options(FakeShop(tools), BOOK, EN8, planned, EDGE_45, inputs,
                                         False, "turning", 5, turn))  # fmt: skip
        return planned.tool.tool_code, found.options[0][0].tool_code

    assert first([*CHAMFER_TOOLS, *V_READY], "left") == ("INS-V", "INS-V")
    assert first([*CHAMFER_TOOLS, *V_TOOLS], "left") == ("INS-POS", "INS-POS")  # V waiting
    assert first([*CHAMFER_TOOLS, *V_READY], None)[1] == "INS-POS"  # end not known: rank order


def test_a_chamfer_exactly_at_a_limit_is_a_review_item():
    """Zero margin (agreed): an S (90°) insert in a 75° holder reaches 75° outward and 15°
    inward; a 15° chamfer (15° or 75° to the axis) is exactly at both limits in some reading."""
    from app.services.process_plan.lathe import chamfer_check

    edge = _turned("CHAMFER_EDGE", "F2", "right", 0, size=2, angle=15)
    ok, text = chamfer_check(edge, "right", "TH-S", 75, "INS-S", "S-N-12")
    assert not ok
    assert text.splitlines()[1:3] == [
        (
            "If it faces the right end (as drawn), 75° to the axis is exactly at the limit (75°), "
            "with no clearance left: check it."
        ),
        (
            "If it faces the other end, it cannot be cut at 75° (at most 15° to the axis); 15° to the "
            "axis is exactly at the limit (15°), with no clearance left: check it."
        ),
    ]
    # just under both limits in every reading: nothing to check (not in either drawing)
    v = _turned("CHAMFER_EDGE", "F2", "right", 0, size=1, angle=45)
    assert chamfer_check(v, "right", "TH-V", 93, "INS-V", "V-C-16") == (True, None)


def test_a_chamfer_with_an_unknown_angle_or_holder_angle_is_not_checked_and_says_so():
    from app.services.process_plan.lathe import chamfer_check

    no_angle = _turned("CHAMFER_EDGE", "F2", "left", 0, size=1)
    assert chamfer_check(no_angle, "left", "TH", 95, "INS", "C-09") == (
        False,
        (
            "The chamfer angle is not known, so whether holder TH with insert INS can cut it is not "
            "checked. Check the drawing."
        ),
    )
    edge = _turned("CHAMFER_EDGE", "F2", "left", 0, size=1, angle=45)
    assert chamfer_check(edge, "left", "TH", None, "INS", "C-09")[1].startswith(
        "The catalogue gives no lead angle for holder TH"
    )
    assert (
        "whose included angle this program does not have"
        in chamfer_check(edge, "left", "TH", 95, "INS-R", "R-N-12")[1]
    )


def test_a_counterbored_hole_drill_is_as_long_as_the_hole_is_deep():
    f = feat("COUNTERBORED_HOLE", thread_designation="M6", cbore_depth=6.4, hole_depth=40)
    drill = next(o for o in feature_operations(f, BOOK, EN8).operations if o.operation == "DRILL")
    inputs = feature_inputs(f, BOOK.threads, EN8)
    sized = size(f, drill.size_rule, drill.size_param)
    search = build_search("DRILL_SOLID_CARBIDE", drill, sized, f, inputs, False)
    assert search.query.reach_min == 40


@pytest.mark.parametrize(
    ("rating", "tool", "status"),
    [("unrated", "EM-ROUGH-08", "outsource"), ("good_choice", "EM-SQ-08", "ready")],
)
def test_a_hardened_part_only_swaps_to_a_tool_rated_for_it(rating, tool, status):
    pocket = feat("POCKET", length=40, width=20, depth=8, corner_radius=5, ra=1.6)  # PK-010
    tools = [
        T("EM-ROUGH-08", "END_MILL_ROUGHING", 8),
        T("EM-SQ-08", "END_MILL_SQUARE", 8, owned=1, free=1, rating=rating),
    ]
    hard = MaterialGroup("EN31", "H", 60)
    rough = plan([pocket], tools, material=hard).features[0].operations[0]
    assert (rough.tool.tool_code, rough.status) == (tool, status)


# ── through-hole-only taps (F5d finding, 27 Dec 2026) ────────────────────────
def _taps(*, flute_owned, point_owned=1, straight_owned=0):
    def tap(code, kind, owned, hole):
        return T(code, kind, 8, owned=owned, free=owned, thread="M8", tp=1.25, hole_type=hole)

    return [
        tap("TAP-FLUTE", "TAP_SPIRAL_FLUTE", flute_owned, "blind"),
        tap("TAP-POINT", "TAP_SPIRAL_POINT", point_owned, "through"),
        tap("TAP-STRAIGHT", "TAP_STRAIGHT_FLUTE", straight_owned, "both"),
    ]


def _tapping(through, tools):
    extra = {} if through is None else {"through": through}
    hole = feat("THREADED_HOLE", thread_designation="M8x1.25", depth=16, **extra)
    return step(plan([hole], tools), "TAP")


@pytest.mark.parametrize("through", [False, None])
def test_a_through_hole_tap_is_not_used_unless_the_hole_is_through(through):
    tap = _tapping(through, _taps(flute_owned=0))
    assert (tap.tool.tool_code, tap.status) == ("TAP-FLUTE", "outsource")
    tap = _tapping(through, _taps(flute_owned=0, straight_owned=1))
    assert (tap.tool.tool_code, tap.status) == ("TAP-STRAIGHT", "ready")


def test_a_through_hole_still_takes_the_through_hole_tap():
    assert _tapping(True, _taps(flute_owned=1)).tool.tool_code == "TAP-POINT"
