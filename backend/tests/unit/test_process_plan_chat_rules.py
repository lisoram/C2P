"""
Module 4, Phase F1 (changes of 25 Dec 2026): a chat proposal obeys every rule the planner uses.
Each candidate tool is checked exactly as the accepted edit would be (the hand-picked tool
check, check_tool, on a small in-memory shop); a candidate with any warning but "owned but
busy" is turned down, and so is one with a holder of another hand. One test per rule: a
finishing or cermet insert on roughing, the boring bar's reach, the bar's minimum bore (does it
enter the hole), the chamfer's cutting direction, the holder's hand; and when nothing is left,
the answer says why.
"""

import asyncio
import uuid
from types import SimpleNamespace

from app.schemas.part_model import PartFeatures, PartMaterial
from app.schemas.process_plan import (
    EditLogEntry,
    PartnerChoice,
    PlanDocument,
    Setup,
    ToolChoice,
    ToolOption,
    ToolOptions,
)
from app.schemas.process_plan_chat import ChatAsk
from app.services.process_plan import chat
from app.services.process_plan.chat_service import PlanChatService, _Plan
from app.services.process_plan.editing import apply_tool, check_tool
from app.services.process_plan.inputs import feature_inputs
from app.services.process_plan.lathe import StartHole, chamfer_check
from tests.unit.test_process_plan_editing import BOOK, EN8, CheckShop, _drill_step
from tests.unit.test_process_plan_tooling import T, _turned

BASIS = "maximum overhang (test)"


class Plans:
    """The two things the chat uses from ProcessPlanService: the dry run of edits (here the
    real hand-picked tool check and apply_tool, on the in-memory shop) and the inputs."""

    def __init__(self, tools, feature, setup_kind=None, turn=None, hole=None, re=None):
        self.re = re or {}  # nose radius by tool code (T has none)
        self.shop = CheckShop(tools)
        self.tools = {t.code: t for t in tools}
        self.feature, self.setup_kind, self.turn, self.hole = feature, setup_kind, turn, hole
        self.repo = SimpleNamespace(tool_attributes=self._attrs)
        self.options: list[ToolOption] = []

    async def _attrs(self, codes):
        return {
            c: chat.ToolAttrs(
                self.tools[c].substrate,
                None,
                self.tools[c].hand,
                self.tools[c].type,
                self.re.get(c),
                self.tools[c].cb,
            )
            for c in codes
            if c in self.tools
        }

    async def edit_inputs(self, doc, generated):
        return object()

    async def _apply(self, doc, generated, request, now, note=None, inputs=None):
        log = []
        for edit in request.edits:
            step = next(s for s in doc.steps if s.step_key == edit.step)
            inputs_ = feature_inputs(self.feature, BOOK.threads, EN8)
            c = await check_tool(self.shop, BOOK, EN8, self.feature, inputs_, step, edit, False,
                                 now, self.setup_kind, self.turn, self.hole)  # fmt: skip
            doc = apply_tool(doc, edit, c)
            log.append(EditLogEntry(at=now, op=edit.op, step=edit.step, warnings_raised=c.warnings))
        return doc, log

    async def step_tool_options(self, doc, part, book, material, step, limit):
        return ToolOptions(step_key=step.step_key, operation=step.operation, tool_types=[],
                           options=self.options)  # fmt: skip


def opt(tools, code, partner=None):
    """A search option: the tool (and partner) with its status in the in-memory shop."""
    t = tools[code].row()
    p = tools[partner].row() if partner else None
    status = chat.worse(t.status, p.status) if p else t.status
    return ToolOption(
        tool=ToolChoice(tool_code=code, name=code, tool_type=t.tool_type, origin=t.origin,
                        suitability=t.rating),
        partner=PartnerChoice(tool_code=p.tool_code, name=p.tool_code, tool_type=p.tool_type,
                              status=p.status) if p else None,
        status=status,
    )  # fmt: skip


