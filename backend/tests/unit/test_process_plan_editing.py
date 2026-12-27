"""
Module 4, Phase D: the saved plan document, edits, risky-edit warnings, tolerance placement,
review items (editing.py) and the check of a hand-picked tool, on hand-made plans and a small
in-memory shop (no database).
"""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.core.errors import AppError
from app.schemas.part_model import Feature, FeatureFinish, FeatureTolerance, PartFeatures
from app.schemas.process_plan import (
    ChangeToolEdit,
    DeleteEdit,
    FeatureOperations,
    MoveEdit,
    OperationsResult,
    PlannedOperation,
    PlanStep,
    RuleInputs,
    Setup,
    ToolChoice,
)
from app.services.process_plan.editing import (
    apply_delete,
    apply_move,
    apply_tool,
    build_document,
    check_tool,
    edit_risks,
    group_feature_reasons,
    group_fids,
    item,
    places_of,
    review_items,
    settle,
    tolerance_text,
)
from app.services.process_plan.inputs import feature_inputs
from app.services.process_plan.operations import part_operations
from app.services.process_plan.sequencing import sequence_plan
from app.services.process_plan.tooling import ToolQuery
from app.services.process_plan.wording import LIGHT_CUTS_NOTE
from tests.process_plan_seed import feat, seed_book, seed_materials
from tests.unit.test_process_plan_tooling import FakeShop, T, _matches

NOW = datetime(2026, 12, 22, 10, 0, tzinfo=UTC)
PM_ID = "00000000-0000-0000-0000-000000000001"


# ── a hand-made plan: turning, milling and outsourced setups ─────────────────
def op(fid, seq, operation, kind, setup, no, *, optional=False, outsourced=False, review=None):
    return PlannedOperation(
        feature_ids=[fid],
        order_in_feature=seq,
        operation=operation,
        operation_name=operation.replace("_", " ").lower(),
        machine_kind=kind,
        outsourced_by_default=outsourced,
        optional=optional,
        size_rule="D",
        status="outsource" if outsourced else "ready",
        review_reason=review,
        step_no=no,
        setup_no=setup,
    )


def fo(fid, ftype, ops, reasons=()):
    return FeatureOperations(
        feature_id=fid,
        feature_type=ftype,
        quantity=1,
        rule_id="R",
        needs_review=bool(reasons),
        review_reasons=list(reasons),
        inputs=RuleInputs(it_grade=12),
        operations=ops,
    )


SETUPS = [
    Setup(number=1, kind="turning", label="left end (as drawn)", feature_ids=["F1"],
          needs_review=False, review_reasons=[]),
    Setup(number=2, kind="milling", label="top face", feature_ids=["F2"],
          needs_review=False, review_reasons=[]),
    Setup(number=3, kind="external", label="outsourced", feature_ids=["F3", "F1"],
          needs_review=False, review_reasons=[]),
]  # fmt: skip


def result(features=None):
    return OperationsResult(
        part_model_id=PM_ID,
        part_model_version=1,
        shop_code="TEST",
        warnings=["Please review the setups."],
        setups=SETUPS,
        material_code="EN8_C40",
        iso_group="P",
        features=features
        or [
            fo("F1", "OD_CYLINDER", [
                op("F1", 1, "TURN_OD_ROUGH", "turning", 1, 10),
                op("F1", 2, "TURN_OD_FINISH", "turning", 1, 20),
                op("F1", 3, "GRIND_OD", "external", 3, 70, outsourced=True),
            ]),
            fo("F2", "THREADED_HOLE", [
                op("F2", 1, "SPOT_DRILL", "both", 2, 30, optional=True),
                op("F2", 2, "DRILL", "milling", 2, 40),
                op("F2", 3, "TAP", "both", 2, 50),
            ]),
            fo("F3", "ID_BORE", [op("F3", 1, "HONE", "external", 3, 60, outsourced=True)]),
        ],
    )  # fmt: skip


TOL = {"F1": "Ø20 h6; Ra 0.4 µm", "F2": "6H", "F3": "H7"}


def doc():
    return build_document(result(), TOL)


def keys(d):
    return [(s.step_no, s.step_key) for s in d.steps]


def tolerances(d):
    return {s.step_key: s.tolerance for s in d.steps if s.tolerance}


def warnings(d, generated=None):
    return list(edit_risks(d, generated or doc()).values())


# ── the document ─────────────────────────────────────────────────────────────
def test_the_document_is_one_list_in_plan_order_with_stable_keys():
    d = doc()
    assert keys(d) == [
        (10, "F1.1"), (20, "F1.2"), (30, "F2.1"), (40, "F2.2"), (50, "F2.3"), (60, "F3.1"),
        (70, "F1.3"),
    ]  # fmt: skip
    assert (d.part_model_version, d.shop_code, d.iso_group) == (1, "TEST", "P")
    assert d.deleted_steps == [] and d.edit_warnings == []
    assert [s.feature_ids for s in d.setups] == [["F1"], ["F2"], ["F3", "F1"]]


def test_tolerance_is_on_the_last_in_house_step_else_the_last_step():
    """Change 2: F3 has only an outsourced step, so its tolerance is on that step."""
    assert tolerances(doc()) == {"F1.2": "Ø20 h6; Ra 0.4 µm", "F2.3": "6H", "F3.1": "H7"}


