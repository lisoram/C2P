"""
Module 4, Phase F1: the constraints chat's rules (chat.py) on hand-made plans and options, no
database and no AI model: statuses now, the method and its conditions, choosing an owned or
free tool, preferences, fewer tools, the proposal table built from a dry run, the proposal id,
the refusals and the request checks.
"""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.schemas.process_plan import (
    ChangeToolEdit,
    EditLogEntry,
    PartnerChoice,
    PlanDocument,
    PlanStep,
    Setup,
    ToolChoice,
    ToolOption,
)
from app.schemas.process_plan_chat import ChatAccept, ChatAsk
from app.services.process_plan import chat
from app.services.process_plan.rulebook import Facts, Rule, RuleBook

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
PM_ID = "00000000-0000-0000-0000-000000000001"


def tool(code, *, origin="generic_standard", rating="unrated", name=None):
    return ToolChoice(tool_code=code, name=name or f"tool {code}", tool_type="DRILL",
                      origin=origin, suitability=rating)  # fmt: skip


def partner(code, status="ready"):
    return PartnerChoice(tool_code=code, name=f"holder {code}", tool_type="HOLDER", status=status)


def option(code, status, partner_code=None, **kw):
    return ToolOption(tool=tool(code, **kw), partner=partner(partner_code) if partner_code else None,
                      status=status)  # fmt: skip


def step(key, no, code=None, *, partner_code=None, status="ready", outsourced=False, op="DRILL"):
    return PlanStep(
        step_key=key, step_no=no, setup_no=1, feature_ids=[key.split(".")[0]],
        order_in_feature=int(key.split(".")[1]), operation=op, operation_name="Drilling",
        machine_kind="milling", outsourced_by_default=outsourced, optional=False, size_rule="D",
        status=status, tool=tool(code) if code else None,
        partner=partner(partner_code) if partner_code else None,
    )  # fmt: skip


def doc(*steps):
    return PlanDocument(
        part_model_id=PM_ID, part_model_version=1, shop_code="S", warnings=[],
        setups=[Setup(number=1, kind="milling", label="top face", feature_ids=["F1"],
                      needs_review=False, review_reasons=[]),
                Setup(number=2, kind="external", label="outsourced", feature_ids=["F2"],
                      needs_review=False, review_reasons=[])],
        features=[], steps=list(steps),
    )  # fmt: skip


# ── statuses and counts ──────────────────────────────────────────────────────
def test_status_now_is_the_worse_of_tool_and_partner_and_outsource_by_method():
    now = {"A": "ready", "H": "waiting"}
    assert chat.step_status_now(step("F1.1", 10, "A"), now) == "ready"
    assert chat.step_status_now(step("F1.1", 10, "A", partner_code="H"), now) == "waiting"
    assert chat.step_status_now(step("F1.1", 10, "GONE"), now) == "outsource"
    assert chat.step_status_now(step("F2.1", 20, "A", outsourced=True), now) == "outsource"
    assert chat.step_status_now(step("F3.1", 30, status="needs_review"), now) == "needs_review"


def test_counts_are_counts_of_setups_steps_and_tools():
    d = doc(step("F1.1", 10, "A", partner_code="H"), step("F1.2", 20, "A"),
            step("F2.1", 30, "B", outsourced=True))  # fmt: skip
    assert chat.counts(d) == [
        "Setups: 2 (1 in the shop, 1 outsourced).",
        "Steps: 3 (1 outsourced by their method).",
        "Different tools (with holders and inserts): 3.",
    ]
    assert chat.steps_text(1) == "1 step uses" and chat.steps_text(3) == "3 steps use"
    assert (chat.of_them(1, 1), chat.of_them(2, 2), chat.of_them(1, 3)) == (
        "it", "all 2 of them", "1 of them"
    )  # fmt: skip


