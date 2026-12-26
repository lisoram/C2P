"""
Module 4, Phase E "done when" (spec §6): one turned and one milled drawing run end to end,
through the API on the migrated + seeded test database: plan -> read (feature labels) -> tool
choices -> edit -> approve (every review item acknowledged) -> process sheet PDF, read back
with pypdfium2. Plus: the PDF only for approved versions, the same bytes on every download
(also after a new version and an availability change), and the newer-draft notice (P7).

The part models are the team's confirmed ones, exported read-only from the dev database on
23 Dec 2026 (tests/fixtures/process_plan): the bush 2.jpeg v3 (turned) and the mounting block
C2P_TEST_001 v1 (milled). The shop is a test copy of the seed's DEMO-BLR-01 (tools, 2 VMCs,
2 lathes). Skipped when Postgres cannot be reached (see tests/conftest.py).
"""

import json
import re
import uuid
from pathlib import Path

import pypdfium2 as pdfium
import pytest

from app.schemas.process_plan import PlanStep
from app.services.process_plan.sheet import ORIGINAL_DRAWING, when
from app.services.process_plan.wording import TOOL_CHOICE_NOTES, short_tool_name, shown_note
from tests.logins import act_as
from tests.integration.test_process_plan_versions_db import client  # noqa: F401 (fixture)
from tests.unit.test_process_plan_wording import readable

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "process_plan"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def _insert_drawing(db, data: dict) -> uuid.UUID:
    drawing_id, extraction_id, verification_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    db.execute(
        "INSERT INTO drawings (id, file_name, file_type, mongo_file_id, status, created_at) "
        "VALUES (%s, %s, %s, 'test', 'verified', now())",
        (drawing_id, data["file_name"], data["file_type"]),
    )
    db.execute(
        "INSERT INTO extractions (id, drawing_id, raw_json, checks_json, extracted_at) "
        "VALUES (%s, %s, '{}', '{}', now())",
        (extraction_id, drawing_id),
    )
    db.execute(
        "INSERT INTO verifications (id, drawing_id, extraction_id, verified_json, status, "
        "confirmed_version, verified_at, created_at, updated_at) "
        "VALUES (%s, %s, %s, '{}', 'confirmed', 1, now(), now(), now())",
        (verification_id, drawing_id, extraction_id),
    )
    db.execute(
        "INSERT INTO verification_versions (id, verification_id, version, verified_json, "
        "verified_at) VALUES (gen_random_uuid(), %s, 1, '{}', now())",
        (verification_id,),
    )
    _part_model(db, drawing_id, verification_id, data, data["part_model_version"], "confirmed")
    return drawing_id


def _part_model(db, drawing_id, verification_id, data, version, status):
    if verification_id is None:
        verification_id = db.execute(
            "SELECT id FROM verifications WHERE drawing_id = %s", (drawing_id,)
        ).fetchone()[0]
    confirmed = status == "confirmed"
    db.execute(
        "INSERT INTO part_models (id, drawing_id, verification_id, verification_version, "
        "version, features_json, stock_json, status, generated_by, created_at, updated_at, "
        "confirmed_at) VALUES (gen_random_uuid(), %s, %s, 1, %s, %s, %s, %s, 'gemini', now(), "
        "now(), CASE WHEN %s THEN now() END)",
        (drawing_id, verification_id, version, json.dumps(data["features"]),
         json.dumps(data["stock"]), status, confirmed),
    )  # fmt: skip


def _remove(db, drawing_id):
    with db.transaction():
        db.execute("ALTER TABLE process_plans DISABLE TRIGGER process_plans_final_is_final")
        db.execute("DELETE FROM drawings WHERE id = %s", (drawing_id,))
        db.execute("ALTER TABLE process_plans ENABLE TRIGGER process_plans_final_is_final")


@pytest.fixture
def demo_shop(db, shop):
    """The test shop with DEMO-BLR-01's tools and machines (counts as in the seed)."""
    db.execute(
        "INSERT INTO shop_tool_inventory (shop_code, tool_code, qty_owned, qty_available, "
        "unavailable_reason) SELECT %s, tool_code, qty_owned, qty_available, unavailable_reason "
        "FROM shop_tool_inventory WHERE shop_code = 'DEMO-BLR-01'",
        (shop,),
    )
    db.execute(
        "INSERT INTO shop_machines (shop_code, machine_code, qty_owned, qty_available, "
        "unavailable_reason) SELECT %s, machine_code, qty_owned, qty_available, "
        "unavailable_reason FROM shop_machines WHERE shop_code = 'DEMO-BLR-01'",
        (shop,),
    )
    return shop


