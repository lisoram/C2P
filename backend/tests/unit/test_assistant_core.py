"""
The assistant core (Module 4 Phase F5) with a stand-in model: the call limit, the lookups run
by code (unknown names, refused arguments, too many at once), the checks against this
message's facts only, busy / unavailable / unreadable replies, the time limit, and logging
without text. Also the plan's checks (process_plan/assistant.check): the F3 checks and the
pairing of tools and statuses with the step a sentence names. No model is called.
"""

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.core.errors import AppError
from app.services.assistant import core
from app.services.assistant.core import Fact, Found, Lookup, ModelReply
from app.services.process_plan import assistant


def run(coro):
    return asyncio.run(coro)


class Script:
    """A stand-in model: returns (or raises, or computes from the transcript) its replies in
    order, and records what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.seen = []

    async def __call__(self, system, transcript, lookups):
        self.seen.append((system, list(transcript), [lk.name for lk in lookups]))
        r = self.replies.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r(transcript) if callable(r) else r


def lookup(name, facts=(), error=None, raises=None, payload=None):
    async def go(args):
        if raises is not None:
            raise raises
        return Found([Fact(t, a) for t, a in facts], payload=payload, error=error)

    return Lookup(name, f"the {name}", {"type": "object", "properties": {}}, go,
                  lambda a: f"{name} {a.get('step', '')}".strip())  # fmt: skip


def calls(*names):
    return ModelReply(None, [(n, {}) for n in names])


def say(text):
    return ModelReply(text, [])


def no_problems(text, facts):
    return []


STEP_30 = lookup(
    "get_step", [("Step 30: drill, for hole A; tool DR-A-1; status ready.", "step 30")]
)


# ── the loop ─────────────────────────────────────────────────────────────────
def test_the_model_answers_from_the_lookups_code_ran():
    model = Script(calls("get_step"), say("Step 30 uses DR-A-1."))
    seen = []

    def checker(text, facts):
        seen.append((text, [f.text for f in facts]))
        return []

    out = run(core.converse(model, "SYSTEM", "which tool on 30?", [STEP_30], checker))
    assert (out.status, out.text, out.calls) == ("answered", "Step 30 uses DR-A-1.", 2)
    assert seen == [
        ("Step 30 uses DR-A-1.", ["Step 30: drill, for hole A; tool DR-A-1; status ready."])
    ]
    assert [(u.name, u.label, u.error) for u in out.used] == [("get_step", "get_step", None)]
    _, transcript, offered = model.seen[1]
    assert offered == ["get_step"]
    assert [k for k, _ in transcript] == ["user", "model", "results"]
    assert transcript[2][1] == [("get_step", {"facts": [out.facts[0].text]})]
    assert "which tool on 30?" in transcript[0][1] and model.seen[0][0] == "SYSTEM"


def test_unknown_refused_failing_and_extra_lookups_are_told_back_not_run():
    ran = []

    async def counted(args):
        ran.append(args)
        return Found([Fact("a fact")])

    ok = Lookup("ok", "", {}, counted, lambda a: "ok")
    refused = lookup("refused", error="step must be one of 10, 20")
    app_error = lookup(
        "app_error", raises=AppError(404, "STEP_NOT_FOUND", "This plan has no step 99.")
    )
    broken = lookup("broken", raises=RuntimeError("secret detail"))
    model = Script(
        ModelReply(None, [("nope", {}), ("refused", {}), ("app_error", {}), ("broken", {}),
                          ("ok", {})]),  # the fifth is one too many
        ModelReply(None, [("ok", {"step": 1})]),
        say("Done."),
    )  # fmt: skip
    out = run(core.converse(model, "S", "m", [ok, refused, app_error, broken], no_problems))
    assert out.status == "answered" and out.calls == 3
    results = dict(model.seen[1][1][2][1])
    assert results["nope"] == {"error": "unknown lookup nope"}
    assert results["refused"] == {"error": "step must be one of 10, 20"}
    assert results["app_error"] == {"error": "This plan has no step 99."}
    assert results["broken"] == {"error": "the lookup failed"}  # never the exception's text
    assert results["ok"] == {"error": "too many lookups at once"}
    assert ran == [{"step": 1}]  # only the second call's lookup was run
    assert [f.text for f in out.facts] == ["a fact"]
    assert out.log()["refused_lookups"] == 5


def test_a_model_that_keeps_asking_for_lookups_stops_at_the_call_limit():
    model = Script(*[calls("get_step")] * 4, say("never"))
    out = run(core.converse(model, "S", "m", [STEP_30], no_problems))
    assert (out.status, out.calls, out.text) == ("no_answer", 4, None)
    # the last call's lookups are still run: what they find (a proposal too) is shown
    assert len(model.seen) == 4 and len(out.used) == 4
    assert len(out.facts) == 4


def test_a_reply_that_fails_the_checks_is_not_shown():
    model = Script(calls("get_step"), say("Step 30 uses DR-Z-9."))
    out = run(core.converse(model, "S", "m", [STEP_30], assistant.check))
    assert out.status == "checks_failed" and out.text is None
    assert {(p.kind, p.token) for p in out.problems} >= {("tool_code", "DR-Z-9"),
                                                         ("unsupported", "DR-Z-9")}  # fmt: skip
    assert out.facts  # shown instead, shortened by the module


def busy(code):
    from google.genai import errors

    cls = errors.ClientError if code < 500 else errors.ServerError
    return cls(code, {"error": {"message": "the message text", "status": "X"}})


@pytest.mark.parametrize(
    ("raised", "status", "error_type", "code"),
    [
        (busy(429), "model_busy", "ClientError", 429),
        (busy(503), "model_busy", "ServerError", 503),
        (busy(400), "model_unavailable", "ClientError", 400),
        (ConnectionError("no network"), "model_unavailable", "ConnectionError", None),
        (core.ReplyFailed("empty reply"), "not_read", "ReplyFailed", None),
    ],
)
def test_model_failures_are_named_by_type_and_status_code_only(raised, status, error_type, code):
    out = run(core.converse(Script(raised), "S", "m", [STEP_30], no_problems))
    assert (out.status, out.failure.error_type, out.failure.status_code) == (
        status,
        error_type,
        code,
    )
    log = json.dumps(out.log())
    assert "the message text" not in log and "no network" not in log


def test_an_empty_reply_is_not_read():
    out = run(core.converse(Script(say("  ")), "S", "m", [STEP_30], no_problems))
    assert out.status == "not_read"


def test_a_slow_call_is_stopped_at_the_call_limit():
    async def slow(system, transcript, lookups):
        await asyncio.sleep(1)

    out = run(core.converse(slow, "S", "m", [STEP_30], no_problems, call_limit_s=0.05))
    assert (out.status, out.failure.error_type) == ("model_unavailable", "TimeoutError")


def test_the_total_limit_ends_the_message():
    async def slowish(system, transcript, lookups):
        await asyncio.sleep(0.06)
        return calls("get_step")

    out = run(core.converse(slowish, "S", "m", [STEP_30], no_problems, total_limit_s=0.1,
                            call_limit_s=1))  # fmt: skip
    assert out.status in ("no_answer", "model_unavailable") and out.calls == 2


def test_the_history_is_sent_only_to_work_out_what_the_user_means():
    """History is marked as not a source of facts, and what it says is not a fact: a reply
    that names a tool only the history named fails the checks."""
    history = [("which tool on step 30?", "Step 30 uses DR-A-1.")]
    model = Script(say("It uses DR-A-1."))
    out = run(core.converse(model, "S", "and that one?", [STEP_30], assistant.check, history))
    turn = model.seen[0][1][0][1]
    assert "never a source of facts" in turn and "Step 30 uses DR-A-1." in turn
    assert turn.index("EARLIER IN THIS CHAT") < turn.index("USER MESSAGE") < turn.index("that one?")
    assert out.status == "checks_failed" and out.facts == []
    assert ("unsupported", "DR-A-1") in {(p.kind, p.token) for p in out.problems}


def test_the_log_has_no_text():
    model = Script(calls("get_step"), say("Step 30 uses DR-A-1, which is ready."))
    out = run(core.converse(model, "S", "my secret words", [STEP_30], assistant.check))
    assert out.status == "answered"
    log = json.dumps(out.log())
    assert "secret" not in log and "DR-A-1" not in log and "drill" not in log
    assert out.log()["lookups"] == ["get_step"]


# ── the plan's checks: pairing ───────────────────────────────────────────────
FACTS = [
    Fact("Step 30: drill, for hole A; tool DR-A-1; status ready.", "step 30"),
    Fact("Alternative 1 for step 30: DR-B-2, status waiting (owned, none free now).", "step 30"),
    Fact("Step 40: tap, for hole A; tool TAP-M8; status not owned (outsource).", "step 40"),
    Fact("Step 50: drill, for hole B; tool DR-A-1; status ready.", "step 50"),
    Fact("Plan version 1 is draft; shop S1; material steel."),
]


def problems(text, facts=FACTS):
    return {(p.kind, p.token) for p in assistant.check(text, facts)}


def test_a_tool_or_status_with_its_own_step_passes():
    assert problems("Step 30 uses DR-A-1, which is ready.") == set()
    assert problems("Step 40 uses TAP-M8, which the shop does not own: it is outsourced.") == set()
    assert problems("Steps 30 and 50 both use DR-A-1.") == set()
    assert problems("For step 30, DR-B-2 is waiting.") == set()


def test_a_tool_or_status_named_with_another_step_fails():
    assert problems("Step 40 uses DR-B-2.") == {("pairing", "DR-B-2 @ step 40")}
    assert ("pairing", "ready @ step 40") in problems("Step 40 is ready.")


def test_a_sentence_without_a_step_must_not_fit_another_step():
    assert problems("TAP-M8 is the tap.") == set()  # only step 40 has it
    assert problems("It uses DR-A-1.") == {("ambiguous", "DR-A-1")}  # steps 30 and 50
    assert problems("The tool is ready.") == {("ambiguous", "ready")}
    assert problems("The tap is not owned.") == set()  # only step 40 is outsource


def test_a_status_named_with_a_tool_must_be_that_tool_s():
    assert ("pairing", "waiting with DR-A-1") in problems("Step 30 uses DR-A-1, which is waiting.")
    assert problems("Step 30 could use DR-B-2, which is ready.") >= {
        ("pairing", "ready with DR-B-2")
    }


def test_items_not_in_the_facts_are_unsupported():
    assert ("unsupported", "EM-X-1") in problems("Step 30 could use EM-X-1.")
    assert ("unsupported", "needs_review") in problems("Step 30 needs review.")


def test_document_level_facts_pass_with_any_step():
    facts = [Fact("Tools: DR-A-1 is used.", None), Fact("Step 30: drill.", "step 30")]
    assert problems("Step 30 uses DR-A-1.", facts) == set()


def test_step_references_are_read_in_lists():
    assert assistant.anchors_in("Steps 30, 40 and 50 are drills; step 60 is not.") == {
        "step 30", "step 40", "step 50", "step 60"
    }  # fmt: skip
    assert assistant.items_in("DR-A-1 is not owned; TAP-M8 is waiting.") == {
        "DR-A-1", "TAP-M8", "outsource", "waiting"
    }  # fmt: skip


def test_the_f3_checks_still_apply():
    got = problems("Step 30 uses DR-A-1, which is cheaper and takes 5 minutes.")
    assert {"forbidden_word", "number"} <= {k for k, _ in got}


# ── what is shown without a reply ────────────────────────────────────────────
def test_the_short_form_leaves_out_long_lines_and_counts_the_rest():
    lines = ["Not used: x.", "Of the tools the search finds, 3 fit."] + [
        f"Fact {i}." for i in range(7)
    ]
    out = assistant.short(lines)
    assert out[:5] == [f"Fact {i}." for i in range(5)]
    assert out[5] == "… and 2 more (Show details)."


def test_the_step_a_message_names():
    p = SimpleNamespace(
        doc=SimpleNamespace(steps=[SimpleNamespace(step_no=n) for n in (10, 20, 30)])
    )
    assert assistant.named_step("why step 20?", p).step_no == 20
    assert assistant.named_step("step 20 or 30", p) is None
    assert assistant.named_step("an M6 tap", p) is None
    assert assistant.named_step("hello", p) is None


# ── the Gemini call (a fake client: no network) ──────────────────────────────
def test_the_gemini_call_offers_the_lookups_and_reads_function_calls(monkeypatch):
    from google.genai import types

    from app.core import gemini as gemini_core
    from app.services.assistant.gemini import gemini_model

    sent = []
    replies = [
        types.Content(role="model", parts=[
            types.Part(function_call=types.FunctionCall(name="get_step", args={"step": 30}))
        ]),
        types.Content(role="model", parts=[
            types.Part(text="thinking", thought=True), types.Part(text="Step 30 uses DR-A-1."),
        ]),
        None,
    ]  # fmt: skip

    async def generate_content(model, contents, config):
        sent.append((model, contents, config))
        content = replies.pop(0)
        candidates = [types.Candidate(content=content)] if content is not None else []
        return types.GenerateContentResponse(candidates=candidates)

    fake = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(
        generate_content=generate_content)))  # fmt: skip
    monkeypatch.setattr(gemini_core, "get_gemini_client", lambda: fake)
    call = gemini_model("a-model", "test")

    first = run(call("SYSTEM", [("user", "which tool on 30?")], [STEP_30]))
    assert (first.text, first.calls) == (None, [("get_step", {"step": 30})])
    model_name, contents, config = sent[0]
    assert model_name == "a-model" and contents[0].parts[0].text == "which tool on 30?"
    assert config.system_instruction == "SYSTEM" and config.temperature == 0
    (decl,) = config.tools[0].function_declarations
    assert (decl.name, decl.parameters_json_schema) == ("get_step", STEP_30.parameters)
    assert config.automatic_function_calling.disable is True

    transcript = [("user", "q"), ("model", first), ("results", [("get_step", {"facts": ["f"]})])]
    second = run(call("SYSTEM", transcript, [STEP_30]))
    assert (second.text, second.calls) == ("Step 30 uses DR-A-1.", [])  # never the thought
    contents = sent[1][1]
    assert contents[1] is first.raw  # the model's turn as it sent it
    response = contents[2].parts[0].function_response
    assert (contents[2].role, response.name, response.response) == (
        "user", "get_step", {"facts": ["f"]}
    )  # fmt: skip

    with pytest.raises(core.ReplyFailed):
        run(call("SYSTEM", [("user", "q")], [STEP_30]))


# ── F5b: use_tool and the history ────────────────────────────────────────────
def test_use_tool_needs_one_step_and_a_tool_code_and_the_reading_never_picks_it():
    from pydantic import ValidationError

    from app.schemas.process_plan_chat import ChatAsk, ChatReading

    ok = ChatAsk(version=1, question="use_tool", step_keys=["F1.2"], tool_code="DR-A-1")
    assert ok.tool_code == "DR-A-1"
    for bad in (
        {"question": "use_tool", "step_keys": ["F1.2"]},
        {"question": "use_tool", "tool_code": "DR-A-1"},
        {"question": "use_tool", "step_keys": ["F1.1", "F1.2"], "tool_code": "DR-A-1"},
        {"question": "prefer", "prefer": "coated", "tool_code": "DR-A-1"},
    ):
        with pytest.raises(ValidationError):
            ChatAsk(version=1, **bad)
    with pytest.raises(ValidationError):  # F2's reading is unchanged: the fixed questions only
        ChatReading(kind="question", question="use_tool")


def test_the_history_keeps_the_newest_turns_within_the_limit():
    from app.schemas.process_plan_chat import HISTORY_CHARS, ChatConverse

    turns = [{"user": f"q{i}", "reply": "r" * 990} for i in range(4)]  # 992 each
    kept = assistant.history_of(ChatConverse(version=1, message="m", history=turns))
    assert [u for u, _ in kept] == ["q1", "q2", "q3"]
    assert sum(len(u) + len(r) for u, r in kept) <= HISTORY_CHARS
    assert assistant.history_of(ChatConverse(version=1, message="m")) == []


# ── F5c review: no claim about a step the plan does not have ─────────────────
VIEW = assistant.View([10, 20, 30], {"step 10": set(), "step 20": set(), "step 30": {"DR-A-1"}})


@pytest.mark.parametrize(
    "text",
    [
        "This plan has no step 999.",
        "Step 999 does not exist.",
        "There is no such step 999; its steps are numbered 10 to 30.",
        "Step 999 isn't in this plan.",
        "The plan doesn't have a step 999.",
    ],
)
def test_saying_a_step_does_not_exist_passes(text):
    facts = [Fact("This plan has no step 999; its steps are numbered 10 to 30.")]
    assert assistant.check(text, facts, VIEW) == []


@pytest.mark.parametrize(
    "text",
    [
        "Step 999 is a drill.",
        "Step 999 uses DR-A-1.",
        "This plan has no step 999, and step 999 is ready.",
        "Steps 30 and 999 are drills.",
    ],
)
def test_anything_else_about_a_step_the_plan_does_not_have_fails(text):
    facts = [
        Fact("This plan has no step 999; its steps are numbered 10 to 30."),
        Fact("Step 30: drill, for hole A; tool DR-A-1; status ready.", "step 30"),
    ]
    got = {(p.kind, p.token) for p in assistant.check(text, facts, VIEW)}
    assert ("no_such_step", "step 999") in got


# ── F5c review 2: a step uses only its tool now; steps of the sentence before; no merging ───
PLAN = assistant.View(
    [10, 30, 40, 80],
    {"step 10": {"EM-HM-2F-08.00"}, "step 30": {"DRL-HM-5XD-06.60"},
     "step 40": {"EM-HM-2F-08.00"}, "step 80": {"DRL-HM-3XD-05.00"}},
)  # fmt: skip
TOOL_FACTS = [
    Fact("Step 10: roughing; tool EM-HM-2F-08.00 (end mill); status ready.", "step 10"),
    Fact("Step 30: drilling; tool DRL-HM-5XD-06.60 (drill); status ready.", "step 30"),
    Fact("Step 40: finishing; tool EM-HM-2F-08.00 (end mill); status ready.", "step 40"),
    Fact("Step 80 uses DRL-HM-3XD-05.00 now, status ready.", "step 80"),
    Fact("Alternative 1 for step 80: DRL-HM-5XD-05.00 (drill), status ready.", "step 80"),
]


def claims(text):
    return {(p.kind, p.token) for p in assistant.check(text, TOOL_FACTS, PLAN)}


@pytest.mark.parametrize(
    "text",
    [
        "Step 80 uses DRL-HM-3XD-05.00.",
        "Step 80 could use DRL-HM-5XD-05.00 instead.",
        "Step 80 uses DRL-HM-3XD-05.00 and could also use DRL-HM-5XD-05.00, which is ready.",
        "Steps 10 and 40 use EM-HM-2F-08.00.",
        "EM-HM-2F-08.00 is used in steps 10 and 40.",
        "Steps 10 and 40 use EM-HM-2F-08.00. Both are ready.",
        "Step 30 uses DRL-HM-5XD-06.60 and step 40 uses EM-HM-2F-08.00.",
        "The rules do not say that any steps can be combined.",
    ],
)
def test_true_tool_claims_pass(text):
    assert claims(text) == set()


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("Step 80 uses DRL-HM-5XD-05.00, which has status ready.",
         ("not_current", "DRL-HM-5XD-05.00 @ step 80")),
        ("Step 80 will use DRL-HM-5XD-05.00.", ("not_current", "DRL-HM-5XD-05.00 @ step 80")),
        ("Step 80 is changed to DRL-HM-5XD-05.00.", ("not_current", "DRL-HM-5XD-05.00 @ step 80")),
        ("The tool of step 80 is DRL-HM-5XD-05.00.", ("not_current", "DRL-HM-5XD-05.00 @ step 80")),
        ("Steps 10 and 30 use EM-HM-2F-08.00.", ("not_current", "EM-HM-2F-08.00 @ step 30")),
        ("EM-HM-2F-08.00 is used in steps 10 and 30.", ("not_current", "EM-HM-2F-08.00 @ step 30")),
        ("For step 80, it now uses DRL-HM-5XD-05.00.", ("not_current", "DRL-HM-5XD-05.00 @ step 80")),
        ("Steps 10 and 40 can be combined.", ("merge_claim", "combined")),
        ("Step 10 and step 40 could be merged into one step.", ("merge_claim", "merged")),
    ],
)  # fmt: skip
def test_false_tool_claims_and_merge_claims_fail(text, problem):
    assert problem in claims(text)


def test_a_sentence_without_a_step_is_about_the_steps_before_it():
    facts = TOOL_FACTS + [Fact("Step 80: drilling; status waiting.", "step 80")]
    assert assistant.check("Step 30 uses DRL-HM-5XD-06.60. It is ready.", facts, PLAN) == []
    got = {(p.kind, p.token) for p in assistant.check("Step 30 is drilling. It is waiting.",
                                                      facts, PLAN)}  # fmt: skip
    assert ("pairing", "waiting @ step 30") in got  # not moved to step 80
    assert ("ambiguous", "ready") in claims("The tool is ready.")  # nothing before it


def test_the_proposal_is_written_by_code():
    def row(no, old, new, old_p=None, new_p=None):
        return SimpleNamespace(step_no=no, old_tool=old, old_partner=old_p, new_tool=new,
                               new_partner=new_p)  # fmt: skip

    one = SimpleNamespace(proposal=SimpleNamespace(
        rows=[row(80, "DRL-HM-3XD-05.00", "DRL-HM-5XD-05.00")], creates_version=None, version=7))  # fmt: skip
    assert assistant.proposal_lines(one) == [
        "Proposed: change step 80 from DRL-HM-3XD-05.00 to DRL-HM-5XD-05.00.",
        "Nothing changes until you accept.",
    ]
    two = SimpleNamespace(proposal=SimpleNamespace(
        rows=[row(50, "A-1", "B-1"), row(110, "C-1", "D-1", "H-1", "H-2")], creates_version=8,
        version=7))  # fmt: skip
    assert assistant.proposal_lines(two) == [
        "Proposed: change step 50 from A-1 to B-1 and step 110 from C-1 + H-1 to D-1 + H-2.",
        "Nothing changes until you accept.",
        "Accepting creates draft v8; v7 is not changed.",
    ]
    many = SimpleNamespace(proposal=SimpleNamespace(
        rows=[row(n, "A-1", "B-1") for n in (10, 20, 30, 40)], creates_version=None, version=1))  # fmt: skip
    assert assistant.proposal_lines(many)[0] == (
        "Proposed: change the tools of 4 steps, as the table shows."
    )
    assert (
        assistant.without_code_sentences(
            "Step 80 could use X-1. Nothing is changed until you accept the proposal."
        )
        == "Step 80 could use X-1."
    )
    assert (
        assistant.without_code_sentences("Nothing is changed until you accept the proposal.")
        is None
    )


def test_how_an_alternative_differs_comes_from_the_tool_data_only():
    from decimal import Decimal

    cur = SimpleNamespace(type_name="Solid drill", tool_type="DRILL")
    alt = SimpleNamespace(type_name="Solid drill", tool_type="DRILL")
    cs = {"origin": "generic_standard", "substrate_code": "HM", "coating": None, "nof": 2,
          "depth_ratio_max": Decimal(3), "lu_mm": Decimal("28.0"), "coolant_through": False}  # fmt: skip
    als = {**cs, "substrate_code": "HSS-E", "depth_ratio_max": Decimal(10),
           "lu_mm": Decimal("52.5"), "coolant_through": True}  # fmt: skip
    assert assistant.differences(cur, cs, alt, als) == [
        "substrate HSS-E (now HM)",
        "depth up to 10 × diameter (now 3 × diameter)",
        "usable length 52.5 mm (now 28 mm)",
        "coolant through yes (now no)",
    ]
    assert assistant.differences(cur, cs, alt, dict(cs)) == []


@pytest.mark.parametrize(
    "text",
    [
        # the F5d reply (C18)
        "Step 70 is waiting for a tool because it has status waiting, meaning owned and free now.",
        "Step 70 is waiting, which means one is free now.",
        "Step 70 is waiting because the shop does not own the tool.",
        "Step 30 is ready, meaning it is owned but none are free now.",
        "Step 30 has status ready, although the tool is not owned.",
        "Step 90 has status outsource, meaning the shop owns it.",
    ],
)
def test_a_status_given_the_wrong_meaning_fails(text):
    assert [p.kind for p in assistant.status_meanings(text, [])] == ["status_meaning"]


@pytest.mark.parametrize(
    "text",
    [
        "Step 80 has status waiting because it is owned but none are free now.",
        "Step 80 is waiting until one is free.",
        "Step 80 is waiting; DRL-HM-5XD-05.00 is free now.",
        "Step 80 is waiting, but it could use a free tool.",
        "Step 80 is waiting, and step 30 is ready and free now.",
        "Step 30 is ready because it is owned and free now.",
        "Step 30 is not ready because none are free.",
        "Step 90 has status not owned (outsource).",
        "Step 90 is outsourced because no tool the shop owns fits this step.",
        "Step 90 has status outsource, so an owned tool could be used.",
        "Step 140 could use TAP-SP-M8 with status ready, while step 90 cannot use an owned "
        "tool because no tool the shop owns fits it.",
    ],
)
def test_a_status_given_its_meaning_passes(text):
    assert assistant.status_meanings(text, []) == []


def test_a_sentence_copied_from_a_lookup_keeps_its_status_words():
    line = "Step 1 is waiting and free now."
    assert assistant.status_meanings(line, [Fact(line)]) == []


@pytest.mark.parametrize("words", ["thread", "threads", "tapping", "tap steps", "threaded"])
def test_a_thread_search_finds_threading_and_tapping(words):
    for line in (
        "Step 140: tapping (cutting tap), for F6 · M8x1.25-6H tapped hole x3; no tool chosen.",
        "Step 90: external thread turning, for F5 · M24x3-6g outer thread; no tool chosen.",
    ):
        assert assistant.line_matches(words, line)
    assert not assistant.line_matches(words, "Step 10: facing, for F1 · turned face Ø50.")


def test_other_searches_still_match_the_words_as_written():
    line = "Step 140: tapping (cutting tap), for F6; tool TAP-SF-M8."
    assert assistant.line_matches("tap-sf-m8", line)
    assert not assistant.line_matches("external thread", line)