# ── the method ───────────────────────────────────────────────────────────────
BOOK = RuleBook(
    rules=[
        Rule("H-1", "HOLE", 10, {"it_max": 5}, "IT5 or tighter: drill, bore, hone"),
        Rule("H-2", "HOLE", 20, {"it_max": 8, "dia_max": 13}, "Small toleranced hole: drill, ream"),
        Rule("H-3", "HOLE", 30, {}, "General hole: drill"),
    ],
    steps=[],
    operation_types=[],
    threads=[],
)


def facts(D=10.0, it=12, ra=None, through=True, group="P"):
    return Facts(D=D, D_name="diameter", depth=20, it_grade=it, ra=ra, through=through,
                 width=None, flatness=None, pitch=None, series=None, iso_group=group,
                 hardness_hrc=None)  # fmt: skip


def test_the_method_its_conditions_and_why_earlier_methods_were_not_used():
    assert chat.method_facts(BOOK, "HOLE", "H-2", facts(it=7)) == [
        "Method: Small toleranced hole: drill, ream.",
        (
            "It applies because: diameter at most 13 mm (this feature: Ø10 mm); tolerance IT8 or "
            "tighter (this feature: IT7)."
        ),
        (
            "Not used: “IT5 or tighter: drill, bore, hone”: it needs tolerance IT5 or tighter (this "
            "feature: IT7)."
        ),
    ]
    general = chat.method_facts(BOOK, "HOLE", "H-3", facts(it=12))
    assert general[1] == (
        "It is the general method for this kind of feature: it is used because the conditions "
        "of the methods below are not met."
    )
    assert len(general) == 4  # both earlier methods, each with what it needs


# F3 review (25 Dec 2026): the general method's sentence says why it is used, true whether the
# earlier methods' conditions are not met or cannot be checked for a value not known
TAPS = RuleBook(
    rules=[
        Rule("T-1", "THREADED_HOLE", 10, {"iso_groups": ["H"]}, "Hardened: thread mill"),
        Rule("T-2", "THREADED_HOLE", 20, {"through": True}, "Through: spiral-point tap"),
        Rule("T-3", "THREADED_HOLE", 30, {"through": False}, "Blind: spiral-flute tap"),
        Rule("T-4", "THREADED_HOLE", 40, {}, "Through or blind unknown: spiral-flute tap"),
    ],
    steps=[],
    operation_types=[],
    threads=[],
)


def test_general_method_when_a_value_is_not_known_names_it():
    only_unknown = RuleBook(rules=[r for r in TAPS.rules_for("THREADED_HOLE") if r.rule_id != "T-1"],
                            steps=[], operation_types=[], threads=[])  # fmt: skip
    lines = chat.method_facts(only_unknown, "THREADED_HOLE", "T-4", facts(through=None))
    assert lines[1] == (
        "It is the general method for this kind of feature: it is used because the conditions "
        "of the methods below cannot be checked because whether the hole is through or blind "
        "is not known."
    )
    assert lines[2] == (
        "Not used: “Through: spiral-point tap”: it needs a through hole (this feature: through "
        "or blind not known)."
    )


def test_general_method_when_some_are_not_met_and_some_cannot_be_checked():
    lines = chat.method_facts(TAPS, "THREADED_HOLE", "T-4", facts(through=None, group="N"))
    assert lines[1] == (
        "It is the general method for this kind of feature: it is used because the conditions "
        "of the methods below are not met, or cannot be checked because whether the hole is "
        "through or blind is not known."
    )
    # an unknown diameter, with another method not met
    lines = chat.method_facts(BOOK, "HOLE", "H-3", facts(D=None, it=7))
    assert lines[1].endswith("are not met, or cannot be checked because the diameter is not known.")


def test_general_method_with_no_method_before_it_or_one_that_applies_now():
    first = RuleBook(rules=[Rule("G", "HOLE", 10, {}, "General hole: drill")], steps=[],
                     operation_types=[], threads=[])  # fmt: skip
    assert chat.method_facts(first, "HOLE", "G", facts())[1] == (
        "It is the general method for this kind of feature: no other method in the tooling "
        "data comes before it."
    )
    # saved with H-3, but H-2 applies now: no reason is claimed (the change is said below)
    assert chat.method_facts(BOOK, "HOLE", "H-3", facts(it=7))[1] == (
        "It is the general method for this kind of feature."
    )


