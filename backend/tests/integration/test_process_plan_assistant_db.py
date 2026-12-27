# ruff: noqa: F811  (the fixtures are imported, then named as parameters)
"""
Module 4, Phase F5 on the migrated + seeded test database, through the API: the assistant's
lookups run by code on the plan, the checked reply or the facts instead, the code-only answer
when the model is busy, and a proposal found by a lookup, accepted with chat/accept. The model
is a stand-in (no model is called). Skipped when Postgres cannot be reached.
"""

import json
import logging
from types import SimpleNamespace

import pytest

from app.services.assistant.core import ModelReply
from app.services.process_plan import assistant, chat
from tests.integration.test_process_plan_chat_db import (  # noqa: F401 (fixtures)
    client,
    create,
    drawing,
    ok,
    options,
    own,
    step,
    url,
    wording,
)


@pytest.fixture
def model():
    """Overrides the model: its replies in order (a reply, an exception to raise, or a
    function of the transcript), and what it was sent."""
    from app.main import app

    state = SimpleNamespace(replies=[], seen=[])

    async def call(system, transcript, lookups):
        state.seen.append((system, list(transcript), [lk.name for lk in lookups]))
        r = state.replies.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r(transcript) if callable(r) else r

    app.dependency_overrides[assistant.get_plan_assistant_model] = lambda: call
    yield state
    app.dependency_overrides.pop(assistant.get_plan_assistant_model, None)


def lookups(*calls):
    return ModelReply(None, [(name, args) for name, args in calls])


def say(text):
    return ModelReply(text, [])


def converse(client, drawing, message, version=1):
    return ok(
        client.post(url(drawing, "/chat/converse"), json={"version": version, "message": message})
    )


def results(transcript):
    """The last lookups' results the model was sent: {name: result}."""
    return dict(transcript[-1][1])


def busy(code):
    from google.genai import errors

    cls = errors.ClientError if code < 500 else errors.ServerError
    return cls(code, {"error": {"message": "the message text", "status": "X"}})


def test_a_question_about_a_step_is_answered_from_the_lookup(client, drawing, shop, model, caplog):
    plan = create(client, drawing, shop)
    drill = step(plan, "F1.2")
    no, code = drill["step_no"], drill["tool"]["tool_code"]
    model.replies = [
        lookups(("get_step", {"step": no})),
        say(f"Step {no} uses {code}, which the shop does not own, so it is outsourced."),
    ]
    with caplog.at_level(logging.INFO, logger="app.services.process_plan.assistant"):
        out = converse(client, drawing, "which drill is used for the tapped hole, my secret?")
    assert out["status"] == "answered" and out["reply"].startswith(f"Step {no} uses {code}")
    assert out["looked_up"] == [f"step {no}"] and out["note"] is None and out["short"] == []
    assert out["facts"][0].startswith(f"Step {no}: ") and code in out["facts"][0]
    assert out["ask"] is None and out["answer"] is None
    system, _, offered = model.seen[0]
    assert system == assistant.load_prompt()
    assert set(offered) == {
        "plan_overview", "list_steps", "get_step", "explain_step", "explain_method",
        "tool_options", "review_items", "plan_question", "cannot_answer", "propose_tool",
        "review_item", "combine_steps",
    }  # fmt: skip
    sent = results(model.seen[1][1])["get_step"]["facts"]
    assert sent == out["facts"]
    assert not any(shop in line for line in sent)
    # asking changes nothing; the log has no text
    assert ok(client.get(url(drawing)))["revision"] == plan["revision"]
    (record,) = [r for r in caplog.records if r.getMessage() == "plan assistant answered"]
    assert (record.status, record.calls, record.lookups) == ("answered", 2, ["get_step"])
    logged = json.dumps({k: str(v) for k, v in record.__dict__.items()})
    assert "secret" not in logged and code not in logged