def plan_with(step, tool, partner, plans: Plans, kind="turning"):
    """A one-step plan whose step has `tool` (and `partner`) now."""
    tools = plans.tools
    o = opt(tools, tool, partner)
    step = step.model_copy(update={"tool": o.tool, "partner": o.partner, "status": o.status})
    doc = PlanDocument(
        part_model_id=uuid.uuid4(), part_model_version=1, shop_code="TEST", warnings=[],
        setups=[Setup(number=1, kind=kind, label="left end (as drawn)",
                      feature_ids=[step.feature_ids[0]], needs_review=False, review_reasons=[])],
        features=[], steps=[step],
    )  # fmt: skip
    part = PartFeatures(material=PartMaterial(material_code="EN8_C40"), features=[plans.feature])
    return _Plan(
        drawing_id=uuid.uuid4(), row=SimpleNamespace(version=1, revision=1, status="draft"),
        doc=doc, part=part, book=BOOK, material=EN8,
        status_now={step.step_key: o.status}, labels={}, locked=None, creates_version=None,
        generated=None,
    )  # fmt: skip


def pick(plans: Plans, p: _Plan, candidates, statuses=("ready", "waiting")):
    svc = PlanChatService(plans)
    options = [opt(plans.tools, *c) for c in candidates]
    chosen, turned = asyncio.run(svc._pick(p, p.doc.steps[0], options, statuses))
    code = (
        (chosen.tool.tool_code, chosen.partner.tool_code if chosen.partner else None)
        if chosen
        else None
    )
    return code, [(o.tool.tool_code if o else None, why) for o, why in turned]


# ── a finishing or cermet insert on a roughing step ──────────────────────────
TURN = _drill_step.__globals__["TURN"]  # the OD cylinder of the Phase D tests
LATHE = [
    T("INS-R", "TURN_INSERT_NEG", iface="C-12", insert=True, owned=1, free=0, cb="R"),
    T("INS-F", "TURN_INSERT_NEG", iface="C-12", insert=True, owned=1, free=1, cb="F"),
    T("INS-CER", "TURN_INSERT_NEG", iface="C-12", insert=True, owned=1, free=1, cb="M",
      substrate="CERMET"),
    T("INS-M", "TURN_INSERT_NEG", iface="C-12", insert=True, owned=1, free=1, cb="M"),
    T("HLD-R", "TURN_HOLDER_EXT", iface="C-12", holder=True, owned=1, free=1, hand="R"),
    T("HLD-L", "TURN_HOLDER_EXT", iface="C-12", holder=True, owned=1, free=1, hand="L"),
]  # fmt: skip


def test_no_finishing_or_cermet_insert_is_proposed_for_roughing():
    plans = Plans(LATHE, TURN)
    p = plan_with(_drill_step(TURN, "TURN_OD_ROUGH"), "INS-R", "HLD-R", plans)
    chosen, turned = pick(plans, p, [("INS-F", "HLD-R"), ("INS-CER", "HLD-R"), ("INS-M", "HLD-R")])
    assert chosen == ("INS-M", "HLD-R")
    assert turned == [
        ("INS-F", "INS-F is a finishing insert (chipbreaker F), on a roughing step."),
        ("INS-CER", "INS-CER is a cermet insert, on a roughing step."),
    ]


def test_on_a_finishing_step_a_finishing_insert_is_not_turned_down_for_being_soft():
    """...and, with the nose radius of the step's insert, its "size not checked" passes."""
    plans = Plans(LATHE, TURN, re={"INS-R": 0.8, "INS-F": 0.8})
    p = plan_with(_drill_step(TURN, "TURN_OD_FINISH"), "INS-R", "HLD-R", plans)
    chosen, turned = pick(plans, p, [("INS-F", "HLD-R")])
    assert chosen == ("INS-F", "HLD-R") and turned == []


# ── a finishing step: "size not checked" passes only for a matching finishing insert ──
SIZE = "This step's size (20 mm) cannot be checked against"
RULE = (
    "it is let through only for a finishing turning insert (chipbreaker F) with the nose "
    "radius of the step's insert now"
)
FINISH = [
    *LATHE,
    T("INS-F2", "TURN_INSERT_NEG", iface="C-12", insert=True, owned=1, free=1, cb="F"),
    T("INS-NOCB", "TURN_INSERT_NEG", iface="C-12", insert=True, owned=1, free=1),
]  # fmt: skip