@pytest.fixture
def bush(db):
    drawing_id = _insert_drawing(db, _fixture("bush_2jpeg_v3"))
    yield drawing_id
    _remove(db, drawing_id)


@pytest.fixture
def block(db):
    drawing_id = _insert_drawing(db, _fixture("mounting_block_v1"))
    yield drawing_id
    _remove(db, drawing_id)


def url(drawing_id, tail=""):
    return f"/api/v1/drawings/{drawing_id}/process-plan{tail}"


def _ok(r, code=200) -> dict:
    assert r.status_code == code, r.text
    return r.json()


def _approve(client, drawing_id, plan, by="asha") -> dict:  # noqa: F811
    act_as(by)
    return _ok(client.post(url(drawing_id, "/approve"), json={
        "version": plan["version"], "expected_revision": plan["revision"],
        "acknowledged": [i["id"] for i in plan["review_items"]],
    }))  # fmt: skip


def _edit(client, drawing_id, plan, *edits, by="asha") -> dict:  # noqa: F811
    act_as(by)
    return _ok(client.patch(url(drawing_id), json={
        "version": plan["version"], "expected_revision": plan["revision"],
        "edits": list(edits),
    }))  # fmt: skip


def _pdf(client, drawing_id, version) -> bytes:  # noqa: F811
    r = client.get(url(drawing_id, f"/versions/{version}/pdf"))
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF-")
    return r.content


def pdf_text(data: bytes) -> tuple[str, int]:
    doc = pdfium.PdfDocument(data)
    try:
        pages = [doc[i].get_textpage().get_text_range() for i in range(len(doc))]
    finally:
        doc.close()
    return "\n".join(pages), len(pages)


def _flat(text: str) -> str:
    """Wrapped cells break lines anywhere a space was: compare without whitespace."""
    return re.sub(r"\s+", "", text)


def _check_sheet(data: bytes, plan: dict, file_name: str) -> str:
    text, pages = pdf_text(data)
    flat = _flat(text)
    doc, approval = plan["plan"], plan["approval"]
    assert "PROCESS SHEET" in text
    assert _flat(f"Drawing {file_name}") in flat
    assert _flat(f"Plan v{plan['version']}") in flat
    assert _flat(f"Part model v{plan['part_model_version']}") in flat
    from datetime import datetime

    approved = when(datetime.fromisoformat(approval["approved_at"]))
    assert _flat(f"Approved by {approval['approved_by']} on {approved}") in flat
    assert text.count(ORIGINAL_DRAWING) == pages  # on every page
    assert _flat(f"Page 1 of {pages}") in flat
    for heading in ("Step", "Setup", "Operation", "Feature", "Tool", "Tolerance to check",
                    "Status", "Notes"):  # fmt: skip
        assert heading in text
    for step in doc["steps"]:
        assert _flat(step["operation_name"]) in flat
        for tool in (step["tool"], step["partner"]):  # the code, and its short name under it
            if tool:
                assert _flat(f"{tool['tool_code']} {short_tool_name(tool['name'])}") in flat
                assert "holes)" not in short_tool_name(tool["name"])
        if step["tolerance"]:
            assert _flat(step["tolerance"]) in flat
        note = PlanStep.model_validate(step)
        if step["tool"] and step["note"] in TOOL_CHOICE_NOTES:  # a tool is chosen: not shown
            assert shown_note(note) is None and _flat(step["note"]) not in flat
        for words in (shown_note(note), step["hint"]):  # the same wording as on the screen
            if words:
                assert _flat(words) in flat
    for label in plan["feature_labels"].values():
        assert _flat(label) in flat
    assert approval["acknowledged"], "these plans have review items"
    for n, item in enumerate(approval["acknowledged"], 1):
        assert _flat(f"R{n}") in flat and _flat(item["text"]) in flat
        assert readable(item["text"]), item["text"]  # no rule, operation or table codes
    # approved: no "N to check" beside the step numbers; the notes point to the items
    assert not re.search(r"\d+ to check", text)
    assert re.search(r"Review:R\d", flat)  # a step points to its items
    for step in doc["steps"]:
        assert all(readable(w) for w in (step["note"] or "", step["hint"] or ""))
    for banned in ("RPM", "feed", "cost", "machining time", "Generated"):
        assert banned.lower() not in text.lower()
    return text