def test_a_method_the_data_would_now_change_is_said_and_no_method_is_said():
    # saved with H-3, but the feature now holds H-2's conditions
    assert chat.method_facts(BOOK, "HOLE", "H-3", facts(it=7))[-1] == (
        "With the tooling data as it is now the method would be “Small toleranced hole: drill, "
        "ream”; the plan was made with the one above."
    )
    assert chat.method_facts(BOOK, "HOLE", None, facts()) == [
        "No method in the tooling data matched this feature, so a person decides."
    ]
    unknown = chat.fact_value("dia_max", facts(D=None))
    assert unknown == "diameter not known"


def test_capability_text():
    cap = chat.Capability("HONE", 4, 5, 0.05, 0.2)
    assert chat.capability_text("Honing", cap) == (
        "Honing: best IT4, typical IT5; Ra best 0.05 µm, typical 0.2 µm."
    )
    assert chat.capability_text("Drill", chat.Capability("D", 9, 11, None, None)) == (
        "Drill: best IT9, typical IT11."
    )


# ── choosing tools ───────────────────────────────────────────────────────────
def test_ready_comes_before_waiting_whatever_the_search_order():
    opts = [option("X", "outsource"), option("W", "waiting"), option("R", "ready")]
    assert chat.first_with(opts, ("ready", "waiting")).tool.tool_code == "R"
    assert chat.first_with(opts[:2], ("ready", "waiting")).tool.tool_code == "W"
    assert chat.first_with(opts[:2], ("ready",)) is None
    assert chat.no_worse("waiting") == ("ready", "waiting")
    assert chat.no_worse("ready") == ("ready",)
    assert chat.no_worse(None) == ("ready", "waiting", "outsource")


def test_an_edit_is_made_only_for_another_tool_or_partner():
    s = step("F1.1", 10, "A", partner_code="H")
    assert chat.edit_for(s, option("A", "ready", "H")) is None
    assert chat.edit_for(s, option("A", "ready", "H2")) == ChangeToolEdit(
        op="change_tool", step="F1.1", tool_code="A", partner_code="H2"
    )
    assert chat.edit_for(s, option("B", "ready")).partner_code is None


def test_preferences_read_the_catalogue_as_listed():
    attrs = {
        "C": chat.ToolAttrs("HM", "TiAlN"),
        "U": chat.ToolAttrs("HM-UNCOATED", "uncoated/ZrN"),
        "S": chat.ToolAttrs("HSS", None),
    }
    c, u, s = tool("C", rating="first_choice"), tool("U", origin="vendor"), tool("S")
    assert [chat.has_preference("carbide", t, attrs) for t in (c, u, s)] == [True, True, False]
    assert [chat.has_preference("coated", t, attrs) for t in (c, u, s)] == [True, False, False]
    assert [chat.has_preference("vendor", t, attrs) for t in (c, u, s)] == [False, True, False]
    assert [chat.has_preference("generic", t, attrs) for t in (c, u, s)] == [True, False, True]
    assert [chat.has_preference("first_choice", t, attrs) for t in (c, u, s)] == [
        True,
        False,
        False,
    ]
    assert chat.has_preference("carbide", tool("NOT-LISTED"), attrs) is False
    assert chat.attribute_text("coated", u, attrs) == "coating uncoated/ZrN"


A = chat.Assigned


def test_fewer_tools_moves_every_step_of_a_tool_to_one_already_used():
    current = {"F1.1": A("T1", None, "ready"), "F2.1": A("T2", None, "ready"),
               "F3.1": A("T1", None, "ready")}  # fmt: skip
    options = {"F2.1": [option("T2", "ready"), option("T1", "ready")]}
    picks = chat.fewer_tools([], current, options)
    assert {k: o.tool.tool_code for k, o in picks.items()} == {"F2.1": "T1"}


