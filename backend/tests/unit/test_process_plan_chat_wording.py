"""
Module 4, Phase F3 (agreed 25 Dec 2026): the model words the chat's answer from what the code
answered. The wording is shown next to the code's answer, only after the checks: tool codes
and numbers must be in what it was sent; no cost, time, speed or "saved / changed" words but
in a sentence copied word for word; English; short. A failure, a rate limit or a time-out
gives the code's answer with a note saying which. The wording model is injected (no call).
"""

import asyncio
import logging
import uuid
from types import SimpleNamespace

import pytest

from app.schemas.process_plan_chat import ChatAsk, ChatUnderstand
from app.services.process_plan import chat_wording
from app.services.process_plan.chat_service import PlanChatService
from app.services.process_plan.chat_wording import Problem, check
from tests.unit.test_process_plan_chat_reading import api_error, reading, stub, three_steps

LINES = [
    "Avoid outsourcing",
    "2 steps use a tool the shop does not own.",
    "Step 10: OD rough turning, for the Ø20 diameter.",
    "The insert has nose radius 0.40 mm.",
    "This is a count of tools, not a time or cost estimate.",
    (
        "Proposed for step 30 (OD rough turning): now INS-R + HLD-R, status outsource; proposed "
        "INS-M + HLD-R, status ready."
    ),
]


# ── the checks ───────────────────────────────────────────────────────────────
def test_a_faithful_wording_passes():
    text = (
        "Two steps use a tool the shop does not own. For step 30, INS-M with HLD-R is "
        "proposed in place of INS-R, and it is ready. The insert's nose radius is 0.4 mm."
    )
    assert check(text, LINES) == []


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("Step 30 can take INS-X with HLD-R.", Problem("tool_code", "INS-X")),
        ("Step 40 gets INS-M.", Problem("number", "40")),
        ("The nose radius is 0.8 mm.", Problem("number", "0.8")),
        ("Three steps use a tool the shop does not own.", Problem("number", "three")),
        ("INS-M is cheaper.", Problem("forbidden_word", "cheaper")),
        ("Run step 10 at a lower rpm.", Problem("forbidden_word", "rpm")),
        ("The insert costs ₹ 400.", Problem("forbidden_word", "costs")),
        ("Step 30 was changed to INS-M.", Problem("forbidden_word", "changed")),
        ("The proposal is saved.", Problem("forbidden_word", "saved")),
        ("This saves machining time.", Problem("forbidden_word", "time")),
        ("स्टेप 30 के लिए INS-M.", Problem("not_english", "कटपलसे")),
        ("", Problem("empty")),
    ],
)
def test_each_check_turns_the_wording_down(text, problem):
    problems = check(text, LINES)
    assert problem.kind in {p.kind for p in problems}
    if problem.token is not None and problem.kind != "not_english":
        assert problem in problems


def test_a_forbidden_word_passes_only_in_a_sentence_copied_word_for_word():
    assert check("This is a count of tools, not a time or cost estimate.", LINES) == []
    assert check("this is a count of  tools, not a time or cost estimate", LINES) == []
    assert check("This is not a time or cost estimate.", LINES) == [
        Problem("forbidden_word", "time")
    ]


def test_a_sign_or_number_word_copied_from_what_it_was_sent_passes():
    """F3 review: the "·" of a feature label and "not one that says uncoated" were turned
    down though copied; the forbidden-word rule is unchanged."""
    lines = [
        *LINES,
        "Step 50: for F3 · bore Ø51.",
        "Coated: a coating (not one that says uncoated).",
    ]
    assert check("Step 50 is for F3 · bore Ø51.", lines) == []
    assert check("A coating is listed, not one that says uncoated.", lines) == []
    assert Problem("number", "seven") in check("Seven steps are for F3 · bore Ø51.", lines)
    assert {p.kind for p in check("स्टेप 50", lines)} == {"not_english"}
    # a forbidden word still needs its whole sentence copied
    assert Problem("forbidden_word", "times") in check(
        "These are counts, not times, and a plan with fewer setups is not always faster.",
        [*LINES, "These are counts, not times. A plan with fewer setups is not always faster."],
    )


