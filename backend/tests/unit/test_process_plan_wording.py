"""
Module 4 wording (agreed 23 Dec 2026): review texts and step notes in plain words, one review
item per missing fact per feature, and the spot drill's and countersink's notes completed from
the plan as it is. Seed CSVs and a small in-memory shop (no database).
"""

import asyncio
import csv
import re
import uuid
from datetime import UTC, datetime

import pytest

from app.schemas.part_model import (
    FEATURE_TYPES,
    REQUIRED_PARAMS,
    FeatureTolerance,
    PartFeatures,
    PartMaterial,
)
from app.schemas.process_plan import ChangeToolEdit, DeleteEdit, MoveEdit, ReviewFinding, ToolChoice
from app.services.process_plan.editing import (
    ToolCheck,
    apply_delete,
    apply_move,
    apply_tool,
    build_document,
    review_items,
    settle,
)
from app.services.process_plan.operations import part_operations
from app.services.process_plan.sequencing import sequence_plan
from app.services.process_plan.tooling import match_tools
from app.services.process_plan.wording import (
    NOTES,
    compose,
    countersink_hint,
    plain_note,
    ref_text,
    spot_drill_hint,
)
from tests.process_plan_seed import SEED, feat, seed_book, seed_materials
from tests.unit.test_process_plan_tooling import FakeShop, T

BOOK = seed_book()
EN8 = seed_materials()["EN8_C40"]
NOW = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
PM_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")

# what a person must never read: rule codes, UPPER_CASE codes, table and field names, raw refs
FORBIDDEN = [
    re.compile(r"\b[A-Z]{2,4}-\d{3}\b"),  # HOLE-040, THR-020
    re.compile(r"\b[A-Z0-9]+_[A-Z0-9_]+\b"),  # END_MILL_ROUGHING, DRILL_LATHE
    re.compile(
        r"metric_threads|fastener_holes|ream_allowances|operation_tool_types|insert_interface"
        r"|it_grade|floor_ra|\[tolerances|\[surface_finish|rule_operations"
    ),
]


def readable(text: str) -> bool:
    return not any(p.search(text) for p in FORBIDDEN)


def run(features, tools, material=EN8, machines=None):
    """Phases A-C and the saved document, in the small shop."""
    part = PartFeatures(
        material=PartMaterial(material_code=material.material_code if material else None),
        features=features,
    )
    result = part_operations(part, BOOK, material, part_model_id=PM_ID, part_model_version=1)
    matched = asyncio.run(match_tools(result, part, BOOK, material, FakeShop(tools, machines)))
    return build_document(sequence_plan(matched, part))


def step(doc, operation, feature="F1"):
    return next(s for s in doc.steps if s.operation == operation and s.feature_ids[0] == feature)


# ── the notes of the tooling data ────────────────────────────────────────────
def test_every_rule_step_note_of_the_tooling_data_has_plain_wording():
    with (SEED / "19_rule_operations.csv").open(encoding="utf-8") as f:
        notes = {r["note"] for r in csv.DictReader(f) if r["note"]}
    assert notes == set(NOTES)
    for note, (plain, hint) in NOTES.items():
        assert plain or hint, note
        assert plain is None or readable(plain), plain
    assert plain_note("Skip when a solid carbide drill is used") == (None, "spot_drill")
    assert plain_note("D = slot width") == ("Cutter diameter equals the slot width.", None)
    assert plain_note("A note the table does not have") == ("A note the table does not have", None)


def test_a_drawing_source_counts_from_1():
    assert ref_text("tolerances[1]") == "drawing tolerance 2"
    assert ref_text("surface_finish[0]") == "drawing finish 1"
    assert ref_text(None) is None


# ── no codes anywhere a person reads ─────────────────────────────────────────
VALUES = {"thread_designation": "3/8-16 UNC-2B"}


def test_no_codes_in_any_text_of_a_plan_with_every_feature_type():
    """Every feature type, an inch thread, no tools, no material, no machines: as many review
    texts as the planner can give, all in plain words."""
    features = [
        feat(t, f"F{i}", **{p: VALUES.get(p, 10.0) for p in REQUIRED_PARAMS[t]})
        for i, t in enumerate(FEATURE_TYPES, start=1)
    ]
    features.append(
        feat(
            "HOLE",
            "F99",
            diameter=10,
            depth=20,
            tolerances=[
                FeatureTolerance(
                    source_ref="tolerances[1]",
                    tol_type="plus_minus",
                    upper_mm=0.1,
                    lower_mm=-0.1,
                    nominal_mm=10,
                    text="Ø10 ±0.1",
                )
            ],
        )
    )
    doc = run(features, [], material=None, machines={})
    texts = [i.text for i in review_items(doc, 2)]
    texts += [s.note or "" for s in doc.steps] + [s.hint or "" for s in doc.steps]
    texts += [s.review_reason or "" for s in doc.steps]
    assert len(texts) > 40
    assert [t for t in texts if not readable(t)] == []