def test_tolerance_follows_the_steps_after_edits_and_is_never_lost():
    d = apply_delete(doc(), DeleteEdit(op="delete", step="F1.2"), NOW, "asha")
    assert tolerances(d)["F1.1"] == "Ø20 h6; Ra 0.4 µm"
    d = apply_delete(d, DeleteEdit(op="delete", step="F1.1"), NOW, "asha")
    assert tolerances(d)["F1.3"] == "Ø20 h6; Ra 0.4 µm"  # only the outsourced step left
    d = apply_move(d, MoveEdit(op="move", step="F2.3", before="F2.2"))
    assert tolerances(d)["F2.3"] == "6H"  # still last in the method's order (24 Dec 2026)
    assert "F2.2" not in tolerances(d)
    d = apply_delete(d, DeleteEdit(op="delete", step="F3.1"), NOW, "asha")
    assert "F3.1" not in tolerances(d)
    assert next(f for f in d.features if f.feature_id == "F3").tolerance == "H7"
    assert "Every step of F3 is deleted, so its tolerance to check (H7) is on no step." in warnings(
        d
    )
    assert all(x.step.tolerance is None for x in d.deleted_steps)


def test_tolerance_text_from_the_drawing():
    f = feat(
        "HOLE", diameter=10, it_grade=7, flatness=0.02, position_tol=0.1,
        tolerances=[FeatureTolerance(text="Ø10 H7"), FeatureTolerance(fit_code="H7"),
                    FeatureTolerance(tol_type="plus_minus", upper_mm=0.1, lower_mm=-0.05)],
        finishes=[FeatureFinish(parameter="Ra", value=1.6, unit="um")],
    )  # fmt: skip
    assert tolerance_text(f) == (
        "Ø10 H7; H7; +0.1/-0.05 mm; Ra 1.6 µm; flatness 0.02 mm; position 0.1 mm"
    )
    assert tolerance_text(feat("HOLE", diameter=10, it_grade=8, ra=3.2, floor_ra=1.6)) == (
        "IT8; Ra 3.2 µm; floor Ra 1.6 µm"
    )
    assert tolerance_text(feat("THREADED_HOLE", thread_designation="M8", thread_class="6H")) == (
        "thread class 6H"
    )
    assert tolerance_text(feat("HOLE", diameter=10)) is None


# ── moves ────────────────────────────────────────────────────────────────────
def test_tapping_before_drilling_warns_and_is_kept():
    d = apply_move(doc(), MoveEdit(op="move", step="F2.3", before="F2.2"))
    assert keys(d)[2:5] == [(30, "F2.1"), (40, "F2.3"), (50, "F2.2")]
    assert next(s for s in d.steps if s.step_key == "F2.3").edited
    assert warnings(d) == [
        "Step 40 (tap, F2) now comes before step 50 (drill, F2), but the method does drill before tap."
    ]


def test_a_moved_step_takes_the_setup_of_the_step_it_moves_to():
    d = apply_move(doc(), MoveEdit(op="move", step="F1.1", after="F2.3"))
    moved = next(s for s in d.steps if s.step_key == "F1.1")
    assert (moved.step_no, moved.setup_no) == (50, 2)
    assert set(warnings(d)) == {
        "Step 50 (turn od rough, F1) is a turning step, but is now in milling setup 2 (top face).",
        (
            "Step 10 (turn od finish, F1) now comes before step 50 (turn od rough, F1), but the "
            "method does turn od rough before turn od finish."
        ),
    }
    assert [s.feature_ids for s in d.setups] == [["F1"], ["F2", "F1"], ["F3", "F1"]]


def test_a_milling_setup_before_a_turning_setup_warns():
    d = apply_move(doc(), MoveEdit(op="move", step="F2.2", before="F1.1", setup_no=2))
    assert (
        "Milling setup 2 (top face) now comes before turning setup 1 (left end (as drawn)) at "
        "step 10 (drill, F2). Turning is planned first."
    ) in warnings(d)


def test_outsourced_and_in_house_steps_in_the_wrong_setup_warn():
    d = apply_move(doc(), MoveEdit(op="move", step="F3.1", before="F1.1"))
    assert warnings(d) == [
        "Step 10 (hone, F3) is normally outsourced, but is now in in-house setup 1 (left end (as drawn))."
    ]
    d = apply_move(doc(), MoveEdit(op="move", step="F2.3", after="F1.3"))
    assert warnings(d)[-1] == (
        "Step 70 (tap, F2) is done in-house, but is now in the outsourced setup 3."
    )


def test_renumbering_alone_and_risks_already_generated_raise_nothing():
    d = apply_move(doc(), MoveEdit(op="move", step="F3.1", after="F1.3"))
    assert keys(d)[-2:] == [(60, "F1.3"), (70, "F3.1")] and warnings(d) == []
    # a generated plan that already has a step out of rule order: not an edit warning
    swapped = result()
    f2 = swapped.features[1]
    f2.operations[1].step_no, f2.operations[2].step_no = 50, 40
    generated = build_document(swapped, TOL)
    d = apply_move(generated, MoveEdit(op="move", step="F1.1", after="F1.2"))
    assert warnings(d, generated) == [
        (
            "Step 10 (turn od finish, F1) now comes before step 20 (turn od rough, F1), but the "
            "method does turn od rough before turn od finish."
        )
    ]


# ── deletes ──────────────────────────────────────────────────────────────────
def test_deleting_a_required_step_that_later_steps_need_warns():
    d = apply_delete(doc(), DeleteEdit(op="delete", step="F2.2"), NOW, "asha")
    assert keys(d)[2:4] == [(30, "F2.1"), (40, "F2.3")]
    assert d.deleted_steps[0].step.step_key == "F2.2"
    assert (d.deleted_steps[0].deleted_by, d.deleted_steps[0].deleted_at) == ("asha", NOW)
    assert warnings(d) == [
        "Drill for F2 was deleted, but the method does not mark it as optional.",
        "Drill for F2 was deleted, but later steps of F2 follow it in the method: step 40 (tap, F2).",
    ]