def test_a_full_stop_after_a_tool_code_is_not_part_of_it():
    """F4 review: "HM-UNCOATED." at the end of a sentence was read as an unknown code."""
    found = chat_wording.CODE.findall
    assert found("listing HM or HM-UNCOATED.") == ["HM-UNCOATED"]
    assert found("use TAP-SF-M6. Then REAM-HM-H7-10.00.") == ["TAP-SF-M6", "REAM-HM-H7-10.00"]
    assert found("EM-HM-2F-08.00 is ready") == ["EM-HM-2F-08.00"]  # a dot inside stays
    lines = ["Carbide: substrate HM or HM-UNCOATED.", "Tool: TAP-SF-M6."]
    assert check("The catalogue lists HM or HM-UNCOATED. The tool is TAP-SF-M6.", lines) == []
    assert Problem("tool_code", "TAP-SF-M8") in check("The tool is TAP-SF-M8.", lines)


def test_a_wording_that_is_too_long_is_turned_down():
    text = " ".join(["Step 10 is OD rough turning."] * 7)
    assert Problem("too_long", "7") in check(text, LINES)


def test_numbers_written_two_ways_are_the_same_and_codes_hold_no_numbers():
    assert check("The radius is 0.4 mm, as listed: 0.40 mm.", LINES) == []
    # the digits inside a tool code are not numbers of the answer
    assert chat_wording.numbers_of(["INS-CNMG120412-R-P25 on step 10"]) == {"10"}


# ── what the model is sent ───────────────────────────────────────────────────
def answer_with_proposal():
    plans, p = three_steps()
    svc = PlanChatService(plans)
    return asyncio.run(
        svc._q_avoid_outsourcing(p, ChatAsk(version=1, question="avoid_outsourcing"), p.doc.steps)
    )


def test_the_model_is_sent_only_what_the_code_answered():
    answer = answer_with_proposal()
    src = chat_wording.source("Avoid outsourcing", answer)
    assert set(src) == {"question", "answer", "more_facts", "cannot_answer", "step_notes",
                        "proposal"}  # fmt: skip
    assert src["answer"] == answer.answer
    r = answer.proposal.rows[0]
    assert src["proposal"][0] == (
        f"Proposed for step {r.step_no} ({r.operation_name}, for {r.feature_label}): now "
        f"{r.old_tool} + {r.old_partner}, status outsource (the shop does not own it); proposed "
        f"{r.new_tool} + {r.new_partner}, status ready."
    )
    assert src["proposal"][-1] == chat_wording.NOTHING_CHANGED
    assert check(chat_wording.NOTHING_CHANGED, chat_wording.source_lines(src)) == []


# ── word(): the call and its failures ────────────────────────────────────────
def worder(result):
    seen = []

    async def word(src):
        seen.append(src)
        if isinstance(result, Exception):
            raise result
        return result

    word.seen = seen
    return word


@pytest.mark.parametrize(
    ("result", "status"),
    [
        (api_error(429), "model_busy"),
        (api_error(503), "model_busy"),  # "high demand": busy, not unreachable
        (api_error(500), "model_unavailable"),
        (RuntimeError("network"), "model_unavailable"),
        (chat_wording.WordingFailed("reply fails the schema"), "not_read"),
        ("Step 40 gets INS-X.", "checks_failed"),
    ],
)
def test_no_wording_says_why_and_the_answer_stays(result, status):
    answer = answer_with_proposal()
    w = asyncio.run(chat_wording.word(worder(result), "Avoid outsourcing", answer))
    assert (w.text, w.status) == (None, status)
    if status in ("model_busy", "model_unavailable") and hasattr(result, "code"):
        assert (w.failure.error_type, w.failure.status_code) == (type(result).__name__,
                                                                 result.code)  # fmt: skip
    assert "busy" in chat_wording.WORDING_NOTES["model_busy"]


def test_a_wording_model_that_takes_too_long_gives_no_wording(monkeypatch):
    monkeypatch.setattr(chat_wording, "WORDING_TIME_LIMIT_S", 0.05)
    monkeypatch.setattr(chat_wording, "WORDING_GUARD_S", 0)

    async def slow(src):
        await asyncio.sleep(5)

    w = asyncio.run(chat_wording.word(slow, "Avoid outsourcing", answer_with_proposal()))
    assert (w.status, w.failure.error_type) == ("model_unavailable", "TimeoutError")


# ── the service: wording next to the answer ──────────────────────────────────
def service(word):
    plans, p = three_steps()
    svc = PlanChatService(plans, word)

    async def same_plan(drawing_id, version):
        return p

    svc._plan = same_plan
    return svc