def test_fewer_tools_never_makes_a_status_worse_nor_adds_a_tool():
    current = {"F1.1": A("T1", None, "ready"), "F2.1": A("T2", None, "ready")}
    assert chat.fewer_tools([], current, {"F2.1": [option("T1", "waiting")]}) == {}
    # T1 again, but with a holder no step uses: still two different tools, so no change
    assert chat.fewer_tools([], current, {"F2.1": [option("T1", "ready", "H9")]}) == {}
    # a tool used only by a step the chat does not change counts too
    fixed = [A("T3", None, "ready")]
    picks = chat.fewer_tools(fixed, current, {"F2.1": [option("T3", "ready")]})
    assert {k: o.tool.tool_code for k, o in picks.items()} == {"F2.1": "T3"}


def test_fewer_tools_moves_all_steps_of_a_tool_or_none():
    current = {"F1.1": A("T1", None, "ready"), "F2.1": A("T2", None, "ready"),
               "F3.1": A("T2", None, "ready")}  # fmt: skip
    only_one = {"F2.1": [option("T1", "ready")]}  # F3.1 cannot leave T2
    assert chat.fewer_tools([], current, only_one) == {}


def test_fewer_tools_picks_the_tool_most_used_by_other_steps():
    current = {"F1.1": A("T1", None, "ready"), "F1.2": A("T1", None, "ready"),
               "F2.1": A("T2", None, "ready"), "F3.1": A("T3", None, "ready")}  # fmt: skip
    options = {"F3.1": [option("T2", "ready"), option("T1", "ready")]}
    picks = chat.fewer_tools([], current, options)
    assert picks["F3.1"].tool.tool_code == "T1"  # used twice, T2 once


# ── the proposal table: built by code, from the dry run ──────────────────────
def test_the_table_is_built_from_the_edits_and_the_dry_run_not_from_any_text():
    before = doc(step("F1.1", 10, "A", status="outsource"), step("F1.2", 20, "B"))
    after = doc(step("F1.1", 10, "R", status="ready"), step("F1.2", 20, "W", status="waiting"))
    edits = [ChangeToolEdit(op="change_tool", step="F1.2", tool_code="W"),
             ChangeToolEdit(op="change_tool", step="F1.1", tool_code="R")]  # fmt: skip
    log = [EditLogEntry(at=NOW, op="change_tool", step="F1.2", warnings_raised=["w-1"]),
           EditLogEntry(at=NOW, op="change_tool", step="F1.1")]  # fmt: skip
    rows = chat.proposal_rows(before, after, edits, log, {"F1.1": "outsource", "F1.2": "ready"},
                              {"F1": "F1 · hole Ø10"})  # fmt: skip
    got = [(r.step_no, r.step_key, r.old_tool, r.old_status, r.new_tool, r.new_status, r.warnings)
           for r in rows]  # fmt: skip
    assert got == [
        (20, "F1.2", "B", "ready", "W", "waiting", ["w-1"]),
        (10, "F1.1", "A", "outsource", "R", "ready", []),
    ]
    assert rows[0].feature_label == "F1 · hole Ø10" and rows[0].new_tool_name == "tool W"
    with pytest.raises(ValueError):  # every edit has its log entry
        chat.proposal_rows(before, after, edits, log[:1], {}, {})


def test_the_proposal_id_changes_with_the_revision_the_question_or_a_row():
    before = doc(step("F1.1", 10, "A"))
    after = doc(step("F1.1", 10, "R"))
    edits = [ChangeToolEdit(op="change_tool", step="F1.1", tool_code="R")]
    rows = chat.proposal_rows(
        before, after, edits, [EditLogEntry(at=NOW, op="change_tool", step="F1.1")], {}, {}
    )
    ask = {"question": "avoid_outsourcing", "step_keys": None, "prefer": None, "topic": None}
    pid = chat.proposal_id("d", 1, 3, ask, rows)
    assert pid == chat.proposal_id("d", 1, 3, dict(ask), rows) and len(pid) == 32
    assert pid != chat.proposal_id("d", 1, 4, ask, rows)
    assert pid != chat.proposal_id("d", 1, 3, {**ask, "question": "fewer_tools"}, rows)
    warned = [rows[0].model_copy(update={"warnings": ["new"]})]
    assert pid != chat.proposal_id("d", 1, 3, ask, warned)