def test_a_reply_that_puts_a_tool_on_another_step_shows_the_facts_instead(
    client, drawing, shop, model, caplog
):
    plan = create(client, drawing, shop)
    drill, tap = step(plan, "F1.2"), step(plan, "F1.4")
    code = drill["tool"]["tool_code"]
    model.replies = [
        lookups(("get_step", {"step": drill["step_no"]}), ("get_step", {"step": tap["step_no"]})),
        say(f"Step {tap['step_no']} uses {code}."),
    ]
    with caplog.at_level(logging.INFO, logger="app.services.process_plan.assistant"):
        out = converse(client, drawing, "which tool does the tap step use?")
    assert out["status"] == "checks_failed" and out["reply"] is None
    assert out["note"] == assistant.NOTES["checks_failed"]
    assert out["short"] and len(out["short"]) <= assistant.SHORT_LINES + 1
    assert out["looked_up"] == [f"step {drill['step_no']}", f"step {tap['step_no']}"]
    (record,) = [r for r in caplog.records if r.getMessage() == "plan assistant answered"]
    assert {"kind": "pairing", "token": f"{code} @ step {tap['step_no']}"} in record.problems


def test_a_sentence_without_a_step_that_could_be_another_s_fails(client, drawing, shop, model):
    plan = create(client, drawing, shop)
    outsourced = [s for s in plan["plan"]["steps"] if s["status"] == "outsource"]
    assert len(outsourced) >= 2
    model.replies = [
        lookups(*[("get_step", {"step": s["step_no"]}) for s in outsourced[:2]]),
        say("The tool is not owned."),
    ]
    out = converse(client, drawing, "is it owned?")
    assert out["status"] == "checks_failed"


def test_an_unknown_step_is_told_back_and_may_be_repeated(client, drawing, shop, model):
    plan = create(client, drawing, shop)
    nos = [s["step_no"] for s in plan["plan"]["steps"]]
    told = f"This plan has no step 999; its steps are numbered {nos[0]} to {nos[-1]}."
    model.replies = [lookups(("get_step", {"step": 999})), say(told)]
    out = converse(client, drawing, "explain step 999")
    assert results(model.seen[1][1])["get_step"] == {"error": told}
    assert (out["status"], out["reply"], out["looked_up"]) == ("answered", told, [])

    for wrong in ("Step 999 uses DR-X-1.", "Step 999 is a drill."):  # F5c review: both fail
        model.replies = [lookups(("get_step", {"step": 999})), say(wrong)]
        out = converse(client, drawing, "explain step 999")
        assert out["status"] == "checks_failed" and out["facts"] == [told]
    # no lookup at all: a claim about a step the plan does not have still fails
    model.replies = [say("Step 999 is a drill.")]
    assert converse(client, drawing, "explain step 999")["status"] == "checks_failed"


def test_when_the_model_is_busy_a_named_step_gets_the_code_s_explanation(
    client, drawing, shop, model
):
    plan = create(client, drawing, shop)
    no = step(plan, "F1.2")["step_no"]
    model.replies = [busy(429)]
    out = converse(client, drawing, f"why is step {no} there?")
    assert out["status"] == "model_busy" and out["reply"] is None
    assert out["note"] == assistant.NOTES["model_busy"] + (
        f" Here is the plan's explanation of step {no}."
    )
    assert out["looked_up"] == [f"why step {no}"]
    assert out["facts"][0].startswith(f"Step {no}: ") and out["short"]

    model.replies = [ConnectionError("no network")]
    out = converse(client, drawing, f"step {no}?")
    assert out["status"] == "model_unavailable" and out["looked_up"] == [f"why step {no}"]

    for message in ("why is it outsourced?", "compare step 10 and step 20"):
        model.replies = [busy(503)]
        out = converse(client, drawing, message)
        assert (out["status"], out["note"], out["facts"]) == (
            "model_busy", assistant.NOTES["model_busy"], []
        )  # fmt: skip