# ── the two drawings, end to end ─────────────────────────────────────────────
def test_turned_bush_from_plan_to_approved_process_sheet(client, db, bush, demo_shop):  # noqa: F811
    act_as("asha")
    plan = _ok(client.post(url(bush), json={"shop_code": demo_shop}), 201)
    assert plan["status"] == "draft" and plan["version"] == 1
    assert plan["feature_labels"] == {
        "F1": "F1 · outer diameter Ø64",
        "F2": "F2 · outer diameter Ø60",
        "F3": "F3 · bore Ø51",
        "F4": "F4 · outer diameter Ø55",
        "F5": "F5 · chamfer 0.5 x 45°",
        "F6": "F6 · chamfer 4.5 x 30°",
    }
    assert plan["newer_draft_part_model"] is None
    assert [s["kind"] for s in plan["plan"]["setups"]] == ["turning", "turning"]  # C1
    # the PDF is refused for a draft
    r = client.get(url(bush, "/versions/1/pdf"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "PLAN_NOT_APPROVED"

    # tool choices for the F5 chamfer in a turning setup: the types that fit it (COUNTERSINK's
    # machine kind is both), never the chamfer mill; the plan's pick first
    step = next(s for s in plan["plan"]["steps"] if s["step_key"] == "F5.1")
    opts = _ok(client.get(url(bush, "/versions/1/steps/F5.1/tool-options")))
    assert opts["tool_types"] == ["TURN_INSERT_POS", "TURN_INSERT_NEG", "COUNTERSINK"]
    assert opts["options"] and opts["options"][0]["tool"]["tool_code"] == step["tool"]["tool_code"]
    assert opts["options"][0]["partner"]["tool_code"] == step["partner"]["tool_code"]
    assert not any(o["tool"]["tool_type"] == "CHAMFER_MILL" for o in opts["options"])

    # move the F6 chamfer before the F5 chamfer, then approve
    plan = _edit(client, bush, plan, {"op": "move", "step": "F6.1", "before": "F5.1"})
    keys = [s["step_key"] for s in plan["plan"]["steps"]]
    assert keys.index("F6.1") == keys.index("F5.1") - 1
    plan = _approve(client, bush, plan)
    assert plan["status"] == "approved"

    data = _pdf(client, bush, 1)
    text = _check_sheet(data, plan, "2.jpeg")
    assert "Assumed to be on an outside edge" in text  # the C1 review, acknowledged
    assert _pdf(client, bush, 1) == data  # every download is the same bytes

    # a change after approval: v2 draft; v1's sheet does not change, v2 has none yet
    v2 = _edit(client, bush, plan, {"op": "delete", "step": "F5.1"})
    assert (v2["version"], v2["status"]) == (2, "draft")
    assert _pdf(client, bush, 1) == data
    assert client.get(url(bush, "/versions/2/pdf")).status_code == 409
    # tool availability changes: the approved sheet keeps the statuses as approved (P8)
    db.execute("DELETE FROM shop_tool_inventory WHERE shop_code = %s", (demo_shop,))
    assert _pdf(client, bush, 1) == data
    # a discarded version has no sheet either
    _ok(
        client.post(url(bush, "/discard"), json={"version": 2, "expected_revision": v2["revision"]})
    )
    r = client.get(url(bush, "/versions/2/pdf"))
    assert r.status_code == 409 and r.json()["error"]["details"]["status"] == "discarded"


def test_milled_block_from_plan_to_approved_process_sheet(client, block, demo_shop):  # noqa: F811
    plan = _ok(client.post(url(block), json={"shop_code": demo_shop}), 201)
    assert plan["feature_labels"] == {
        "F1": "F1 · hole Ø6.6 x4",
        "F2": "F2 · pocket 40 x 20, depth 8",
        "F3": "F3 · M6x1.0-6H tapped hole x2",
        "F4": "F4 · hole Ø10",
        "F5": "F5 · slot width 12, depth 6",
    }
    assert {s["kind"] for s in plan["plan"]["setups"]} == {"milling"}
    # change a tool to the second choice the plan's search offers, on the first step that has one
    for step in plan["plan"]["steps"]:
        opts = _ok(client.get(url(block, f"/versions/1/steps/{step['step_key']}/tool-options")))
        if len(opts["options"]) > 1:
            break
    else:
        pytest.fail("no step with two tool choices")
    choice = opts["options"][1]
    edit = {"op": "change_tool", "step": step["step_key"], "tool_code": choice["tool"]["tool_code"]}
    if choice["partner"]:
        edit["partner_code"] = choice["partner"]["tool_code"]
    plan = _edit(client, block, plan, edit)
    changed = next(s for s in plan["plan"]["steps"] if s["step_key"] == step["step_key"])
    assert changed["tool"]["tool_code"] == choice["tool"]["tool_code"] and changed["edited"]
    plan = _approve(client, block, plan, by="Ravi Kumar")

    data = _pdf(client, block, 1)
    text = _check_sheet(data, plan, "C2P_TEST_001_mounting_block.pdf")
    assert "edited by hand" in text
    hints = [s["hint"] for s in plan["plan"]["steps"] if s["hint"]]
    assert any("only if it is not needed to chamfer the hole edge" in h for h in hints)
    assert any(h.startswith("The spot drill (step ") and "must be kept" in h for h in hints)
    r = client.get(url(block, "/versions/1/pdf"))
    assert r.headers["content-disposition"] == (
        'attachment; filename="process-sheet_C2P_TEST_001_mounting_block_v1.pdf"'
    )


# ── 24 Dec 2026: the move found in testing, through the API ──────────────────
def test_block_roughing_moved_to_the_bottom_face_warns_and_keeps_the_tolerance(
    client,  # noqa: F811
    block,
    demo_shop,
):
    """F2's roughing (pocket, top face) into setup 2 (bottom face), after its finishing step:
    two warnings (order, face), never refused; F2's tolerance stays on finishing (last in the
    method's order), and goes to roughing once finishing is deleted."""
    plan = _ok(client.post(url(block), json={"shop_code": demo_shop}), 201)
    assert [(s["number"], s["label"]) for s in plan["plan"]["setups"]][:2] == [
        (1, "top face"),
        (2, "bottom face"),
    ]
    tol = next(f["tolerance"] for f in plan["plan"]["features"] if f["feature_id"] == "F2")
    assert tol

    def f2(p):
        return [
            (s["step_no"], s["step_key"], s["setup_no"], s["tolerance"])
            for s in p["plan"]["steps"]
            if s["feature_ids"] == ["F2"]
        ]

    assert f2(plan) == [(10, "F2.1", 1, None), (40, "F2.2", 1, tol)]
    plan = _edit(
        client, block, plan, {"op": "move", "step": "F2.1", "after": "F2.2", "setup_no": 2}
    )
    assert f2(plan) == [(30, "F2.2", 1, tol), (40, "F2.1", 2, None)]
    expected = [
        (
            "Step 30 (pocket finishing, F2) now comes before step 40 (pocket / adaptive "
            "roughing, F2), but the method does pocket / adaptive roughing before pocket "
            "finishing."
        ),
        (
            "Step 40 (pocket / adaptive roughing, F2) is now in milling setup 2 (bottom face), "
            "but F2 is on the top face."
        ),
    ]
    assert plan["plan"]["edit_warnings"] == expected
    assert plan["edit_log"][-1]["warnings_raised"] == expected
    edits = [i["text"] for i in plan["review_items"] if i["where"] == "edit"]
    assert edits == expected
    plan = _edit(client, block, plan, {"op": "delete", "step": "F2.2"})
    assert f2(plan) == [(30, "F2.1", 2, tol)]
    plan = _approve(client, block, plan)  # every warning acknowledged: approved
    assert plan["status"] == "approved"


# ── P7: a newer part model that is not confirmed is a notice ─────────────────
def test_a_newer_draft_part_model_is_a_notice_not_a_review_item(client, db, block, demo_shop):  # noqa: F811
    plan = _ok(client.post(url(block), json={"shop_code": demo_shop}), 201)
    data = _fixture("mounting_block_v1")
    _part_model(db, block, None, data, 2, "draft")
    plan = _ok(client.get(url(block)))
    assert plan["newer_draft_part_model"] == {"version": 2, "status": "draft"}
    assert not plan["part_model_outdated"]
    assert not any(i["where"] == "part_model" for i in plan["review_items"])
    # confirmed as v3: the plan is outdated (a review item, Phase D), and no draft is newer
    _part_model(db, block, None, data, 3, "confirmed")
    plan = _ok(client.get(url(block)))
    assert plan["newer_draft_part_model"] is None
    assert plan["part_model_outdated"] and plan["latest_part_model_version"] == 3


def test_tool_options_errors(client, block, demo_shop):  # noqa: F811
    _ok(client.post(url(block), json={"shop_code": demo_shop}), 201)
    r = client.get(url(block, "/versions/1/steps/F9.1/tool-options"))
    assert r.status_code == 404
    r = client.get(url(block, "/versions/7/steps/F1.1/tool-options"))
    assert r.status_code == 404 and r.json()["error"]["code"] == "PLAN_VERSION_NOT_FOUND"
    r = client.get(url(block, "/versions/7/pdf"))
    assert r.status_code == 404
