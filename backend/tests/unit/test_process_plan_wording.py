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
from app.services.process_plan.operations import feature_operations, part_operations
from app.services.process_plan.rulebook import Rule, RuleBook
from app.services.process_plan.sequencing import sequence_plan
from app.services.process_plan.sheet import _p
from app.services.process_plan.tooling import match_tools
from app.services.process_plan.wording import (
    NOTES,
    TOOL_TYPE_WORDS,
    _changes,
    _op,
    _step,
    compose,
    countersink_hint,
    plain_note,
    ref_text,
    spot_drill_hint,
    tool_words,
)
from tests.process_plan_seed import (
    SEED,
    feat,
    seed_book,
    seed_iso_group_names,
    seed_materials,
    seed_operation_types,
    seed_rules,
    seed_steps,
    seed_threads,
    seed_tool_type_names,
)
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


# a thread whose size is not known: UNJ is not read (B1 reads UNC / UNF / UNEF / UN / UNS)
INCH = feat("THREADED_HOLE", thread_designation="3/8-16 UNJC-3B", depth=15, through=False)
INCH_ITEM = (
    "Thread 3/8-16 UNJC-3B is not in the metric thread table and was not read as an inch thread, "
    "so its size is not known and spot "
    "drilling, drilling (machining centre) and tapping (cutting tap) are planned. If its "
    "diameter is Ø25 or more, use indexable drilling with an indexable insert drill (U-drill) "
    "instead of spot drilling and drilling (machining centre) and use thread milling with a "
    "solid carbide thread mill instead of tapping (cutting tap). Choose the sizes and tools by "
    "hand. No size, so no tool, for: spot drilling, drilling (machining centre), countersinking "
    "and tapping (cutting tap)."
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


# ── 24 Dec 2026: what is planned without a fact, and what would change ──────
def reasons(f, material=EN8, book=BOOK):
    return feature_operations(f, book, material).review_reasons


def test_every_preferred_tool_type_reads_in_a_sentence():
    """A tool type whose name has a comma outside brackets ("Machine tap, spiral flute") has
    its words in TOOL_TYPE_WORDS; the others are said as named."""
    with open(SEED / "19_rule_operations.csv", encoding="utf-8", newline="") as f:
        used = {r["preferred_tool_type"] for r in csv.DictReader(f) if r["preferred_tool_type"]}
    names = seed_tool_type_names()
    commas = {t for t in used if "," in re.sub(r"\([^)]*\)", "", names[t])}
    assert commas <= set(TOOL_TYPE_WORDS)
    assert set(TOOL_TYPE_WORDS) <= set(names)


def test_a_method_with_the_same_steps_is_not_named():
    """Blind would pick a method with the same steps as the one used: only "through" is said."""
    text = reasons(feat("THREADED_HOLE", thread_designation="M6x1.0-6H"))[0]
    assert "blind, " not in text and "If the tapped hole is through" in text


def test_when_no_method_would_change_the_steps_it_says_so():
    rules = [r for r in seed_rules() if r.rule_id not in ("THR-040",)]
    steps = [s for s in seed_steps() if s.rule_id != "THR-040"]
    book = RuleBook(rules, steps, seed_operation_types(), seed_threads())
    f = feat("THREADED_HOLE", thread_designation="M6x1.0-6H")
    assert reasons(f, book=book) == [
        (
            "Whether the tapped hole is through or blind is not known. Knowing it would not change "
            "the method's steps. Check the drawing."
        )
    ]


def test_a_method_used_without_the_fact_says_what_it_assumes():
    """HOLE-020 holds with no depth (at most 5 x D; Ø10: 50 mm): the plan assumes it."""
    assert reasons(feat("HOLE", diameter=10, it_grade=7)) == [
        (
            "Hole depth is not known, so the plan assumes the hole is at most 50 mm deep. Check the "
            "drawing."
        )
    ]


def test_with_no_method_used_the_methods_are_listed_as_before():
    rules = [Rule("T-1", "THREADED_HOLE", 1, {"through": True}, "Through only")]
    book = RuleBook(rules, [], seed_operation_types(), seed_threads())
    text = reasons(feat("THREADED_HOLE", thread_designation="M6x1.0-6H"), book=book)
    assert (
        "Whether the tapped hole is through or blind is not known. Check the drawing. Method not "
        "used because of this: “Through only”."
    ) in text


def test_a_method_never_reached_is_not_named_and_ranges_read_as_one():
    """ID-010 has the same condition on the diameter as ID-005 before it: never reached."""
    assert reasons(feat("ID_BORE", depth=20, it_grade=7)) == [
        (
            "Bore diameter is not known, so ID rough boring (turning) and ID finish boring (turning) "
            "are planned. If its diameter is under Ø13, add centre drilling with an NC spot drill and "
            "use reaming with a machine reamer instead of ID rough boring (turning) and ID finish "
            "boring (turning). Check the drawing."
        )
    ]
    # no diameter: cases on depth and diameter, in the method's order, "Otherwise" after the first
    assert reasons(feat("HOLE", it_grade=12, depth=10))[0].split("\n") == [
        (
            "Hole diameter is not known, so manual process-engineer review is planned. Check the "
            "drawing."
        ),
        "Deeper than 12 × the diameter: use gun drilling (normally outsourced) instead.",
        (
            "Otherwise, deeper than 5 × the diameter, up to Ø20: use spot drilling with an NC spot "
            "drill, drilling (machining centre) with a solid carbide drill and deep-hole drilling "
            "with a solid carbide deep-hole drill (>5xD) instead."
        ),
        (
            "Otherwise, up to Ø20: use spot drilling with an NC spot drill and drilling (machining "
            "centre) instead."
        ),
        (
            "Otherwise, over Ø20, up to Ø40: use indexable drilling with an indexable insert drill "
            "(U-drill) instead."
        ),
        (
            "Otherwise, over Ø40: use helical / circular interpolation with a square end mill "
            "instead."
        ),
    ]


def test_material_groups_with_the_same_change_are_one_condition():
    text = reasons(feat("OD_CYLINDER", diameter=20, length=30), None)[0]
    assert text == (
        "The material group is not known, so OD rough turning and OD finish turning are planned. "
        "If the material is in group H (hardened materials), leave out OD rough turning and use a "
        "CBN-tipped turning insert for OD finish turning. Check the material."
    )
    assert seed_iso_group_names()["H"] == "Hardened materials"


def test_the_new_texts_are_readable_for_every_feature_type_without_a_material():
    for ftype in FEATURE_TYPES:
        for text in reasons(feat(ftype), None):
            assert readable(text), text


def test_every_change_named_is_in_the_tooling_data_and_none_is_left_out():
    """Every pair of methods for one feature type in the seed: each step of the other method
    that the used one lacks (operation or tool type) is named in the change, each step of the
    used one that the other lacks is named as planned or replaced, and no operation is named
    that neither method has."""
    names = {}
    for ftype in FEATURE_TYPES:
        rules = BOOK.rules_for(ftype)
        for u in rules:
            for a in rules:
                if u is a:
                    continue
                us, os_ = BOOK.steps_for(u.rule_id), BOOK.steps_for(a.rule_id)
                clauses, planned = _changes(BOOK, us, os_)
                said = " | ".join(w for _, w, _ in clauses)
                was = " | ".join([*(x for _, _, x in clauses), *planned.values()])
                pu = [(s.operation, s.preferred_tool_type) for s in us]
                po = [(s.operation, s.preferred_tool_type) for s in os_]
                if pu == po:
                    assert clauses == [], (u.rule_id, a.rule_id)
                    continue
                for s in os_:
                    if (s.operation, s.preferred_tool_type) in pu:
                        continue
                    t = s.preferred_tool_type
                    assert (
                        _step(BOOK, s) in said
                        or (t and tool_words(BOOK, t) in said)
                        or (t is None and _op(BOOK, s) in said)
                    ), (u.rule_id, a.rule_id, s.operation)
                for s in us:
                    if (s.operation, s.preferred_tool_type) in po:
                        continue
                    t = s.preferred_tool_type
                    assert _op(BOOK, s) in was or (t and tool_words(BOOK, t) in was), (
                        u.rule_id,
                        a.rule_id,
                        s.operation,
                    )
                mine = {_op(BOOK, s) for s in (*us, *os_)}
                for s in (x for r in rules for x in BOOK.steps_for(r.rule_id)):
                    name = _op(BOOK, s)
                    names[name] = True
                    if name not in mine and name in f"{said} | {was}":
                        # one name inside another ("drilling" in "deep-hole drilling") is fine
                        assert any(name in m for m in mine), (u.rule_id, a.rule_id, name)
    assert names  # the check ran


def test_an_item_with_cases_is_one_line_each_on_the_screen_and_in_the_pdf():
    """An item keeps its line breaks: the screen shows them (whitespace-pre-line), the PDF
    puts each line on its own (<br/>). A step's effect goes on the first line; cases last."""
    from reportlab.lib.styles import getSampleStyleSheet

    text = reasons(feat("HOLE", diameter=6.6, through=True))[0]
    assert text.count("\n") == 2
    assert _p(text, getSampleStyleSheet()["Normal"]).text.count("<br/>") == 2
    found = [ReviewFinding(fact="depth", text="Head. Check the drawing.\nDeeper than 1 mm: use X.")]
    drill = run([feat("HOLE", diameter=6.6, through=True)], []).steps[1]
    drill = drill.model_copy(
        update={
            "findings": [ReviewFinding(fact="depth", text="x", effect="No size, so no tool, for")]
        }
    )
    assert compose(found, [drill]) == [
        (
            "Head. Check the drawing. No size, so no tool, for: drilling (machining centre).\n"
            "Deeper than 1 mm: use X."
        )
    ]


def test_the_screen_keeps_the_line_breaks():
    for name in ("ReviewPanel.tsx", "ApproveDialog.tsx"):
        tsx = (SEED.parents[2] / "frontend" / "components" / "process-plan" / name).read_text(
            encoding="utf-8"
        )
        assert "whitespace-pre-line" in tsx, name