def test_deleting_an_optional_step_raises_nothing():
    d = apply_delete(doc(), DeleteEdit(op="delete", step="F2.1"), NOW, None)
    assert warnings(d) == [] and len(d.steps) == 6


@pytest.mark.parametrize(
    "edit, status, code",
    [
        (MoveEdit(op="move", step="F9.1", before="F1.1"), 404, "STEP_NOT_FOUND"),
        (MoveEdit(op="move", step="F1.1", before="F9.1"), 404, "STEP_NOT_FOUND"),
        (MoveEdit(op="move", step="F1.1", before="F1.1"), 422, "INVALID_EDIT"),
        (MoveEdit(op="move", step="F1.1", before="F1.2", setup_no=9), 422, "INVALID_EDIT"),
        (DeleteEdit(op="delete", step="F9.1"), 404, "STEP_NOT_FOUND"),
    ],
)
def test_bad_edits_are_refused(edit, status, code):
    with pytest.raises(AppError) as err:
        (apply_move if edit.op == "move" else lambda d, e: apply_delete(d, e, NOW, None))(
            doc(), edit
        )
    assert (err.value.status_code, err.value.code) == (status, code)


def test_a_deleted_step_cannot_be_edited_again():
    d = apply_delete(doc(), DeleteEdit(op="delete", step="F2.1"), NOW, None)
    with pytest.raises(AppError) as err:
        apply_delete(d, DeleteEdit(op="delete", step="F2.1"), NOW, None)
    assert err.value.code == "STEP_NOT_FOUND" and err.value.details["deleted"] is True


def test_move_needs_exactly_one_anchor():
    with pytest.raises(ValueError, match="exactly one of before / after"):
        MoveEdit(op="move", step="F1.1")
    with pytest.raises(ValueError, match="exactly one of before / after"):
        MoveEdit(op="move", step="F1.1", before="F1.2", after="F1.2")


# ── review items ─────────────────────────────────────────────────────────────
def test_review_items_cover_every_reason_and_have_stable_ids():
    features = result().features
    features[2] = features[2].model_copy(
        update={"review_reasons": ["face not known"], "needs_review": True}
    )
    d = build_document(result(features), TOL)
    d = apply_delete(d, DeleteEdit(op="delete", step="F2.2"), NOW, None)
    d = d.model_copy(update={"edit_warnings": warnings(d)})
    items = review_items(d, latest_part_model_version=1)
    assert [(i.where, i.text) for i in items] == [
        ("plan", "Please review the setups."),
        ("feature:F3", "face not known"),
        ("edit", "Drill for F2 was deleted, but the method does not mark it as optional."),
        ("edit", ("Drill for F2 was deleted, but later steps of F2 follow it in the method: "
                  "step 40 (tap, F2).")),
    ]  # fmt: skip
    assert items[0].id == item("plan", "Please review the setups.").id
    assert items[0].id.startswith("plan#") and len(items[0].id) == len("plan#") + 8
    assert [i.id for i in review_items(d, 1)] == [i.id for i in items]  # same every time


def test_a_plan_from_an_older_part_model_is_a_review_item():
    """Change 4 (A1): planned from v1 while v2 is confirmed."""
    d = doc()
    assert all(i.where != "part_model" for i in review_items(d, 1))
    assert review_items(d, None)[0].where == "plan"  # no confirmed part model: nothing to say
    first = review_items(d, 2)[0]
    assert (first.where, first.text) == (
        "part_model",
        "Planned from part model v1, but v2 is now confirmed: the plan may not match the part.",
    )


# B4 (24 Dec 2026): texts in neither test drawing
NO_FACE = "The part model gives no face for this feature. Check the drawing."
BAR = "No boring bar reaches {} mm from the left end (BAR-S reaches 64 mm). Use a longer bar."


def test_the_same_reason_of_several_features_is_one_item():
    assert group_feature_reasons([("F1", NO_FACE), ("F2", "other"), ("F4", NO_FACE)]) == [
        ("features:F1,F4", NO_FACE),
        ("feature:F2", "other"),
    ]


def test_the_same_check_with_other_numbers_is_one_item_with_a_line_per_feature():
    pairs = [("F2", BAR.format(70)), ("F5", BAR.format(82.5)), ("F6", BAR.format(70))]
    assert group_feature_reasons(pairs) == [(
        "features:F2,F5,F6",
        ("No boring bar reaches … mm from the left end (BAR-S reaches 64 mm). Use a longer bar.\n"
        "F2: 70\nF5: 82.5\nF6: 70"),
    )]  # fmt: skip


def test_a_line_never_splits_a_bracket():
    pairs = [
        ("F1", "Gap (12 mm) at the end. Check it."),
        ("F2", "Gap (14 mm) at the end. Check it."),
    ]
    assert group_feature_reasons(pairs) == [
        ("features:F1,F2", "Gap … at the end. Check it.\nF1: (12 mm)\nF2: (14 mm)")
    ]


def test_when_the_features_share_few_words_each_line_has_its_whole_text():
    a, b = "IT6 from 0.02 on Ø20; check it", "IT7 from 0.03 on Ø25; check it"
    assert group_feature_reasons([("F1", a), ("F2", b)]) == [
        ("features:F1,F2", f"F1: {a}\nF2: {b}")
    ]