def finish_pick(re, candidates, now=("INS-R", "HLD-R")):
    plans = Plans(FINISH, TURN, re=re)
    p = plan_with(_drill_step(TURN, "TURN_OD_FINISH"), *now, plans)
    return pick(plans, p, candidates)


def test_finishing_a_matching_finishing_insert_is_proposed_and_its_warning_stays_shown():
    from app.schemas.process_plan import ChangeToolEdit

    chosen, turned = finish_pick({"INS-R": 0.8, "INS-F": 0.8}, [("INS-F", "HLD-R")])
    assert chosen == ("INS-F", "HLD-R") and turned == []
    plans = Plans(FINISH, TURN, re={"INS-R": 0.8, "INS-F": 0.8})
    p = plan_with(_drill_step(TURN, "TURN_OD_FINISH"), "INS-R", "HLD-R", plans)
    edit = ChangeToolEdit(op="change_tool", step=p.doc.steps[0].step_key, tool_code="INS-F",
                          partner_code="HLD-R")  # fmt: skip
    ask = ChatAsk(version=1, question="avoid_waiting")
    proposal, dropped = asyncio.run(PlanChatService(plans)._proposal(p, ask, [edit]))
    assert dropped == [] and [e.tool_code for e in proposal.edits] == ["INS-F"]
    (warning,) = proposal.rows[0].warnings  # the table still shows it
    assert warning.startswith(SIZE) and warning.endswith(", so the size of INS-F is not checked.")


def test_finishing_an_insert_of_another_nose_radius_is_not_proposed():
    chosen, turned = finish_pick({"INS-R": 0.8, "INS-F": 0.4}, [("INS-F", "HLD-R")])
    assert chosen is None
    assert turned[0][1].startswith(SIZE)
    assert turned[0][1].endswith(f"({RULE}; INS-F has nose radius 0.4 mm, INS-R 0.8 mm).")


def test_finishing_an_insert_whose_chipbreaker_is_not_f_is_not_proposed():
    chosen, turned = finish_pick({"INS-R": 0.8, "INS-M": 0.8}, [("INS-M", "HLD-R")])
    assert chosen is None
    assert turned[0][1].endswith(f"({RULE}; INS-M has chipbreaker M).")


def test_finishing_no_nose_radius_or_chipbreaker_in_the_data_is_not_proposed():
    chosen, turned = finish_pick({"INS-R": 0.8}, [("INS-F", "HLD-R")])
    assert chosen is None
    assert turned[0][1].endswith(f"({RULE}, and INS-F has no nose radius in the data).")
    chosen, turned = finish_pick({"INS-F": 0.8}, [("INS-F", "HLD-R")])
    assert chosen is None
    assert turned[0][1].endswith(f"({RULE}, and INS-R has no nose radius in the data).")
    chosen, turned = finish_pick({"INS-R": 0.8, "INS-NOCB": 0.8}, [("INS-NOCB", "HLD-R")])
    assert chosen is None
    assert turned[0][1].endswith(f"({RULE}, and INS-NOCB has no chipbreaker in the data).")


def test_finishing_the_first_matching_insert_is_taken_after_those_turned_down():
    re = {"INS-R": 0.8, "INS-M": 0.8, "INS-F": 0.4, "INS-F2": 0.8}
    chosen, turned = finish_pick(re, [("INS-M", "HLD-R"), ("INS-F", "HLD-R"),
                                      ("INS-F2", "HLD-R")])  # fmt: skip
    assert chosen == ("INS-F2", "HLD-R")
    assert [c for c, _ in turned] == ["INS-M", "INS-F"]