# ── one item per missing fact per feature ────────────────────────────────────
def test_findings_of_one_fact_become_one_item_naming_every_rule_and_step():
    fact = "Hole depth is not known. Check the drawing."
    findings = [
        ReviewFinding(fact="depth", text=fact, not_used=["Deep hole"]),
        ReviewFinding(text="A text of its own."),
        ReviewFinding(fact="depth", text=fact, not_used=["Very deep hole"], used=["General"]),
    ]
    doc = run([feat("HOLE", diameter=6.6, through=True)], [])
    steps = [
        s.model_copy(update={"findings": [ReviewFinding(fact="depth", text=fact,
                                                        effect="No size, so no tool, for")]})
        for s in doc.steps
    ]  # fmt: skip
    assert compose(findings, steps) == [
        (
            "Hole depth is not known. Check the drawing. Methods not used because of this: "
            "“Deep hole”; “Very deep hole”. Method used anyway: “General”. No size, so no tool, "
            "for: spot drilling and drilling (machining centre)."
        ),
        "A text of its own.",
    ]


def test_the_same_problem_on_several_steps_is_one_item_naming_them():
    same = ReviewFinding(text="The catalogue has no such tool.")
    doc = run([feat("HOLE", diameter=6.6, through=True)], [])
    steps = [s.model_copy(update={"findings": [same]}) for s in doc.steps]
    assert compose([], steps) == [
        "Spot drilling and drilling (machining centre): the catalogue has no such tool."
    ]


INCH = feat("THREADED_HOLE", thread_designation="3/8-16 UNC-2B", depth=15, through=False)
INCH_ITEM = (
    "Thread 3/8-16 UNC-2B is not in the metric thread table, so its size is not known. Choose "
    "the sizes and tools by hand. Method not used because of this: “Large thread (> M24): bore "
    "to minor diameter, thread mill”. No size, so no tool, for: spot drilling, drilling "
    "(machining centre), countersinking and tapping (cutting tap)."
)


def test_an_inch_thread_is_one_item_for_the_rule_and_every_step():
    doc = run([INCH], [])
    assert doc.features[0].review_reasons == [INCH_ITEM]


def test_a_tool_picked_by_hand_takes_its_step_out_of_the_item():
    doc = run([INCH], [])
    tap = step(doc, "TAP")
    tool = ToolChoice(tool_code="TAP-X", name="TAP-X", tool_type="TAP_SPIRAL_FLUTE",
                      origin="generic_standard", suitability="unrated")  # fmt: skip
    check = ToolCheck(tool, None, "ready", None, ["w"], NOW)
    d = apply_tool(doc, ChangeToolEdit(op="change_tool", step=tap.step_key, tool_code="TAP-X"),
                   check)  # fmt: skip
    assert d.features[0].review_reasons == [
        INCH_ITEM.replace(", countersinking and tapping (cutting tap).", " and countersinking.")
    ]
    assert step(d, "TAP").findings == [] and step(d, "TAP").review_reason is None


def test_a_plan_saved_before_the_wording_keeps_its_texts():
    doc = run([INCH], [])
    old = doc.model_copy(update={
        "features": [f.model_copy(update={"findings": None, "review_reasons": ["old text"]})
                     for f in doc.features],
        "steps": [s.model_copy(update={"findings": None, "note_hint": None, "hint": None})
                  for s in doc.steps],
    })  # fmt: skip
    again = settle(old)
    assert again.features[0].review_reasons == ["old text"]
    assert all(s.hint is None for s in again.steps)


# ── the spot drill's note ────────────────────────────────────────────────────
HOLE = feat("HOLE", diameter=6.6, depth=10, through=True)
SPOT = T("SPOT-10", "SPOT_DRILL", 10, owned=1, free=1)
CARBIDE = T("DRL-HM-6.6", "DRILL_SOLID_CARBIDE", 6.6, owned=1, free=1, lu=20)
HSS = T("DRL-HSS-6.6", "DRILL_HSS", 6.6, owned=1, free=1, lu=60)