def test_tool_options_lists_the_other_tools_best_first(client, drawing, shop, model):
    plan = create(client, drawing, shop)
    drill = step(plan, "F1.2")
    no, now = drill["step_no"], drill["tool"]["tool_code"]
    found = [o["tool"]["tool_code"] for o in options(client, drawing, 1, "F1.2")]
    others = [c for c in found if c != now][: assistant.OPTIONS_SHOWN]
    hone = next(s for s in plan["plan"]["steps"] if s["operation"] == "HONE")
    model.replies = [
        lookups(("tool_options", {"step": no}), ("tool_options", {"step": hone["step_no"]})),
        say(f"Step {no} could use {others[0]} instead of {now}."),
    ]
    out = converse(client, drawing, "what else could drill the hole?")
    assert out["status"] == "answered"
    facts = out["facts"]
    assert facts[0] == (
        f"Step {no} uses {now} ({drill['tool']['name']}) now, status not owned (outsource)."
    )
    alts = [f for f in facts if f.startswith("Alternative ")]
    assert [a.split(": ")[1].split(" ")[0] for a in alts] == others
    assert all("status not owned (outsource)" in a for a in alts)
    assert (
        f"Step {hone['step_no']} has no tool to replace: it is outsourced by its method." in facts
    )


def test_a_proposal_from_a_lookup_is_shown_and_accepted_with_chat_accept(
    client, drawing, db, shop, model
):
    plan = create(client, drawing, shop)
    drill = step(plan, "F1.2")
    no = drill["step_no"]
    drills = [o["tool"]["tool_code"] for o in options(client, drawing, 1, "F1.2")]
    own(db, shop, drills[2], 1, 1)
    model.replies = [
        lookups(("plan_question", {"question": "avoid_outsourcing", "step": no})),
        say(f"Step {no} could use {drills[2]}, which is ready. Nothing is changed until you "
            "accept the proposal."),
    ]  # fmt: skip
    out = converse(client, drawing, f"don't outsource step {no}")
    assert out["status"] == "answered" and out["looked_up"] == [f"avoid outsourcing for step {no}"]
    ask = out["ask"]
    assert (ask["question"], ask["step_keys"]) == ("avoid_outsourcing", ["F1.2"])
    rows = out["answer"]["proposal"]["rows"]
    assert [(r["step_key"], r["new_tool"], r["new_status"]) for r in rows] == [
        ("F1.2", drills[2], "ready")
    ]
    assert ok(client.get(url(drawing)))["revision"] == plan["revision"]  # nothing changed yet

    p = out["answer"]["proposal"]
    body = {**{k: v for k, v in ask.items() if v is not None}, "expected_revision": p["revision"],
            "proposal_id": p["proposal_id"], "request_text": f"don't outsource step {no}"}  # fmt: skip
    saved = ok(client.post(url(drawing, "/chat/accept"), json=body))
    assert step(saved["plan"], "F1.2")["tool"]["tool_code"] == drills[2]
    assert saved["plan"]["edit_log"][-1]["note"] == f"from chat: don't outsource step {no}"


def test_every_lookup_runs_on_the_plan_and_bad_arguments_are_refused(client, drawing, shop, model):
    plan = create(client, drawing, shop)
    no = step(plan, "F1.2")["step_no"]
    model.replies = [
        lookups(("plan_overview", {}), ("list_steps", {}), ("review_items", {}),
                ("cannot_answer", {"topic": "cost"})),
        lookups(("explain_method", {"step": no}), ("list_steps", {"status": "outsource"}),
                ("plan_question", {"question": "prefer"}), ("cannot_answer", {"topic": "weather"})),
        say("Here is what I found."),
    ]  # fmt: skip
    out = converse(client, drawing, "tell me about the plan")
    assert out["status"] == "answered"
    assert out["looked_up"] == [
        "the plan", "the steps", "the review items", "what cannot be answered (cost)",
        f"the method of step {no}", "the steps",
    ]  # fmt: skip
    facts = out["facts"]
    steps = plan["plan"]["steps"]
    assert facts[0].startswith(f"Plan version 1 is draft; shop {shop}")
    assert f"It has {len(plan['plan']['setups'])} setups, {len(steps)} steps" in facts[1]
    assert chat.REFUSALS["cost"] in facts
    listed = [f for f in facts if f.startswith("Step ") and "; status " in f]
    outsourced = [s for s in steps if s["status"] == "outsource"]
    assert len(listed) == len(steps) + len(outsourced) + 1  # + the method's step line
    assert any(f.startswith("The feature needs: IT") for f in facts)
    second = results(model.seen[2][1])
    assert second["plan_question"] == {"error": "prefer needs one of " + ", ".join(
        assistant.PREFERENCES)}  # fmt: skip
    assert second["cannot_answer"]["error"].startswith("topic must be one of cost, ")