def test_the_allowance_is_only_for_a_finishing_step_and_a_turning_insert():
    attrs = {
        "INS-R": chat.ToolAttrs(tool_type="TURN_INSERT_NEG", re_mm=0.8, chipbreaker="R"),
        "INS-F": chat.ToolAttrs(tool_type="TURN_INSERT_NEG", re_mm=0.8, chipbreaker="F"),
        "GRV": chat.ToolAttrs(tool_type="GROOVE_PART_INSERT", re_mm=0.8, chipbreaker="F"),
    }
    ok = chat.finish_size_allowance("TURN_OD_FINISH", ("INS-R",), ("INS-F",), attrs)
    assert (ok.code, ok.tool_type) == ("INS-F", "TURN_INSERT_NEG")
    assert chat.finish_size_allowance("TURN_OD_ROUGH", ("INS-R",), ("INS-F",), attrs).code is None
    assert chat.finish_size_allowance("TURN_OD_FINISH", ("INS-R",), ("GRV",), attrs).code is None
    assert chat.finish_size_allowance("TURN_OD_FINISH", ("GRV",), ("INS-F",), attrs).code is None
    # 0.001 mm: the same radius
    attrs["INS-F"] = chat.ToolAttrs(tool_type="TURN_INSERT_NEG", re_mm=0.8004, chipbreaker="F")
    assert chat.finish_size_allowance("TURN_OD_FINISH", ("INS-R",), ("INS-F",), attrs).code
    attrs["INS-F"] = chat.ToolAttrs(tool_type="TURN_INSERT_NEG", re_mm=0.802, chipbreaker="F")
    assert not chat.finish_size_allowance("TURN_OD_FINISH", ("INS-R",), ("INS-F",), attrs).code


def test_only_the_size_not_checked_warning_of_that_insert_passes():
    warnings = [
        (
            "This step's size (20 mm) cannot be checked against a turning insert, so the size of "
            "INS-F is not checked."
        ),
        (
            "This step's size (20 mm) cannot be checked against a turning insert, so the size of "
            "INS-X is not checked."
        ),
        "INS-F: a caveat.",
    ]
    left = chat.blocking(warnings, ("INS-F",), "TEST", ("INS-F", "turning insert"))
    assert left == warnings[1:]
    assert chat.blocking(warnings, ("INS-F",), "TEST") == warnings


# ── the holder's hand ────────────────────────────────────────────────────────
def test_the_holder_keeps_its_hand_even_over_a_free_tool():
    plans = Plans(LATHE, TURN)
    p = plan_with(_drill_step(TURN, "TURN_OD_ROUGH"), "INS-R", "HLD-R", plans)
    chosen, turned = pick(plans, p, [("INS-M", "HLD-L"), ("INS-M", "HLD-R")])
    assert chosen == ("INS-M", "HLD-R")
    assert turned == [("INS-M", "its holder is left-hand, the step's is right-hand")]
    assert pick(plans, p, [("INS-M", "HLD-L")])[0] is None


# ── the boring bar: reach and minimum bore ───────────────────────────────────
BORE = _turned("ID_BORE", "F1", "left", 0, diameter=40, depth=70, through=True)
BARS = [
    T("INS-C09", "TURN_INSERT_POS", iface="C-09", insert=True, owned=1, free=1, cb="M"),
    T("BAR-OLD", "BORING_BAR", iface="C-09", holder=True, owned=0, free=0, min_bore=20,
      kapr=95, reach=100, reach_basis=BASIS, hand="R"),
    T("BAR-SHORT", "BORING_BAR", iface="C-09", holder=True, owned=1, free=1, min_bore=20,
      kapr=95, reach=64, reach_basis=BASIS, hand="R"),
    T("BAR-LONG", "BORING_BAR", iface="C-09", holder=True, owned=1, free=0, min_bore=20,
      kapr=95, reach=100, reach_basis=BASIS, hand="R"),
    T("BAR-BIG", "BORING_BAR", iface="C-09", holder=True, owned=1, free=1, min_bore=29,
      kapr=95, reach=100, reach_basis=BASIS, hand="R"),
    T("BAR-SMALL", "BORING_BAR", iface="C-09", holder=True, owned=1, free=0, min_bore=25,
      kapr=95, reach=100, reach_basis=BASIS, hand="R"),
]  # fmt: skip