def test_a_solid_carbide_drill_lets_the_spot_drilling_be_skipped_unless_it_chamfers():
    doc = run([HOLE], [SPOT, CARBIDE])
    spot, drill = step(doc, "SPOT_DRILL"), step(doc, "DRILL")
    assert spot.note is None and spot.note_hint == "spot_drill"
    assert spot.hint == (
        f"This hole's drill (step {drill.step_no}, DRL-HM-6.6) is solid carbide, so this spot "
        "drilling can be skipped, but only if it is not needed to chamfer the hole edge."
    )


def test_a_drill_that_is_not_solid_carbide_keeps_the_spot_drilling():
    doc = run([HOLE], [SPOT, HSS])
    assert step(doc, "SPOT_DRILL").hint == (
        f"This hole's drill (step {step(doc, 'DRILL').step_no}, DRL-HSS-6.6) is not solid "
        "carbide (twist drill, HSS / HSS-E), so do not skip this spot drilling."
    )


def test_the_spot_drill_note_follows_the_edits():
    doc = run([HOLE], [SPOT])  # no drill in the shop: the drill step has no tool
    drill = step(doc, "DRILL")
    skip_if = (
        "Skip this spot drilling only if a solid carbide drill is used and it is not needed to "
        "chamfer the hole edge."
    )
    assert step(doc, "SPOT_DRILL").hint == (
        f"This hole's drill (step {drill.step_no}) has no tool yet. {skip_if}"
    )
    tool = ToolChoice(tool_code="DRL-HM", name="DRL-HM", tool_type="DRILL_SOLID_CARBIDE",
                      origin="generic_standard", suitability="unrated")  # fmt: skip
    edit = ChangeToolEdit(op="change_tool", step=drill.step_key, tool_code="DRL-HM")
    d = apply_tool(doc, edit, ToolCheck(tool, None, "ready", None, [], NOW))
    assert "DRL-HM) is solid carbide" in step(d, "SPOT_DRILL").hint
    d = apply_move(d, MoveEdit(op="move", step=drill.step_key, before=d.steps[0].step_key))
    assert step(d, "SPOT_DRILL").hint.startswith(
        f"This hole's drill (step {step(d, 'DRILL').step_no},"
    )
    d = apply_delete(d, DeleteEdit(op="delete", step=drill.step_key), NOW, None)
    assert step(d, "SPOT_DRILL").hint == (
        f"This hole's drilling step is deleted from the plan. {skip_if}"
    )


def test_spot_drill_hint_with_no_drilling_step():
    assert spot_drill_hint(None, False).startswith("This plan has no drilling step for this hole.")


# ── the countersink's note ───────────────────────────────────────────────────
TAPPED = feat("THREADED_HOLE", thread_designation="M8", depth=16, through=False)


def test_the_countersink_note_says_the_spot_drilling_step_must_then_be_kept():
    doc = run([TAPPED], [])
    spot, csk = step(doc, "SPOT_DRILL"), step(doc, "COUNTERSINK")
    assert csk.note == "90° chamfer to the thread's major diameter."
    assert csk.hint == (
        f"The spot drill (step {spot.step_no}) can do this chamfer instead, but then step "
        f"{spot.step_no} must be kept."
    )
    d = apply_delete(doc, DeleteEdit(op="delete", step=spot.step_key), NOW, None)
    assert step(d, "COUNTERSINK").hint == (
        "The spot drilling step for this hole is deleted from the plan, so the spot drill cannot "
        "do this chamfer."
    )


def test_a_countersink_with_no_spot_drilling_step_in_its_method():
    doc = run([feat("THREADED_HOLE", thread_designation="M30", depth=40, through=True)], [])
    assert not any(s.operation == "SPOT_DRILL" for s in doc.steps)  # THR-020
    assert (
        step(doc, "COUNTERSINK").hint
        == countersink_hint(None, False)
        == (
            "A spot drill could also do this chamfer, but this plan has no spot drilling step for "
            "this hole."
        )
    )


@pytest.mark.parametrize("operation", ["SPOT_DRILL", "COUNTERSINK"])
def test_the_completed_notes_are_review_free_advice(operation):
    """A hint is a note, never a review item."""
    doc = run([TAPPED], [])
    hint = step(doc, operation).hint
    assert hint and hint not in [i.text for i in review_items(doc, 1)]