# ── what it cannot answer, and the requests ──────────────────────────────────
def test_every_refusal_says_what_is_missing_and_gives_no_number():
    assert set(chat.REFUSALS) == {
        "cost", "tool_life", "machining_time", "speed_feed", "machine", "tool_not_in_db",
        "part_model", "approval",
    }  # fmt: skip
    for text in [*chat.REFUSALS.values(), chat.NO_TIME, chat.NO_COST]:
        assert not any(c.isdigit() for c in text), text


@pytest.mark.parametrize(
    "body",
    [
        {"question": "explain_step"},
        {"question": "explain_step", "step_keys": ["F1.1", "F1.2"]},
        {"question": "explain_method", "step_keys": []},
        {"question": "prefer"},
        {"question": "avoid_outsourcing", "prefer": "carbide"},
        {"question": "not_answerable"},
        {"question": "faster", "topic": "cost"},
        {"question": "faster", "step_keys": ["F1.1"]},
        {"question": "prefer", "prefer": "cheapest"},
        {"question": "not_answerable", "topic": "rpm"},
        {"question": "make_it_faster"},
        {"question": "faster", "rpm": 1200},
    ],
)
def test_bad_questions_are_refused(body):
    with pytest.raises(ValidationError):
        ChatAsk(version=1, **body)


def test_good_questions_and_accept_requests():
    assert ChatAsk(version=1, question="prefer", prefer="carbide").prefer == "carbide"
    assert ChatAsk(version=1, question="fewer_tools", step_keys=["F1.1"]).step_keys == ["F1.1"]
    assert ChatAsk(version=1, question="not_answerable", topic="speed_feed").topic == "speed_feed"
    a = ChatAccept(version=1, question="avoid_outsourcing", expected_revision=2, proposal_id="x")
    assert a.request_text is None
    with pytest.raises(ValidationError):
        ChatAccept(version=1, question="avoid_outsourcing", expected_revision=2, proposal_id="")


# ── changes of 25 Dec 2026: warnings, hand, the loop guard ───────────────────
def test_only_owned_but_busy_is_allowed_among_the_warnings():
    busy = "W is owned in shop S, but none is free now (waiting)."
    other = "H is owned in shop S, but none is free now (waiting)."
    size = "This step's size (6 mm) cannot be checked against an NC spot drill."
    assert chat.blocking([busy], ["W", None], "S") == []
    assert chat.blocking([busy, size], ["W"], "S") == [size]
    assert chat.blocking([other], ["W"], "S") == [other]  # another tool's text is not allowed
    assert chat.blocking(["W is not owned in shop S (outsource)."], ["W"], "S") != []


def test_the_holder_hand_is_kept():
    attrs = {"HR": chat.ToolAttrs(hand="R"), "HL": chat.ToolAttrs(hand="L"), "I": chat.NO_ATTRS}
    s = step("F1.1", 10, "I", partner_code="HR")
    assert chat.same_hand(s, option("I", "ready", "HR"), attrs)
    assert not chat.same_hand(s, option("I", "ready", "HL"), attrs)
    assert not chat.same_hand(s, option("I", "ready"), attrs)  # no holder: not the same hand
    assert chat.same_hand(step("F1.1", 10, "D"), option("I", "ready", "HL"), attrs)  # no hand now
    assert chat.hand_text(s, option("I", "ready", "HL"), attrs) == (
        "its holder is left-hand, the step's is right-hand"
    )


def test_fewer_tools_stops_however_the_options_look():
    current = {f"F{i}.1": A(f"T{i}", None, "ready") for i in range(1, 7)}
    every = [option(f"T{i}", "ready") for i in range(1, 7)]
    picks = chat.fewer_tools([], current, dict.fromkeys(current, every))
    left = {picks[k].tool.tool_code if k in picks else current[k].tool for k in current}
    assert len(left) == 1  # each round leaves one tool fewer, until one is left
