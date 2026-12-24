"""
Module 4, Phase E: the process sheet PDF (sheet.py) on hand-made plans, read back with
pypdfium2: the header, columns and "use together with the original drawing" on every page,
the review items and their references, needs-review rows, deleted steps, names outside
Western European, no review items, and the same bytes for the same plan.
"""

import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pypdfium2 as pdfium

from app.schemas.process_plan import (
    AcknowledgedItem,
    Approval,
    DeletedStep,
    ProcessPlanOut,
    ToolChoice,
)
from app.services.process_plan.editing import review_items
from app.services.process_plan.sheet import COLUMNS, ORIGINAL_DRAWING, process_sheet_pdf
from tests.unit.test_process_plan_editing import doc

APPROVED = datetime(2026, 12, 23, 8, 30, tzinfo=UTC)  # 14:00 IST


def plan_out(d=None, *, approver="asha", items=None) -> ProcessPlanOut:
    d = d or doc()
    found = review_items(d, None) if items is None else items
    return ProcessPlanOut(
        id=uuid.uuid4(),
        drawing_id=uuid.UUID("00000000-0000-0000-0000-00000000000d"),
        version=2,
        status="approved",
        revision=3,
        part_model_id=d.part_model_id,
        part_model_version=d.part_model_version,
        shop_code=d.shop_code,
        availability_as_of=APPROVED,
        planned_at=APPROVED,
        created_at=APPROVED,
        updated_at=APPROVED,
        plan=d,
        review_items=found,
        approval=Approval(
            approved_by=approver,
            approved_at=APPROVED,
            acknowledged=[
                AcknowledgedItem(**i.model_dump(), acknowledged_at=APPROVED) for i in found
            ],
        ),
        edit_log=[],
        part_model_outdated=False,
        feature_labels={
            "F1": "F1 · outer diameter Ø20",
            "F2": "F2 · M8x1.25 tapped hole x2",
            "F3": "F3 · bore Ø30",
        },
    )


def read(data: bytes) -> list[str]:
    pdf = pdfium.PdfDocument(data)
    try:
        return [pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]
    finally:
        pdf.close()


def flat(text: str) -> str:
    return re.sub(r"\s+", "", text)


def test_the_sheet_has_the_header_columns_items_and_steps():
    plan = plan_out()
    pages = read(process_sheet_pdf(plan, "part.png"))
    text = "\n".join(pages)
    assert len(pages) == 1
    assert "PROCESS SHEET" in text and flat("Drawing part.png") in flat(text)
    assert flat("Plan v2") in flat(text) and flat("Part model v1") in flat(text)
    assert flat("Approved by asha on 23 Dec 2026 14:00 IST") in flat(text)
    assert flat("Tool status as of 23 Dec 2026 14:00 IST") in flat(text)
    assert flat("Material EN8_C40 (ISO P)") in flat(text) and "Shop TEST" in text
    assert ORIGINAL_DRAWING in text
    for c in COLUMNS:
        assert c in text
    # every review item, numbered; a step's notes point to its feature's items
    assert len(plan.approval.acknowledged) == 1  # the plan warning only
    assert flat("R1 Plan Please review the setups.") in flat(text)
    for step in plan.plan.steps:
        assert flat(step.operation_name) in flat(text)
    assert flat("F2 · M8x1.25 tapped hole x2") in flat(text)
    assert flat("Ø20 h6; Ra 0.4 µm") in flat(text)  # the tolerance to check
    assert "optional step" in text  # the spot drill
    assert "Generated" not in text  # no time of printing (same bytes on every download)