@pytest.mark.parametrize(
    "last",
    [
        "The plan's data does not give machining time.",  # a forbidden word (F5d, C10)
        "The plan's data does not answer that.",
    ],
)
def test_a_refusal_alone_is_answered_in_code_s_words(client, drawing, shop, model, last):
    create(client, drawing, shop)
    model.replies = [lookups(("cannot_answer", {"topic": "machining_time"})), say(last)]
    out = converse(client, drawing, "how long will it take?")
    assert (out["status"], out["reply"], out["note"]) == ("answered", None, None)
    assert out["code_lines"] == [chat.REFUSALS["machining_time"]] and out["short"] == []


def test_a_refusal_beside_another_question_keeps_the_rest_of_the_reply(
    client, drawing, shop, model
):
    plan = create(client, drawing, shop)
    s = step(plan, "F1.2")
    no, code = s["step_no"], s["tool"]["tool_code"]
    said = f"Step {no} uses {code}."
    model.replies = [
        lookups(("get_step", {"step": no}), ("cannot_answer", {"topic": "cost"})),
        say(f"{said} The plan's data does not give the cost."),
    ]
    out = converse(client, drawing, f"tool of step {no}, and what does it cost?")
    assert (out["status"], out["reply"]) == ("answered", said)
    assert out["code_lines"] == [chat.REFUSALS["cost"]]


@pytest.mark.parametrize(
    "args, said",
    [
        ({"question": "prefer", "prefer": "carbide"}, "Steps with a tool in the shop: "),
        ({"question": "cheaper"}, "does not mean they cost less"),
        ({"question": "faster"}, "These are counts, not times."),
    ],
)
def test_preference_cheaper_and_faster_are_answered_by_code(
    client, drawing, shop, model, args, said
):
    create(client, drawing, shop)
    model.replies = [
        lookups(("plan_question", args)),
        say("The plan's data does not say whether that is possible."),
    ]
    out = converse(client, drawing, "can it be better?")
    assert (out["status"], out["reply"], out["note"]) == ("answered", None, None)
    assert any(said in line for line in out["code_lines"]) and out["short"] == []
    if args["question"] == "cheaper":
        assert chat.NO_COST in out["code_lines"]
    if args["question"] == "faster":
        assert chat.NO_TIME in out["code_lines"]


def test_explaining_a_step_says_how_its_tool_was_picked(client, drawing, shop, model):
    plan = create(client, drawing, shop)
    no = step(plan, "F1.2")["step_no"]
    model.replies = [lookups(("explain_step", {"step": no})), say("Here is why.")]
    out = converse(client, drawing, f"why the tool of step {no}?")
    assert out["status"] == "answered" and assistant.PICKED_BY_SEARCH in out["facts"]
    assert assistant.PICKED_BY_EDIT not in out["facts"]


def test_requests_are_checked(client, drawing, shop, model):
    create(client, drawing, shop)
    r = client.post(url(drawing, "/chat/converse"), json={"version": 1, "message": "x" * 301})
    assert r.status_code == 422
    r = client.post(url(drawing, "/chat/converse"), json={"version": 1, "message": ""})
    assert r.status_code == 422
    r = client.post(url(drawing, "/chat/converse"), json={"version": 9, "message": "hi"})
    assert r.status_code == 404
    assert model.seen == []


# ── F5b: one tool for one step, and follow-ups ───────────────────────────────
def use_tool(client, drawing, key, code, version=1):
    body = {"version": version, "question": "use_tool", "step_keys": [key], "tool_code": code}
    return ok(client.post(url(drawing, "/chat"), json=body))


def accept_body(ask, answer, text):
    p = answer["proposal"]
    return {**{k: v for k, v in ask.items() if v is not None}, "expected_revision": p["revision"],
            "proposal_id": p["proposal_id"], "request_text": text}  # fmt: skip