def test_no_boring_bar_is_proposed_that_does_not_reach():
    plans = Plans(BARS, BORE, "turning", turn=("left", 70.0, None))
    p = plan_with(_drill_step(BORE, "TURN_ID_ROUGH"), "INS-C09", "BAR-OLD", plans)
    chosen, turned = pick(plans, p, [("INS-C09", "BAR-SHORT"), ("INS-C09", "BAR-LONG")])
    assert chosen == ("INS-C09", "BAR-LONG")  # busy, but it reaches; the free one does not
    assert turned[0][0] == "INS-C09" and "reaches 64 mm" in turned[0][1]


def test_no_boring_bar_is_proposed_that_does_not_enter_the_hole():
    hole = StartHole(28.0, "the Ø28 hole the drill (DRL-28) leaves")
    plans = Plans(BARS, BORE, "turning", turn=("left", 70.0, None), hole=hole)
    p = plan_with(_drill_step(BORE, "TURN_ID_ROUGH"), "INS-C09", "BAR-OLD", plans)
    chosen, turned = pick(plans, p, [("INS-C09", "BAR-BIG"), ("INS-C09", "BAR-SMALL")])
    assert chosen == ("INS-C09", "BAR-SMALL")
    assert turned[0][1].startswith(
        "No boring bar that fits this step enters the Ø28 hole the drill (DRL-28) leaves"
    )


def test_finish_boring_takes_a_matching_finishing_insert_only_on_a_bar_that_reaches():
    """The size of a turning insert cannot be checked against a finish boring step's
    diameter; a finishing insert of the same nose radius passes that, but every other rule
    still applies: the bar that does not reach is still turned down."""
    tools = [*BARS, T("INS-C09F", "TURN_INSERT_POS", iface="C-09", insert=True, owned=1, free=1,
                      cb="F")]  # fmt: skip
    re = {"INS-C09": 0.4, "INS-C09F": 0.4}
    plans = Plans(tools, BORE, "turning", turn=("left", 70.0, None), re=re)
    p = plan_with(_drill_step(BORE, "TURN_ID_FINISH"), "INS-C09", "BAR-OLD", plans)
    chosen, turned = pick(plans, p, [("INS-C09", "BAR-LONG"), ("INS-C09F", "BAR-SHORT"),
                                     ("INS-C09F", "BAR-LONG")])  # fmt: skip
    assert chosen == ("INS-C09F", "BAR-LONG")
    assert turned[0][0] == "INS-C09F" and "reaches 64 mm" in turned[0][1]  # ready: first
    assert turned[1][0] == "INS-C09"
    assert "cannot be checked against" in turned[1][1] and "chipbreaker M" in turned[1][1]


# ── the chamfer's cutting direction ──────────────────────────────────────────
EDGE = _turned("CHAMFER_EDGE", "F1", "right", 0, size=1, angle=45)
CHAMFERS = [
    T("INS-S", "TURN_INSERT_NEG", iface="S-N-12", insert=True, owned=1, free=1, cb="M"),
    T("TH-S", "TURN_HOLDER_EXT", iface="S-N-12", holder=True, owned=1, free=1, kapr=75, hand="R"),
    T("INS-V", "TURN_INSERT_POS", iface="V-C-16", insert=True, owned=1, free=1, cb="M"),
    T("TH-V", "TURN_HOLDER_EXT", iface="V-C-16", holder=True, owned=1, free=1, kapr=93, hand="R"),
    T("INS-OLD", "TURN_INSERT_POS", iface="V-C-16", insert=True, owned=0, free=0, cb="M"),
]  # fmt: skip


def test_no_chamfer_tool_is_proposed_that_cannot_cut_the_chamfer_either_way():
    assert not chamfer_check(EDGE, "right", "TH-S", 75, "INS-S", "S-N-12")[0]  # the premise
    assert chamfer_check(EDGE, "right", "TH-V", 93, "INS-V", "V-C-16")[0]
    plans = Plans(CHAMFERS, EDGE, "turning", turn=("right", None, None))
    p = plan_with(_drill_step(EDGE, "CHAMFER_EDGE"), "INS-OLD", "TH-V", plans)
    chosen, turned = pick(plans, p, [("INS-S", "TH-S"), ("INS-V", "TH-V")])
    assert chosen == ("INS-V", "TH-V")
    assert turned[0][0] == "INS-S"
    assert turned[0][1] == chamfer_check(EDGE, "right", "TH-S", 75, "INS-S", "S-N-12")[1]