def test_different_checks_and_multi_line_texts_are_not_grouped():
    two_lines = "Chamfer 30° on Ø40.\nIf it faces the other end, it cannot be cut."
    other = "Chamfer 30° on Ø45.\nIf it faces the other end, it cannot be cut."
    pairs = [("F1", NO_FACE), ("F2", "Thread M8 is blind."), ("F3", two_lines), ("F4", other),
             ("F5", two_lines), ("F6", "Thread M8 is through.")]  # fmt: skip
    assert group_feature_reasons(pairs) == [
        ("feature:F1", NO_FACE),
        ("feature:F2", "Thread M8 is blind."),
        ("features:F3,F5", two_lines),  # the same text: grouped
        ("feature:F4", other),  # other numbers, but on two lines: not
        ("feature:F6", "Thread M8 is through."),
    ]


def test_texts_that_name_other_features_are_not_grouped():
    """24 Dec 2026: the only difference a feature id (or a feature id and its numbers)."""
    a = "The part model puts F3 (131.83 to 185.83) over the same stretch as F9."
    b = "The part model puts F4 (200.91 to 216.92) over the same stretch as F9."
    c = "Moved after F7; check it."
    d = "Moved after F8; check it."
    assert group_feature_reasons([("F3", a), ("F4", b), ("F5", c), ("F6", d)]) == [
        ("feature:F3", a), ("feature:F4", b), ("feature:F5", c), ("feature:F6", d),
    ]  # fmt: skip
    same = "Overlaps F9 (0 to 216.92)."  # the same feature named: grouped as before
    assert group_feature_reasons([("F3", same), ("F4", same)]) == [("features:F3,F4", same)]


def test_one_features_reasons_stay_as_they_are():
    pairs = [("F1", BAR.format(70)), ("F1", BAR.format(80))]  # two bores of one feature
    assert group_feature_reasons(pairs) == [("feature:F1", BAR.format(70)),
                                            ("feature:F1", BAR.format(80))]  # fmt: skip


def test_review_items_group_features_but_not_setups_or_steps():
    features = [f.model_copy(update={"review_reasons": [NO_FACE], "needs_review": True})
                for f in result().features]  # fmt: skip
    d = build_document(result(features), TOL)
    steps = [s.model_copy(update={"tool_warnings": ["w"]}) for s in d.steps[:2]] + d.steps[2:]
    d = d.model_copy(update={"steps": steps})
    items = [(i.where, i.text) for i in review_items(d, None)]
    assert ("features:F1,F2,F3", NO_FACE) in items
    assert [w for w, _ in items if w.startswith("step:")] == ["step:F1.1", "step:F1.2"]
    assert group_fids("features:F1,F2,F3") == ["F1", "F2", "F3"]
    assert group_fids("feature:F3") == ["F3"] and group_fids("step:F3.1") == []


def test_a_tool_chosen_by_hand_replaces_the_steps_old_review_reason():
    features = result().features
    ops = list(features[1].operations)
    ops[1] = ops[1].model_copy(update={"status": "needs_review", "review_reason": "no tool"})
    features[1] = features[1].model_copy(
        update={"operations": ops, "review_reasons": ["step 2 DRILL: no tool"],
                "needs_review": True}
    )  # fmt: skip
    d = build_document(result(features), TOL)
    check = _Check()
    d = apply_tool(d, ChangeToolEdit(op="change_tool", step="F2.2", tool_code="X"), check)
    step = next(s for s in d.steps if s.step_key == "F2.2")
    assert (step.tool.tool_code, step.status, step.review_reason) == ("X", "waiting", None)
    assert (step.edited, step.status_checked_at, step.tool_warnings) == (True, NOW, ["w"])
    f2 = next(f for f in d.features if f.feature_id == "F2")
    assert (f2.review_reasons, f2.needs_review) == ([], False)
    assert [(i.where, i.text) for i in review_items(d, 1)][-1] == ("step:F2.2", "w")


class _Check:
    tool = ToolChoice(
        tool_code="X", name="X", tool_type="DRILL_HSS", origin="generic_standard",
        suitability="unrated",
    )  # fmt: skip
    partner = None
    status = "waiting"
    note = None
    warnings = ["w"]  # noqa: RUF012
    checked_at = NOW


def test_settle_renumbers_in_steps_of_ten():
    d = doc()
    shuffled = d.model_copy(update={"steps": list(reversed(d.steps))})
    assert [s.step_no for s in settle(shuffled).steps] == [10, 20, 30, 40, 50, 60, 70]


# ── a tool chosen by hand, checked in a small in-memory shop ─────────────────
BOOK = seed_book()
EN8 = seed_materials()["EN8_C40"]


class CheckShop(FakeShop):
    async def find_tools(self, query: ToolQuery, iso_group, any_rating=False):
        return [t.row() for t in self.tools if _matches(t if not any_rating else _rated(t), query)]

    async def tool(self, code, iso):
        t = next((t for t in self.tools if t.code == code), None)
        if t is None:
            return None
        return t.row(), not code.startswith("OLD-")


def _rated(t: T) -> T:
    from dataclasses import replace

    return replace(t, rating="unrated")


TAPPED = feat("THREADED_HOLE", thread_designation="M8x1.25-6H", depth=16, through=False)


def _drill_step(feature=TAPPED, operation="DRILL"):
    from app.schemas.part_model import PartFeatures, PartMaterial

    part = PartFeatures(material=PartMaterial(material_code="EN8_C40"), features=[feature])
    o = next(
        o for o in part_operations(part, BOOK, EN8).features[0].operations
        if o.operation == operation
    )  # fmt: skip
    return PlanStep(
        step_key=f"F1.{o.order_in_feature}", step_no=10, setup_no=1,
        **o.model_dump(exclude={"step_no", "setup_no"}),
    )  # fmt: skip


def check(tools, code, partner=None, step=None, material=EN8, feature=TAPPED):
    step = step or _drill_step()
    edit = ChangeToolEdit(op="change_tool", step=step.step_key, tool_code=code,
                          partner_code=partner)  # fmt: skip
    inputs = feature_inputs(feature, BOOK.threads, material)
    return asyncio.run(
        check_tool(CheckShop(tools), BOOK, material, feature, inputs, step, edit, False, NOW)
    )