def test_use_tool_proposes_only_a_tool_the_matching_finds(client, drawing, db, shop):
    plan = create(client, drawing, shop)
    drill = step(plan, "F1.2")
    no, now = drill["step_no"], drill["tool"]["tool_code"]
    drills = [o["tool"]["tool_code"] for o in options(client, drawing, 1, "F1.2")]
    own(db, shop, drills[1], 1, 1)
    found = options(client, drawing, 1, "F1.2")  # owned and free now: ranked again
    rank = [o["tool"]["tool_code"] for o in found].index(drills[1]) + 1
    rating = chat.RATING_WORDS[found[rank - 1]["tool"]["suitability"]]
    a = use_tool(client, drawing, "F1.2", drills[1])
    rows = a["proposal"]["rows"]
    assert [(r["step_key"], r["old_tool"], r["new_tool"], r["new_status"]) for r in rows] == [
        ("F1.2", now, drills[1], "ready")
    ]
    assert a["answer"] == [
        (
            f"{drills[1]} ({found[rank - 1]['tool']['name']}) is number {rank} of the "
            f"{len(found)} tools "
            f"the plan's tool matching finds for step {no}, best first; rated {rating}."
        ),
        f"Its status in the shop now: {chat.STATUS_WORDS['ready']}.",
    ]
    # a tool the shop does not own is turned down by the hand-picked tool check (only "owned
    # but busy" is let through, as for every chat proposal); one not found is refused
    b = use_tool(client, drawing, "F1.2", drills[2])
    assert b["proposal"] is None and b["answer"] == [
        (
            f"{drills[2]} cannot be proposed for step {no}: {drills[2]} is not owned in shop "
            f"{shop} (outsource)."
        )
    ]
    own(db, shop, drills[2], 1, 0)
    b = use_tool(client, drawing, "F1.2", drills[2])
    assert b["proposal"]["rows"][0]["new_status"] == "waiting"
    c = use_tool(client, drawing, "F1.2", "NO-SUCH-TOOL-1")
    assert c["proposal"] is None and c["answer"] == [
        (
            f"NO-SUCH-TOOL-1 is not among the tools the plan's tool matching finds for step "
            f"{no}, so the chat cannot propose it."
        )
    ]
    d = use_tool(client, drawing, "F1.2", now)
    assert d["proposal"] is None and d["answer"] == [f"Step {no} already uses {now}."]
    hone = next(s for s in plan["plan"]["steps"] if s["operation"] == "HONE")
    e = use_tool(client, drawing, hone["step_key"], drills[1])
    assert e["answer"] == [
        f"Step {hone['step_no']} has no tool to replace: it is outsourced by its method."
    ]
    # the question is checked
    for body in (
        {"version": 1, "question": "use_tool", "step_keys": ["F1.2"]},
        {"version": 1, "question": "use_tool", "tool_code": now},
        {"version": 1, "question": "use_tool", "step_keys": ["F1.2", "F1.1"], "tool_code": now},
        {"version": 1, "question": "avoid_outsourcing", "tool_code": now},
    ):
        assert client.post(url(drawing, "/chat"), json=body).status_code == 422
    # other questions' proposals keep their ids: tool_code is in the key only when given
    from app.schemas.process_plan_chat import ProposalRow

    p = ok(
        client.post(url(drawing, "/chat"), json={"version": 1, "question": "avoid_outsourcing"})
    )["proposal"]
    key = {"question": "avoid_outsourcing", "step_keys": None, "prefer": None, "topic": None}
    rows = [ProposalRow.model_validate(r) for r in p["rows"]]
    assert p["proposal_id"] == chat.proposal_id(drawing[0], 1, p["revision"], key, rows)