def test_needs_review_steps_feature_items_and_deleted_steps():
    d = doc()
    steps = list(d.steps)
    steps[0] = steps[0].model_copy(update={"status": "needs_review", "tool": None})
    d = d.model_copy(update={
        "steps": steps[:-1],
        "deleted_steps": [DeletedStep(step=steps[-1], deleted_at=APPROVED, deleted_by="ravi")],
        "features": [f.model_copy(update={"review_reasons": ["check the bore"]})
                     if f.feature_id == "F3" else f for f in d.features],
    })  # fmt: skip
    plan = plan_out(d)
    text = "\n".join(read(process_sheet_pdf(plan, "part.png")))
    assert flat("NEEDS REVIEW") in flat(text)  # bold; wraps in its cell
    assert flat("R2 F3 · bore Ø30 check the bore") in flat(text)
    gone = steps[-1]
    assert "Removed from the plan" in text
    label = plan.feature_labels[gone.feature_ids[0]]
    assert flat(f"{gone.operation_name} – {label}") in flat(text)
    assert gone.step_key not in text  # no internal step key (wording, W3)
    assert flat("deleted by ravi, 23 Dec 2026 14:00 IST") in flat(text)


def test_review_references_the_completed_note_and_a_substitute_by_name():
    """Wording (23 Dec 2026): a step in the review list by its number and feature; the hint
    after the note; the tool type replaced by its name. 24 Dec 2026: no "N to check" beside the
    step number (the plan is approved); the notes keep "Review: R..."."""
    d = doc()
    steps = list(d.steps)
    tap = next(i for i, x in enumerate(steps) if x.step_key == "F2.3")
    spot = next(i for i, x in enumerate(steps) if x.step_key == "F2.1")
    steps[tap] = steps[tap].model_copy(
        update={
            "tool_warnings": ["TAP-X is owned in shop TEST, but none is free now (waiting)."],
            "tool": ToolChoice(
                tool_code="TAP-X",
                name="TAP-X",
                tool_type="TAP_SPIRAL_POINT",
                origin="generic_standard",
                suitability="unrated",
                substitute_for="TAP_SPIRAL_FLUTE",
                substitute_name="Machine tap, spiral flute",
            ),
        }
    )
    steps[spot] = steps[spot].model_copy(update={"hint": "This hole's drill is solid carbide."})
    d = d.model_copy(update={
        "steps": steps,
        "features": [f.model_copy(update={"review_reasons": ["Check the thread."]})
                     if f.feature_id == "F2" else f for f in d.features],
    })  # fmt: skip
    text = flat("\n".join(read(process_sheet_pdf(plan_out(d), "part.png"))))
    no = steps[tap].step_no
    assert flat(f"R3 Step {no} · F2 · M8x1.25 tapped hole x2 TAP-X is owned") in text
    assert not re.search(r"\d+ to check", text)
    assert flat("Review: R2, R3") in text  # the tap: its feature's item and its own
    assert flat("Review: R2") in text
    assert flat("(in place of a machine tap, spiral flute)") in text
    assert flat("This hole's drill is solid carbide.") in text
    assert "TAP_SPIRAL_FLUTE" not in text


def test_a_long_plan_repeats_the_header_and_columns_on_every_page():
    d = doc()
    many = [s.model_copy(update={"step_no": 10 * (i + 1), "note": "a note " * 12})
            for i in range(80) for s in d.steps[:1]]  # fmt: skip
    pages = read(process_sheet_pdf(plan_out(d.model_copy(update={"steps": many})), "part.png"))
    assert len(pages) > 2
    for n, page in enumerate(pages, 1):
        assert "PROCESS SHEET" in page
        assert flat(f"Page {n} of {len(pages)}") in flat(page)
        assert "Tolerance to check" in page  # the column row
        assert ORIGINAL_DRAWING in page
    assert flat("800") in flat(pages[-1])  # the last step


def test_names_outside_western_european_print():
    name = "Łukasz Żółć Ωμέγα Ковальчук"
    text = "\n".join(read(process_sheet_pdf(plan_out(approver=name), "чертёж.png")))
    assert name in text and "чертёж.png" in text


def test_a_plan_with_no_review_items_says_so():
    text = "\n".join(read(process_sheet_pdf(plan_out(items=[]), "part.png")))
    assert "None: the plan had no warnings or review items." in text


def test_the_same_plan_gives_the_same_bytes():
    plan = plan_out()
    assert process_sheet_pdf(plan, "part.png") == process_sheet_pdf(plan, "part.png")