DRILLS = [
    T("DRL-68", "DRILL_SOLID_CARBIDE", 6.8, owned=1, free=1, lu=20),
    T("DRL-68-BUSY", "DRILL_SOLID_CARBIDE", 6.8, owned=1, free=0, lu=20),
    T("DRL-10", "DRILL_SOLID_CARBIDE", 10, owned=1, free=1, lu=30),
    T("DRL-68-HSS", "DRILL_HSS", 6.8, owned=1, free=1, lu=60),
    T("DRL-68-BAD", "DRILL_SOLID_CARBIDE", 6.8, owned=1, free=1, lu=20,
      rating="not_recommended"),
    T("REAM-10", "REAMER", 10, owned=1, free=1),
    T("OLD-68", "DRILL_SOLID_CARBIDE", 6.8, owned=1, free=1, lu=20),
]  # fmt: skip


def test_a_tool_that_fits_is_ready_with_no_warning():
    c = check(DRILLS, "DRL-68")
    assert (c.tool.tool_code, c.status, c.warnings, c.checked_at) == ("DRL-68", "ready", [], NOW)
    assert c.tool.substitute_for is None


def test_hand_picked_tool_warnings_never_refuse():
    assert check(DRILLS, "DRL-10").warnings == [
        (
            "DRL-10 does not fit this step. It needs 6.8 mm: tap drill for M8, cutting tap (metric "
            "thread table): 6.8."
        )
    ]
    c = check(DRILLS, "REAM-10")
    assert c.warnings[0] == (
        "REAM-10 is a machine reamer, but drilling (machining centre) uses: solid carbide drill; "
        "twist drill, HSS / HSS-E; exchangeable drill tip; solid carbide step / chamfer drill."
    )
    assert check(DRILLS, "DRL-68-BAD").warnings == [
        "DRL-68-BAD is not recommended for ISO material group P."
    ]
    busy = check(DRILLS, "DRL-68-BUSY")
    assert (busy.status, busy.warnings) == (
        "waiting",
        ["DRL-68-BUSY is owned in shop TEST, but none is free now (waiting)."],
    )
    hss = check(DRILLS, "DRL-68-HSS")
    assert (hss.status, hss.warnings, hss.tool.substitute_for) == ("ready", [], None)


def test_an_unknown_or_inactive_tool_is_refused():
    for code, message in (("NOPE", "No catalogue tool NOPE"),
                          ("OLD-68", "Tool OLD-68 is not active in the catalogue")):  # fmt: skip
        with pytest.raises(AppError) as err:
            check(DRILLS, code)
        assert (err.value.status_code, err.value.code, err.value.message) == (
            422,
            "UNKNOWN_TOOL",
            message,
        )


TURN = feat("OD_CYLINDER", diameter=20, length=30)
INSERTS = [
    T("INS-R", "TURN_INSERT_NEG", iface="C-12", insert=True, owned=1, free=1, cb="R"),
    T("INS-F", "TURN_INSERT_NEG", iface="C-12", insert=True, owned=1, free=1, cb="F"),
    T("HLD-12", "TURN_HOLDER_EXT", iface="C-12", holder=True, owned=1, free=0, hand="R"),
    T("HLD-09", "TURN_HOLDER_EXT", iface="C-09", holder=True, owned=1, free=1, hand="R"),
    T("INS-LONE", "TURN_INSERT_NEG", iface="C-77", insert=True, owned=1, free=1, cb="M"),
]


def test_an_insert_gets_a_holder_and_a_wrong_holder_warns():
    step = _drill_step(TURN, "TURN_OD_ROUGH")
    c = check(INSERTS, "INS-R", step=step, feature=TURN)
    assert (c.partner.tool_code, c.status) == ("HLD-12", "waiting")  # the holder is busy
    assert c.warnings == ["HLD-12 is owned in shop TEST, but none is free now (waiting)."]
    c = check(INSERTS, "INS-R", partner="HLD-09", step=step, feature=TURN)
    assert c.partner.tool_code == "HLD-09"
    assert c.warnings[0] == (
        "HLD-09 is not a holder for INS-R: their insert seats differ (C-09 and C-12)."
    )
    c = check(INSERTS, "INS-LONE", step=step, feature=TURN)
    assert c.partner is None
    assert c.warnings == ["No holder in the catalogue fits INS-LONE for this step."]


def test_a_finishing_insert_picked_for_roughing_warns_and_the_old_note_goes():
    """24 Dec 2026: a warning in place of the "take light cuts" note; a plan saved before with
    the note loses it on the next tool change."""
    step = _drill_step(TURN, "TURN_OD_ROUGH")
    c = check(INSERTS, "INS-F", step=step, feature=TURN)
    assert "INS-F is a finishing insert (chipbreaker F), on a roughing step." in c.warnings
    assert LIGHT_CUTS_NOTE not in (c.note or "")
    saved = step.model_copy(update={"note": LIGHT_CUTS_NOTE})
    c = check(INSERTS, "INS-R", step=saved, feature=TURN)
    assert LIGHT_CUTS_NOTE not in (c.note or "")
    assert not any("roughing step" in w for w in c.warnings)


def test_unknown_material_says_suitability_is_not_checked():
    c = check(DRILLS, "DRL-68", material=None)
    assert c.warnings == [
        (
            "The material group is not known. Check the material. DRL-68 was not checked against "
            "the material."
        )
    ]