def test_the_assistant_proposes_a_named_tool_and_accept_saves_it(client, drawing, db, shop, model):
    plan = create(client, drawing, shop)
    drill = step(plan, "F1.2")
    no = drill["step_no"]
    drills = [o["tool"]["tool_code"] for o in options(client, drawing, 1, "F1.2")]
    own(db, shop, drills[1], 1, 1)
    model.replies = [
        lookups(("propose_tool", {"step": no, "tool_code": drills[1]})),
        say(f"Step {no} could use {drills[1]}, which is ready. Nothing is changed until you "
            "accept the proposal."),
    ]  # fmt: skip
    message = f"use {drills[1]} on step {no}"
    out = converse(client, drawing, message)
    assert out["status"] == "answered" and out["looked_up"] == [f"{drills[1]} for step {no}"]
    ask = out["ask"]
    assert (ask["question"], ask["step_keys"], ask["tool_code"]) == (
        "use_tool",
        ["F1.2"],
        drills[1],
    )
    again = use_tool(client, drawing, "F1.2", drills[1])  # the same, rebuilt (and worded)
    words = {"wording", "wording_status", "wording_note"}
    assert {k: v for k, v in out["answer"].items() if k not in words} == {
        k: v for k, v in again.items() if k not in words
    }
    saved = ok(client.post(url(drawing, "/chat/accept"),
                           json=accept_body(ask, out["answer"], message)))  # fmt: skip
    assert step(saved["plan"], "F1.2")["tool"]["tool_code"] == drills[1]
    entry = saved["plan"]["edit_log"][-1]
    assert (entry["op"], entry["step"], entry["note"]) == (
        "change_tool", "F1.2", f"from chat: {message}"
    )  # fmt: skip


def test_without_a_tool_code_code_picks_an_owned_tool_no_worse_than_now(
    client, drawing, db, shop, model
):
    plan = create(client, drawing, shop)
    no = step(plan, "F1.2")["step_no"]
    drills = [o["tool"]["tool_code"] for o in options(client, drawing, 1, "F1.2")]
    tap = step(plan, "F1.4")
    model.replies = [
        lookups(("propose_tool", {"step": tap["step_no"]})),  # the shop owns no tap that fits
        lookups(("propose_tool", {"step": no})),
        say("Here is the proposal."),
    ]
    own(db, shop, drills[2], 1, 0)  # owned, none free: waiting is no worse than outsource
    out = converse(client, drawing, "give step 30 a better tool")
    assert out["looked_up"] == [f"a tool for step {tap['step_no']}", f"a tool for step {no}"]
    assert out["facts"][0].startswith(
        f"No other tool the shop owns can be proposed for step {tap['step_no']} without a worse "
        "status than now (not owned (outsource))"
    )
    assert out["ask"]["tool_code"] == drills[2]
    assert out["answer"]["proposal"]["rows"][0]["new_status"] == "waiting"


def test_a_proposal_that_changed_before_accept_is_refused(client, drawing, db, shop, model):
    plan = create(client, drawing, shop)
    no = step(plan, "F1.2")["step_no"]
    drills = [o["tool"]["tool_code"] for o in options(client, drawing, 1, "F1.2")]
    own(db, shop, drills[1], 1, 1)
    model.replies = [lookups(("propose_tool", {"step": no, "tool_code": drills[1]})), say("Ok.")]
    out = converse(client, drawing, "use it")
    own(db, shop, drills[1], 1, 0)  # no longer free: the rows change
    r = client.post(url(drawing, "/chat/accept"), json=accept_body(out["ask"], out["answer"], "x"))
    assert r.status_code == 409 and r.json()["error"]["code"] == "PROPOSAL_CHANGED"
    assert ok(client.get(url(drawing)))["revision"] == plan["revision"]


def test_the_history_tells_what_is_meant_and_is_trimmed_oldest_first(client, drawing, shop, model):
    plan = create(client, drawing, shop)
    drill = step(plan, "F1.2")
    no, code = drill["step_no"], drill["tool"]["tool_code"]
    history = [{"user": f"old question {i}", "reply": "x" * 1000} for i in range(3)] + [
        {"user": f"which tool on step {no}?", "reply": f"Step {no} uses {code}."}
    ]
    # the model names the history's tool without looking it up: turned down
    model.replies = [say(f"Step {no} uses {code}.")]
    body = {"version": 1, "message": "and is that one free?", "history": history}
    out = ok(client.post(url(drawing, "/chat/converse"), json=body))
    assert out["status"] == "checks_failed" and out["facts"] == []
    turn = model.seen[0][1][0][1]
    assert f"Step {no} uses {code}." in turn and "old question 0" not in turn
    assert "old question 1" in turn  # 3000 characters: only the oldest is left out
    # looked up again, it passes
    model.replies = [lookups(("get_step", {"step": no})), say(f"Step {no} uses {code}.")]
    out = ok(client.post(url(drawing, "/chat/converse"), json=body))
    assert out["status"] == "answered"
    # at most 6 turns, each checked
    for bad in ([{"user": "q", "reply": "r"}] * 7, [{"user": "", "reply": "r"}],
                [{"user": "q", "reply": "r" * 1501}], [{"user": "q", "extra": 1}]):  # fmt: skip
        r = client.post(url(drawing, "/chat/converse"),
                        json={"version": 1, "message": "hi", "history": bad})  # fmt: skip
        assert r.status_code == 422