def test_the_wording_is_shown_next_to_the_codes_answer_which_is_unchanged(caplog):
    caplog.set_level(logging.INFO)
    ask = ChatAsk(version=1, question="avoid_outsourcing")
    plain = asyncio.run(service(None).ask(uuid.uuid4(), ask))
    assert (plain.wording, plain.wording_status) == (None, "off")
    text = "Nothing is changed until you accept the proposal."
    worded = asyncio.run(service(worder(text)).ask(uuid.uuid4(), ask))
    assert (worded.wording, worded.wording_status, worded.wording_note) == (text, "worded", None)
    skip = {"wording": True, "wording_status": True, "proposal": {"proposal_id"}}
    # the same answer (each test plan has its own drawing id, so its own proposal id)
    assert worded.model_dump(exclude=skip) == plain.model_dump(exclude=skip)
    (r,) = [r for r in caplog.records if r.getMessage() == "plan chat worded"]
    assert (r.status, r.problems) == ("worded", [])
    assert not any(text in str(v) for v in vars(r).values())


def test_a_failed_wording_is_logged_by_kind_and_token_never_the_text(caplog):
    caplog.set_level(logging.INFO)
    text = "Step 40 gets INS-X, Ramesh."
    answer = asyncio.run(
        service(worder(text)).ask(uuid.uuid4(), ChatAsk(version=1, question="avoid_outsourcing"))
    )
    assert (answer.wording, answer.wording_status) == (None, "checks_failed")
    assert answer.wording_note == chat_wording.WORDING_NOTES["checks_failed"]
    (r,) = [r for r in caplog.records if r.getMessage() == "plan chat worded"]
    assert {"kind": "tool_code", "token": "INS-X"} in r.problems
    assert not any("Ramesh" in str(v) for v in vars(r).values())


def test_a_rate_limit_is_logged_with_its_type_and_status_code(caplog):
    caplog.set_level(logging.INFO)
    answer = asyncio.run(
        service(worder(api_error(429))).ask(uuid.uuid4(), ChatAsk(version=1, question="faster"))
    )
    assert answer.wording_status == "model_busy" and answer.answer  # the code's answer stays
    (r,) = [r for r in caplog.records if r.getMessage() == "plan chat worded"]
    assert (r.error_type, r.status_code) == ("ClientError", 429)


def test_the_users_message_is_never_sent_to_the_wording_model():
    word = worder("Nothing is changed until you accept the proposal.")
    svc = service(word)
    message = "outsource mat karo, Ramesh bhai"
    out = asyncio.run(
        svc.understand(uuid.uuid4(), ChatUnderstand(version=1, message=message),
                       stub(reading(question="avoid_outsourcing")))
    )  # fmt: skip
    assert out.answer.wording_status == "worded"
    ((src,),) = [(s,) for s in word.seen]
    assert "Ramesh" not in str(src) and "mat karo" not in str(src)


def test_accepting_never_calls_the_wording_model(monkeypatch):
    word = worder("x")
    svc = service(word)
    called = []

    async def ask(drawing_id, ask, word=True):
        called.append(word)
        raise RuntimeError("stop here")

    monkeypatch.setattr(svc, "ask", ask)
    from app.schemas.process_plan_chat import ChatAccept

    with pytest.raises(RuntimeError):
        asyncio.run(svc._accept(uuid.uuid4(), ChatAccept(version=1, question="avoid_outsourcing",
                                                         expected_revision=1, proposal_id="x"),
                                "Test User"))  # fmt: skip
    assert called == [False] and word.seen == []


# ── the Gemini call (the client faked) ───────────────────────────────────────
def test_gemini_word_makes_one_call_and_never_retries(monkeypatch):
    from app.core import gemini

    calls = []

    async def generate_content(model, contents, config):
        calls.append((model, contents, config))
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(text=reply, usage_metadata=None)

    client = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(
        generate_content=generate_content)))  # fmt: skip
    monkeypatch.setattr(gemini, "get_gemini_client", lambda: client)
    reply = '{"text": "Step 10 is OD rough turning."}'
    assert (
        asyncio.run(chat_wording.gemini_word({"question": "q"})) == "Step 10 is OD rough turning."
    )
    model, _contents, config = calls[0]
    assert model == "gemini-3.5-flash-lite"
    assert (config.temperature, config.http_options.timeout) == (0.0, 10000)  # sent to Google
    assert chat_wording.WORDING_TIME_LIMIT_S + chat_wording.WORDING_GUARD_S == 8  # our limit
    assert config.response_schema is chat_wording.ChatWording
    assert config.system_instruction == chat_wording.load_prompt()
    calls.clear()
    reply = api_error(429)
    with pytest.raises(Exception, match="429"):
        asyncio.run(chat_wording.gemini_word({"question": "q"}))
    assert len(calls) == 1  # no retry
    for reply in ('{"words": "x"}', ""):
        with pytest.raises(chat_wording.WordingFailed):
            asyncio.run(chat_wording.gemini_word({"question": "q"}))