# ── a size that is not known or cannot be checked (fix of 23 Dec 2026) ──────────
# Threads whose size is not known: the locknut's features (5.jpeg, v2) with UNJ threads, which
# are not read (B1 reads UNC / UNF / UNEF / UN / UNS only), so these steps have no size.
LOCKNUT_F1 = Feature.model_validate({
    "id": "F1", "type": "THREADED_HOLE", "origin": "user", "quantity": 3, "confidence": "medium",
    "params": {"thread_class": "2B", "thread_designation": "3/8-16 UNJC-3B"},
    "location": {"face": "unknown",
                 "axial_position": {"from_end": "left", "distance_mm": 41.148}},
})  # fmt: skip
LOCKNUT_F3 = Feature.model_validate({
    "id": "F3", "type": "THREAD_ID", "origin": "user", "quantity": 1, "confidence": "high",
    "params": {"depth": 54.0, "thread_class": "2B", "thread_designation": "2-7/8-12 UNJ-3B"},
    "location": {"face": "unknown",
                 "axial_position": {"from_end": "left", "distance_mm": 131.826}},
})  # fmt: skip
INCH_TOOLS = [
    *DRILLS,
    T("TAP-M8", "TAP_SPIRAL_FLUTE", 8, owned=1, free=1, thread="M8x1.25"),
    T("SPOT-12", "SPOT_DRILL", 12, owned=1, free=1),
    T("THR-INS", "THREAD_INSERT", owned=1, free=1, tp=2.0, iface="16IR", insert=True),
    T("THR-BAR", "THREAD_TURN_BAR_INT", owned=1, free=1, iface="16IR", holder=True),
]
UNC = (
    "Thread 3/8-16 UNJC-3B is not in the metric thread table and was not read as an inch "
    "thread, so its size is not known. Choose the sizes and tools by hand."
)


def test_a_locknut_inch_thread_keeps_a_size_not_known_warning():
    drill = _drill_step(LOCKNUT_F1, "DRILL")
    assert check(INCH_TOOLS, "DRL-68", step=drill, feature=LOCKNUT_F1).warnings == [
        f"This step's size is not known, so the size of DRL-68 is not checked. {UNC}"
    ]
    tap = _drill_step(LOCKNUT_F1, "TAP")
    assert check(INCH_TOOLS, "TAP-M8", step=tap, feature=LOCKNUT_F1).warnings == [
        f"This step's size is not known, so the size of TAP-M8 is not checked. {UNC}"
    ]
    # a tool type the operation does not allow: the size warning is still there (it was lost)
    assert check(INCH_TOOLS, "SPOT-12", step=tap, feature=LOCKNUT_F1).warnings == [
        (
            "SPOT-12 is an NC spot drill, but tapping (cutting tap) uses: machine tap, spiral "
            "flute; machine tap, spiral point (gun nose); machine tap, straight flute."
        ),
        f"This step's size is not known, so the size of SPOT-12 is not checked. {UNC}",
    ]
    thread = _drill_step(LOCKNUT_F3, "THREAD_TURN_ID")
    c = check(INCH_TOOLS, "THR-INS", step=thread, feature=LOCKNUT_F3)
    assert c.warnings == [
        (
            "This step's size is not known, so the size of THR-INS is not checked. Thread "
            "2-7/8-12 UNJ-3B is not in the metric thread table and was not read as an inch "
            "thread, so its size is not known. Choose the sizes and tools by hand."
        )
    ]
    assert c.partner.tool_code == "THR-BAR"


def test_an_inch_thread_read_from_its_designation_checks_a_hand_picked_tool():
    """B1: 3/8-16 UNC is read (D - P = 7.9375 mm), so a hand-picked drill is checked against
    that size, with the formula and its sources."""
    unc = LOCKNUT_F1.model_copy(
        update={"params": LOCKNUT_F1.params.model_copy(
            update={"thread_designation": "3/8-16 UNC-2B"})}
    )  # fmt: skip
    drill = _drill_step(unc, "DRILL")
    assert check(INCH_TOOLS, "DRL-68", step=drill, feature=unc).warnings == [
        (
            "DRL-68 does not fit this step. It needs 7.9375 mm: tap drill for 3/8-16 UNC, cutting "
            "tap: D − P = 9.525 − 1.5875 = 7.9375 (Sandvik Coromant threading formulas; D and P "
            "from the designation, ASME B1.1)."
        )
    ]


def test_the_warning_survives_on_the_plan_after_the_tool_change():
    """In a plan saved before the wording (no findings): Phase B's step reason goes, the tool's
    size warning stays and is a review item."""
    tap = _drill_step(LOCKNUT_F1, "TAP").model_copy(
        update={"step_key": "F1.4", "status": "needs_review", "review_reason": UNC}
    )
    features = [
        fo("F1", "THREADED_HOLE", [PlannedOperation(**{
            **tap.model_dump(include=set(PlannedOperation.model_fields)),
            "step_no": 10, "setup_no": 2})], reasons=[f"step 4 TAP: {UNC}"]),
    ]  # fmt: skip
    d = build_document(result(features), {})
    edit = ChangeToolEdit(op="change_tool", step="F1.4", tool_code="TAP-M8")
    c = check(INCH_TOOLS, "TAP-M8", step=d.steps[0], feature=LOCKNUT_F1)
    d = apply_tool(d, edit, c)
    assert d.features[0].review_reasons == []
    assert [(i.where, i.text) for i in review_items(d, 1) if i.where.startswith("step")] == [
        ("step:F1.4", f"This step's size is not known, so the size of TAP-M8 is not checked. {UNC}")
    ]