# ── F5c review 2: code writes proposals and lists; one review item; combining steps ────────
def test_a_proposal_is_said_by_code_and_a_step_never_uses_a_proposed_tool(
    client, drawing, db, shop, model
):
    plan = create(client, drawing, shop)
    drill = step(plan, "F1.2")
    no, now = drill["step_no"], drill["tool"]["tool_code"]
    drills = [o["tool"]["tool_code"] for o in options(client, drawing, 1, "F1.2")]
    own(db, shop, drills[1], 1, 1)
    want = [f"Proposed: change step {no} from {now} to {drills[1]}.",
            "Nothing changes until you accept."]  # fmt: skip
    model.replies = [
        lookups(("propose_tool", {"step": no, "tool_code": drills[1]})),
        say(f"Step {no} could use {drills[1]}. Nothing is changed until you accept the proposal."),
    ]
    out = converse(client, drawing, f"use {drills[1]}")
    assert out["status"] == "answered" and out["reply"] == f"Step {no} could use {drills[1]}."
    assert out["code_lines"] == want and out["answer"]["proposal"]
    # the model says the step uses the proposed tool: turned down; code still says the proposal
    model.replies = [
        lookups(("propose_tool", {"step": no, "tool_code": drills[1]})),
        say(f"Step {no} uses {drills[1]}, which has status ready."),
    ]
    out = converse(client, drawing, f"use {drills[1]}")
    assert out["status"] == "checks_failed" and out["reply"] is None
    assert out["code_lines"] == want and out["answer"]["proposal"]


def test_other_tools_say_how_they_differ(client, drawing, shop, model):
    plan = create(client, drawing, shop)
    drill = step(plan, "F1.2")
    no, now = drill["step_no"], drill["tool"]["tool_code"]
    model.replies = [lookups(("tool_options", {"step": no})), say("Here they are.")]
    out = converse(client, drawing, "other drills?")
    alts = [f for f in out["facts"] if f.startswith("Alternative ")]
    assert alts and all(
        f" How it differs from {now}: " in a or f"lists no difference from {now}" in a for a in alts
    )


def test_one_review_item_is_looked_up_by_its_number_and_the_fallback_shows_only_it(
    client, drawing, shop, model
):
    plan = create(client, drawing, shop)
    items = ok(client.get(url(drawing)))["review_items"]
    assert len(items) >= 2
    r2 = items[1]
    model.replies = [lookups(("review_item", {"item": "r2"})), say("Here it is.")]
    out = converse(client, drawing, "explain R2")
    assert out["looked_up"] == ["review item R2"]
    assert out["facts"][0].startswith("Review item R2 (") and out["facts"][0].endswith(r2["text"])
    # out of range: told back
    model.replies = [lookups(("review_item", {"item": "R99"})), say("ok")]
    converse(client, drawing, "explain R99")
    assert results(model.seen[-1][1])["review_item"] == {
        "error": f"This plan has review items R1 to R{len(items)}."
    }
    # the model looks everything up and never answers: only R2 is shown, never the whole list
    model.replies = [lookups(("review_items", {})), lookups(("plan_overview", {})),
                     lookups(("review_items", {})), lookups(("plan_overview", {}))]  # fmt: skip
    out = converse(client, drawing, "explain me R2 / what is missing there?")
    assert out["status"] == "no_answer"
    assert out["facts"] and all("R2" in f for f in out["facts"])
    assert out["short"] == out["facts"][: assistant.SHORT_LINES]
    # busy: code looks the item up itself
    model.replies = [busy(503)]
    out = converse(client, drawing, "what is R2 about?")
    assert out["status"] == "model_busy" and out["looked_up"] == ["review item R2"]
    assert out["facts"][0].startswith("Review item R2 (")
    assert len(plan["plan"]["steps"]) > 0


