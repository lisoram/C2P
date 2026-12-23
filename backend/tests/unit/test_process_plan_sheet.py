"""
Module 4, Phase E: the process sheet PDF (sheet.py) on hand-made plans, read back with
pypdfium2: the header, columns and "use together with the original drawing" on every page,
the review items and their references, needs-review rows, deleted steps, names outside
Western European, no review items, and the same bytes for the same plan.
"""

import re
import uuid
from datetime import UTC, datetime

import pypdfium2 as pdfium

from app.schemas.process_plan import (
    AcknowledgedItem,
    Approval,
    DeletedStep,
    ProcessPlanOut,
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
    assert flat(f"{gone.step_key} {gone.operation_name}") in flat(text)
    assert flat("deleted by ravi, 23 Dec 2026 14:00 IST") in flat(text)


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