def test_a_size_that_cannot_be_checked_against_the_tool_says_so():
    """Size known (Ø6.8 tap drill), but a spot drill has no size search on a drill step."""
    c = check(INCH_TOOLS, "SPOT-12")
    assert c.warnings == [
        (
            "SPOT-12 is an NC spot drill, but drilling (machining centre) uses: solid carbide "
            "drill; twist drill, HSS / HSS-E; exchangeable drill tip; solid carbide step / chamfer "
            "drill."
        ),
        (
            "This step's size (6.8 mm) cannot be checked against an NC spot drill, so the size of "
            "SPOT-12 is not checked."
        ),
    ]
    surface = feat("SURFACE_3D")
    step = _drill_step(surface, "SURFACE_3D_FINISH")
    ball = [T("BALL-6", "END_MILL_BALL", 6, owned=1, free=1)]
    assert check(ball, "BALL-6", step=step, feature=surface).warnings == [
        (
            "BALL-6: the smallest inside radius is not given, so the tool size is not checked. "
            "Check the drawing."
        )
    ]


# ── plan warnings show the current step numbers (fix of 23 Dec 2026) ──────────
def _lathe_plan():
    from app.services.process_plan.sequencing import predrill_warning

    features = _lathe_plan_features()
    r = result(features)
    warning = predrill_warning([(10, "F1", "DRILL_LATHE", 1), (30, "F2", "DRILL_LATHE", 1)])
    return build_document(r.model_copy(update={"warnings": ["first", warning, "last"]}))


def test_the_pre_drill_warning_shows_the_current_step_numbers():
    d = _lathe_plan()
    assert d.warnings == [  # unedited: exactly as generated
        "first",
        (
            "2 steps drill on the turning axis: step 10 (F1), step 30 (F2). One drill followed by "
            "boring may be enough."
        ),
        "last",
    ]
    d = apply_move(d, MoveEdit(op="move", step="F3.1", before="F1.1"))
    assert d.warnings == [
        "first",
        (
            "2 steps drill on the turning axis: step 20 (F1), step 40 (F2). One drill followed by "
            "boring may be enough."
        ),
        "last",
    ]
    review = [i.text for i in review_items(d, 1) if i.where == "plan"]
    assert review[1].startswith("2 steps drill on the turning axis: step 20 (F1)")
    d = apply_delete(d, DeleteEdit(op="delete", step="F1.1"), NOW, None)
    assert d.warnings == ["first", "last"]  # one pre-drill left: nothing to merge


def _lathe_plan_features():
    return [
        fo("F1", "ID_BORE", [op("F1", 1, "DRILL_LATHE", "turning", 1, 10),
                             op("F1", 2, "TURN_ID_FINISH", "turning", 1, 20)]),
        fo("F2", "ID_BORE", [op("F2", 1, "DRILL_LATHE", "turning", 1, 30),
                             op("F2", 2, "TURN_ID_FINISH", "turning", 1, 40)]),
        fo("F3", "THREADED_HOLE", [op("F3", 1, "DRILL", "milling", 2, 50)]),
    ]  # fmt: skip


# ── C1: a hand-picked tool must fit the step's setup (warning only) ───────────────
def test_a_milling_tool_hand_picked_for_a_turning_setup_warns():
    chamfer = feat("CHAMFER_EDGE", "F6", size=4.5, angle=30)
    step = _drill_step(chamfer, "CHAMFER_EDGE")
    tools = [T("CHM-6", "CHAMFER_MILL", 6, owned=1, free=1)]
    edit = ChangeToolEdit(op="change_tool", step=step.step_key, tool_code="CHM-6")
    inputs = feature_inputs(chamfer, BOOK.threads, EN8)

    def run(kind):
        return asyncio.run(
            check_tool(CheckShop(tools), BOOK, EN8, chamfer, inputs, step, edit, False, NOW, kind)
        ).warnings

    assert run("turning") == [
        "CHM-6 is a milling tool (chamfer / spot mill 90°), but the step is in a turning setup."
    ]
    assert run("milling") == [] and run(None) == []


# ── 24 Dec 2026: a step moved to a setup of another face or end; tolerances by method order ──
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "process_plan"
BLOCK = PartFeatures.model_validate(
    json.loads((FIXTURES / "mounting_block_v1.json").read_text(encoding="utf-8"))["features"]
)
# the move found in testing: F2's roughing (pocket, top face) into setup 2 (bottom face), after
# its finishing step
BLOCK_MOVE = MoveEdit(op="move", step="F2.1", after="F2.2", setup_no=2)


def _block():
    """The mounting block (C2P_TEST_001 v1) planned on the seed rule book, no tools."""
    result = sequence_plan(part_operations(BLOCK, BOOK, seed_materials()["AL_6061_T6"]), BLOCK)
    result = result.model_copy(
        update={"part_model_id": PM_ID, "part_model_version": 1, "shop_code": "TEST"}
    )
    d = build_document(result, {f.id: tolerance_text(f) for f in BLOCK.features})
    return d, places_of(d, BLOCK)


def _f2(d):
    return [(s.step_no, s.step_key, s.operation, s.setup_no, s.tolerance) for s in d.steps
            if s.feature_ids[0] == "F2"]  # fmt: skip


def test_the_mounting_block_as_planned():
    d, places = _block()
    assert [(s.number, s.label) for s in d.setups] == [
        (1, "top face"), (2, "bottom face"), (3, "front face"),
    ]  # fmt: skip
    tol = next(f.tolerance for f in d.features if f.feature_id == "F2")
    assert tol
    assert _f2(d) == [
        (10, "F2.1", "POCKET_ROUGH", 1, None),
        (40, "F2.2", "POCKET_FINISH", 1, tol),
    ]
    assert places == {fid: {"milling": face} for fid, face in (
        ("F1", "top"), ("F2", "top"), ("F3", "front"), ("F4", "front"), ("F5", "bottom"),
    )}  # fmt: skip
    assert edit_risks(d, d, places) == {}