# ── nothing left: say why ────────────────────────────────────────────────────
def test_when_every_owned_tool_warns_the_answer_says_why_and_proposes_nothing():
    plans = Plans(LATHE, TURN)
    p = plan_with(_drill_step(TURN, "TURN_OD_ROUGH"), "INS-R", "HLD-R", plans)
    p.status_now = {"F1.1": "outsource"}  # as if INS-R were not owned
    plans.options = [opt(plans.tools, "INS-F", "HLD-R"), opt(plans.tools, "INS-M", "HLD-L")]
    svc = PlanChatService(plans)
    ask = ChatAsk(version=1, question="avoid_outsourcing")
    answer = asyncio.run(svc._q_avoid_outsourcing(p, ask, p.doc.steps))
    assert answer.proposal is None
    assert answer.answer[-1] == "No owned tool can be proposed for any of them."
    assert answer.step_notes[0].text == (
        "No owned tool can be proposed for this step: every one that fits is turned down "
        "(INS-F: INS-F is a finishing insert (chipbreaker F), on a roughing step; INS-M: its "
        "holder is left-hand, the step's is right-hand)."
    )


# ── together with the other edits ────────────────────────────────────────────
class Combined(Plans):
    """An edit that warns only when it is dry-run with another edit."""

    async def _apply(self, doc, generated, request, now, note=None, inputs=None):
        doc, log = await super()._apply(doc, generated, request, now, note, inputs)
        if len(request.edits) > 1:
            log[-1] = log[-1].model_copy(update={"warnings_raised": ["Together: a risk."]})
        return doc, log


def test_an_edit_that_warns_only_with_the_others_is_dropped_and_the_rest_stay():
    from app.schemas.process_plan import ChangeToolEdit

    plans = Combined(LATHE, TURN)
    p = plan_with(_drill_step(TURN, "TURN_OD_ROUGH"), "INS-R", "HLD-R", plans)
    second = p.doc.steps[0].model_copy(update={"step_key": "F1.9", "step_no": 20})
    p.doc = p.doc.model_copy(update={"steps": [*p.doc.steps, second]})
    p.status_now["F1.9"] = "waiting"
    edits = [ChangeToolEdit(op="change_tool", step=k, tool_code="INS-M", partner_code="HLD-R")
             for k in ("F1.1", "F1.9")]  # fmt: skip
    ask = ChatAsk(version=1, question="avoid_waiting")
    proposal, dropped = asyncio.run(PlanChatService(plans)._proposal(p, ask, edits))
    assert [e.step for e in proposal.edits] == ["F1.1"]
    assert [r.step_key for r in proposal.rows] == ["F1.1"]
    assert dropped[0].text == (
        "INS-M is not proposed: with the other changes it raises a warning (Together: a risk.)"
    )


# ── the time limit ───────────────────────────────────────────────────────────
def test_a_question_that_takes_too_long_is_stopped_and_logged(monkeypatch, caplog):
    import pytest

    from app.core.errors import AppError
    from app.services.process_plan import chat_service

    monkeypatch.setattr(chat_service, "CHAT_TIME_LIMIT_S", 0.05)
    svc = PlanChatService(Plans(LATHE, TURN))

    async def slow(*args):
        await asyncio.sleep(5)

    monkeypatch.setattr(svc, "_plan", slow)
    with pytest.raises(AppError) as caught:
        asyncio.run(svc.ask(uuid.uuid4(), ChatAsk(version=1, question="faster")))
    assert (caught.value.status_code, caught.value.code) == (504, "CHAT_TIMEOUT")
    assert "nothing was changed" in caught.value.message
    assert any(r.message == "plan chat timed out" for r in caplog.records)