def test_each_tool_has_its_short_name_and_the_choose_note_goes_once_a_tool_is_chosen():
    """24 Dec 2026: under each tool code its catalogue name without a hole-type remark; the
    "HSS or carbide" note is not shown on a step with a tool (it is kept in the saved plan)."""
    d = doc()
    steps = list(d.steps)
    drill = next(i for i, x in enumerate(steps) if x.step_key == "F2.2")
    tap = next(i for i, x in enumerate(steps) if x.step_key == "F2.3")
    spot = next(i for i, x in enumerate(steps) if x.step_key == "F2.1")
    note = "HSS or carbide: choose by what suits the material and what is in stock."

    def tool(code, name, kind):
        return ToolChoice(tool_code=code, name=name, tool_type=kind, origin="generic_standard",
                          suitability="first_choice")  # fmt: skip

    steps[drill] = steps[drill].model_copy(update={
        "note": note, "tool": tool("DRL-HM-5XD-06.80", "Solid carbide drill Ø6.8 5xD",
                                   "DRILL_SOLID_CARBIDE"),
    })  # fmt: skip
    steps[tap] = steps[tap].model_copy(
        update={
            "tool": tool("TAP-SF-M8", "Spiral flute tap M8 6H (blind holes)", "TAP_SPIRAL_FLUTE")
        }
    )
    steps[spot] = steps[spot].model_copy(update={"note": note, "tool": None})  # no tool: shown
    d = d.model_copy(update={"steps": steps})
    text = flat("\n".join(read(process_sheet_pdf(plan_out(d), "part.png"))))
    assert flat("DRL-HM-5XD-06.80 Solid carbide drill Ø6.8 5xD") in text
    assert flat("TAP-SF-M8 Spiral flute tap M8 6H") in text and "blind holes" not in text
    assert text.count(flat(note)) == 1  # on the step with no tool only
    assert d.steps[drill].note == note  # the saved plan keeps it


def test_the_short_name_and_the_shown_note_are_the_same_on_the_screen():
    from app.services.process_plan.wording import HOLE_REMARK, TOOL_CHOICE_NOTES, short_tool_name

    tsx = (Path(__file__).resolve().parents[3] / "frontend" / "components" / "process-plan"
           / "parts.tsx").read_text(encoding="utf-8")  # fmt: skip
    assert f"/{HOLE_REMARK}/g" in tsx
    assert all(f'"{n}"' in tsx for n in TOOL_CHOICE_NOTES)
    table = (Path(__file__).resolve().parents[3] / "frontend" / "components" / "process-plan"
             / "StepTable.tsx").read_text(encoding="utf-8")  # fmt: skip
    assert "shortToolName(s.tool.name)" in table and "shownNote(s)" in table
    assert 'flagged && plan.status !== "approved"' in table  # no "N to check" once approved
    assert short_tool_name("Spiral point tap M6 6H (through holes)") == "Spiral point tap M6 6H"
    assert short_tool_name("Carbide end mill 3-flute for aluminium Ø12 (polished)") == (
        "Carbide end mill 3-flute for aluminium Ø12 (polished)"
    )


def test_an_item_of_several_features_is_named_by_each_and_referred_to_from_their_steps():
    """B4: "features:F1,F2" is one item; every step of F1 and F2 refers to it. An item saved
    before (one feature) keeps its reference."""
    d = doc()
    d = d.model_copy(update={"features": [
        f.model_copy(update={"review_reasons": ["Same check."] if f.feature_id != "F3" else
                             ["check the bore"]}) for f in d.features
    ]})  # fmt: skip
    plan = plan_out(d)
    assert [a.where for a in plan.approval.acknowledged] == ["plan", "features:F1,F2", "feature:F3"]
    text = flat("\n".join(read(process_sheet_pdf(plan, "part.png"))))
    assert flat("R2 F1 · outer diameter Ø20, F2 · M8x1.25 tapped hole x2 Same check.") in text
    assert text.count(flat("Review: R2")) == sum(1 for s in d.steps if s.feature_ids[0] != "F3")
    assert flat("R3 F3 · bore Ø30 check the bore") in text