def test_roughing_moved_to_the_bottom_face_after_finishing_warns_twice_and_is_kept():
    generated, places = _block()
    d = apply_move(generated, BLOCK_MOVE)
    tol = next(f.tolerance for f in d.features if f.feature_id == "F2")
    assert _f2(d) == [
        (30, "F2.2", "POCKET_FINISH", 1, tol),  # the tolerance stays on the finishing step
        (40, "F2.1", "POCKET_ROUGH", 2, None),
    ]
    assert list(edit_risks(d, generated, places).values()) == [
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
    assert [s.feature_ids for s in d.setups][:2] == [["F1", "F2"], ["F2", "F5"]]
    # back on the top face, after finishing: the order warning only
    d = apply_move(d, MoveEdit(op="move", step="F2.1", after="F2.2", setup_no=1))
    assert [w[:30] for w in edit_risks(d, generated, places).values()] == [
        "Step 30 (pocket finishing, F2)"
    ]
    # back where it was: nothing
    d = apply_move(d, MoveEdit(op="move", step="F2.1", before="F2.2"))
    assert edit_risks(d, generated, places) == {}


def test_after_the_move_deleting_finishing_puts_the_tolerance_on_roughing():
    generated, _ = _block()
    d = apply_move(generated, BLOCK_MOVE)
    d = apply_delete(d, DeleteEdit(op="delete", step="F2.2"), NOW, "asha")
    tol = next(f.tolerance for f in d.features if f.feature_id == "F2")
    assert _f2(d) == [(30, "F2.1", "POCKET_ROUGH", 2, tol)]  # the last step left


def test_the_tolerance_prefers_an_in_house_step_in_method_order():
    """F1: rough, finish (turning), grind (outsourced). Finishing moved after grinding, into
    the outsourced setup, and roughing after it: the tolerance goes to the last in-house step
    in the method's order (roughing), not to an outsourced step."""
    d = apply_move(doc(), MoveEdit(op="move", step="F1.2", after="F1.3"))
    d = apply_move(d, MoveEdit(op="move", step="F1.1", after="F1.2", setup_no=1))
    assert tolerances(d)["F1.1"] == "Ø20 h6; Ra 0.4 µm"
    assert "F1.2" not in tolerances(d) and "F1.3" not in tolerances(d)


def _two_ends():
    r = result([
        fo("F1", "OD_CYLINDER", [op("F1", 1, "TURN_OD_ROUGH", "turning", 1, 10),
                                 op("F1", 2, "TURN_OD_FINISH", "turning", 1, 20)]),
        fo("F4", "OD_CYLINDER", [op("F4", 1, "TURN_OD_ROUGH", "turning", 2, 30)]),
    ])  # fmt: skip
    setups = [
        Setup(number=1, kind="turning", label="left end (as drawn)", feature_ids=["F1"],
              needs_review=False, review_reasons=[]),
        Setup(number=2, kind="turning", label="right end (as drawn)", feature_ids=["F4"],
              needs_review=False, review_reasons=[]),
    ]  # fmt: skip
    return build_document(r.model_copy(update={"setups": setups}))


def test_a_step_moved_to_the_other_end_warns_unless_its_end_was_not_known():
    generated = _two_ends()
    d = apply_move(generated, MoveEdit(op="move", step="F1.2", after="F4.1"))
    known = {"F1": {"turning": "left"}, "F4": {"turning": "right"}}
    assert list(edit_risks(d, generated, known).values()) == [
        (
            "Step 30 (turn od finish, F1) is now in turning setup 2 (right end (as drawn)), but F1 "
            "is turned from the left end (as drawn)."
        )
    ]
    # either end, or no axial position: placed in the first setup for want of an end
    assert edit_risks(d, generated, {"F1": {"turning": None}}) == {}
    assert edit_risks(d, generated) == {}  # no places given: not checked


def test_a_spot_drill_moved_into_a_turning_setup_warns_with_its_face():
    """A 'both' step raises no machine warning, so the face is the only one; a turning step
    in a milling setup keeps the machine warning only."""
    places = {"F1": {"turning": "left"}, "F2": {"milling": "top"}}
    d = apply_move(doc(), MoveEdit(op="move", step="F2.1", after="F1.2"))
    assert list(edit_risks(d, doc(), places).values()) == [
        (
            "Step 30 (spot drill, F2) is now in turning setup 1 (left end (as drawn)), but F2 is on "
            "the top face."
        )
    ]
    d = apply_move(doc(), MoveEdit(op="move", step="F1.2", after="F2.3"))
    assert [w for w in edit_risks(d, doc(), places).values() if "is now in" in w] == [
        "Step 50 (turn od finish, F1) is a turning step, but is now in milling setup 2 (top face)."
    ]


@pytest.mark.parametrize(
    "through, said",
    [(False, "is blind"), (None, "is not known to be through"), (True, None)],
)
def test_a_through_hole_tap_picked_by_hand_warns_unless_the_hole_is_through(through, said):
    extra = {} if through is None else {"through": through}
    feature = feat("THREADED_HOLE", thread_designation="M8x1.25-6H", depth=16, **extra)
    step = _drill_step(feature, "TAP")
    tap = T("TAP-POINT", "TAP_SPIRAL_POINT", 8, owned=1, free=1, thread="M8", tp=1.25,
            hole_type="through")  # fmt: skip
    warnings = check([tap], "TAP-POINT", step=step, feature=feature).warnings
    expected = f"TAP-POINT is listed for through holes only, but this hole {said}."
    assert [w for w in warnings if "through holes" in w] == ([expected] if said else [])