def test_the_list_of_review_items_is_complete_and_written_by_code(client, drawing, shop, model):
    create(client, drawing, shop)
    items = ok(client.get(url(drawing)))["review_items"]
    model.replies = [lookups(("review_items", {})), say("There are some review items: R1 and R2.")]
    out = converse(client, drawing, "what do I need to check before approving?")
    assert out["status"] == "answered" and out["reply"] is None  # its partial list is dropped
    assert out["code_lines"][0] == f"The {len(items)} review items to check before approving:"
    assert len(out["code_lines"]) == len(items) + 1
    for i, (line, item) in enumerate(zip(out["code_lines"][1:], items, strict=True), 1):
        assert line.startswith(f"R{i} (") and line.endswith(item["text"])
    model.replies = [lookups(("review_items", {})), say(f"There are {len(items)} items to check.")]
    out = converse(client, drawing, "what do I need to check before approving?")
    assert out["reply"] == f"There are {len(items)} items to check."


def test_the_overview_has_the_setup_order_and_its_review_items(client, drawing, shop, model):
    create(client, drawing, shop)
    items = ok(client.get(url(drawing)))["review_items"]
    model.replies = [lookups(("plan_overview", {})), say("ok")]
    out = converse(client, drawing, "what is the order of setups and why?")
    assert "The setups, in the plan's order:" in out["facts"]
    for i, item in enumerate(items, 1):
        if item["where"].split(":")[0] in ("plan", "setup", "part_model"):
            assert any(f.startswith(f"Review item R{i} (") for f in out["facts"])


def test_code_writes_the_whole_combine_answer_and_never_claims_a_merge(
    client, drawing, shop, model
):
    plan = create(client, drawing, shop)
    steps = plan["plan"]["steps"]
    want = ["The plan's data has no rule for merging steps."]
    for s in steps:
        if s["optional"]:
            hint = s["hint"] or s["note"]
            want.append(
                f"Step {s['step_no']} is marked optional." + (f" Its note: {hint}" if hint else "")
            )
    if len(want) == 1:
        want.append("No step of this plan is marked optional.")
    groups: dict[tuple, list[str]] = {}
    for s in steps:
        if s["tool"] and s["setup_no"] is not None:
            key = (s["setup_no"], s["tool"]["tool_code"], (s["partner"] or {}).get("tool_code"))
            groups.setdefault(key, []).append(str(s["step_no"]))
    shared = [(k, g) for k, g in groups.items() if len(g) > 1]
    for (setup, tool, partner), g in shared:
        with_ = f" with {partner}" if partner else ""
        both = "both" if len(g) == 2 else "all"
        want.append(
            f"Steps {', '.join(g[:-1])} and {g[-1]} are in setup {setup} and {both} use {tool}{with_}."
        )
    if not shared:
        want.append("No two steps in the same setup use the same tool.")
    model.replies = [lookups(("combine_steps", {})), say("Steps 10 and 20 could be combined.")]
    out = converse(client, drawing, "any steps that can be combined?")
    assert out["code_lines"] == want and out["reply"] is None and out["short"] == []
    assert not any(w in line.lower() for line in want for w in ("combin", "merge them", "merged"))
    # the model's reply is never shown, even when it passes the checks
    model.replies = [lookups(("combine_steps", {})), say("Here is what the plan's data says.")]
    out = converse(client, drawing, "any steps that can be combined?")
    assert out["status"] == "answered" and out["reply"] is None and out["code_lines"] == want
    # no answer from the model: code's lines are still the answer
    model.replies = [lookups(("combine_steps", {}))] * 4
    out = converse(client, drawing, "any steps that can be combined?")
    assert out["status"] == "no_answer" and out["code_lines"] == want and out["short"] == []
    a, b = steps[0]["step_no"], steps[1]["step_no"]
    model.replies = [lookups(("combine_steps", {})), say(f"Steps {a} and {b} can be combined.")]
    out = converse(client, drawing, "any steps that can be combined?")
    assert out["status"] == "checks_failed" and out["code_lines"] == want
