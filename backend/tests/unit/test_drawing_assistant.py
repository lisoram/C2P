"""
The assistant of the Verify page (app/services/drawing_assistant), with a stand-in model: the
reply's checks (a made-up number, a number put on the wrong item, an unknown item, a claim of
having changed something), the lookups on a draft, and that nothing is written. No model is
called.
"""

import asyncio
import copy

import pytest

from app.services.assistant.core import Fact, ModelReply
from app.services.drawing_assistant import assistant, checks, terms
from app.services.drawing_assistant.verification import Draft, known_ids, verification_lookups
from tests.fakes import sample_extraction


def run(coro):
    return asyncio.run(coro)


class Script:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.seen = []

    async def __call__(self, system, transcript, lookups):
        self.seen.append((system, list(transcript), [lk.name for lk in lookups]))
        return self.replies.pop(0)


def ask(reply, *calls, doc=None, confirmed=False, version=None):
    doc = doc or sample_extraction()
    lookups = verification_lookups(Draft(doc, confirmed, version))
    model = Script(ModelReply(None, list(calls)), ModelReply(reply, []))
    return run(assistant.converse(model, "question", lookups, known_ids(doc)))


def look(name, args=None, doc=None, confirmed=False, version=None):
    doc = doc or sample_extraction()
    lk = next(x for x in verification_lookups(Draft(doc, confirmed, version)) if x.name == name)
    return run(lk.run(args or {}))


def texts(found):
    return [f.text for f in found.facts]


def kinds(outcome):
    return [(p.kind, p.token) for p in outcome.problems]


D1 = ("get_item", {"item_id": "d1"})
D2 = ("get_item", {"item_id": "d2"})


# ── the checks ───────────────────────────────────────────────────────────────
def test_an_answer_from_the_data_is_shown():
    out = ask("d1 is a diameter of 20 mm with an H7 fit.", D1)
    assert (out.status, out.text) == ("answered", "d1 is a diameter of 20 mm with an H7 fit.")


def test_a_made_up_number_is_caught():
    out = ask("d1 is a diameter of 25 mm.", D1)
    assert (out.status, out.text) == ("checks_failed", None)
    assert kinds(out) == [("number", "25")]


def test_a_number_of_another_item_is_caught():
    out = ask("d1 has a value of 45.", D1, D2)
    assert kinds(out) == [("pairing", "45 @ d1")]


def test_a_number_of_another_item_is_caught_when_the_sentence_after_names_none():
    out = ask("d1 is a diameter. Its angle is 45.", D1, D2)
    assert kinds(out) == [("pairing", "45 @ d1")]


def test_an_item_the_data_does_not_have_is_caught():
    out = ask("d9 is a diameter.", D1)
    assert kinds(out) == [("item_id", "d9")]


def test_a_refused_item_may_be_named():
    out = ask("There is no item d9 in this data.", ("get_item", {"item_id": "d9"}))
    assert out.status == "answered"
    assert out.used[0].error == "There is no item d9 in this data."


def test_the_digits_of_an_id_are_not_a_value():
    facts = [Fact("d1 (dimensions): value 20.", "d1")]
    found = checks.check("d1 is 1 mm.", facts, checks.Ids({"d1"}))
    assert [(p.kind, p.token) for p in found] == [("number", "1")]


def test_a_number_word_is_a_number():
    out = ask("d1 appears nine times.", D1)
    assert kinds(out) == [("number", "nine")]


@pytest.mark.parametrize(
    "reply", ["I have changed d1 to 20.", "d1 has been updated.", "I've saved it."]
)
def test_a_claim_of_a_change_is_caught(reply):
    assert "claim" in [k for k, _ in kinds(ask(reply, D1))]


@pytest.mark.parametrize(
    "reply", ["d1 now has 20.", "d1 is now 20.", "d1 is set to 20.", "d1 has been set."]
)
def test_a_proposal_worded_as_done_is_caught(reply):
    facts = [Fact("Proposed, not saved: d1 · value: from 10 to 20.", "d1")]
    found = checks.check(reply, facts, checks.Ids({"d1"}))
    assert "claim" in [p.kind for p in found]


def test_the_same_words_about_the_data_are_allowed_without_a_proposal():
    facts = [Fact("d1 (dimensions): value 20.", "d1")]
    assert checks.check("d1 is set to 20.", facts, checks.Ids({"d1"})) == []


def test_machining_words_are_allowed():
    facts = [Fact("d1 is a diameter.", "d1")]
    assert checks.check("Feed and speed are cutting settings.", facts, checks.Ids({"d1"})) == []


@pytest.mark.parametrize("written", [".25", "0.25", "0,25", "0.250"])
def test_one_number_written_in_different_ways(written):
    facts = [Fact('d1 (dimensions): value 0.25; drawing text ".25".', "d1")]
    assert checks.check(f"d1 is {written}.", facts, checks.Ids({"d1"})) == []


def test_a_number_two_items_could_own_is_ambiguous():
    facts = [Fact("d1: value 7.", "d1"), Fact("d2: value 7.", "d2")]
    ids = checks.Ids({"d1", "d2"})
    assert [p.kind for p in checks.check("The value is 7.", facts, ids)] == ["ambiguous"]
    assert checks.check("d2 is 7.", facts, ids) == []


def test_a_number_of_the_whole_drawing_fits_any_sentence():
    facts = [Fact("d1: value 7.", "d1"), Fact("Problems that block confirming: 3.")]
    assert checks.check("d1 is 7. There are 3 problems.", facts, checks.Ids({"d1"})) == []


def test_history_is_not_a_source_of_facts():
    doc = sample_extraction()
    model = Script(ModelReply("d1 is 99 mm.", []))
    out = run(assistant.converse(model, "and now?", verification_lookups(Draft(doc, False)),
                                 known_ids(doc), [("what is d1?", "d1 is 99 mm.")]))  # fmt: skip
    assert out.status == "checks_failed"


# ── the lookups ──────────────────────────────────────────────────────────────
def test_the_lookups_offered():
    names = [x.name for x in verification_lookups(Draft(sample_extraction(), False))]
    assert names == ["overview", "blockers", "find_items", "get_item", "explain_term"]


def test_one_item_with_what_is_missing_and_what_is_linked():
    found = texts(look("get_item", {"item_id": "D1"}))
    assert found[0].startswith("d1 (dimensions): dim type diameter; value 20; unit mm;")
    assert any(t.startswith("Not given in the data for d1:") for t in found)
    assert any(t.startswith("Linked to d1: f1 (features)") for t in found)
    assert any(t.startswith("Linked to d1: t1 (tolerances)") for t in found)


def test_what_blocks_confirming_names_the_item():
    doc = sample_extraction()
    del doc["threads"][0]["pitch"]
    found = look("blockers", doc=doc)
    assert any(t.startswith("Blocks confirming (th1):") for t in texts(found))
    assert any(f.anchor == "th1" for f in found.facts)


def test_a_missing_section_and_a_clean_draft():
    doc = sample_extraction()
    assert "Nothing blocks confirming." in texts(look("blockers", doc=doc))
    doc["material"] = []
    assert any('"material" is empty' in t for t in texts(look("blockers", doc=doc)))


def test_a_confirmed_verification_says_it_is_read_only():
    for name in ("overview", "blockers"):
        found = texts(look(name, confirmed=True, version=2))
        assert "version 2" in found[0] and "read-only" in found[0]
        assert not any("Blocks confirming" in t for t in found)


def test_a_reopened_verification_says_which_version_stays_valid():
    assert "version 2 stays the valid one" in texts(look("overview", version=2))[0]


def test_find_items_by_section_and_word():
    assert len(look("find_items", {"section": "dimensions"}).facts) == 2
    found = texts(look("find_items", {"contains": "harden"}))
    assert len(found) == 1 and found[0].startswith("m2 ")
    assert texts(look("find_items", {"contains": "zzz"})) == [
        "No item of this drawing's data matches."
    ]
    assert look("find_items", {"section": "holes"}).error.startswith("section must be")


def test_a_long_list_is_cut_and_says_so():
    doc = sample_extraction()
    doc["notes"] = [{"id": f"n{i}", "note_type": "general", "raw_text": "x", "source": "notes_area"}
                    for i in range(1, 46)]  # fmt: skip
    found = look("find_items", {"section": "notes"}, doc=doc)
    assert len(found.facts) == 41 and found.facts[-1].text.startswith("5 more items")


def test_the_lookups_change_nothing():
    doc = sample_extraction()
    before = copy.deepcopy(doc)
    for name, args in [("overview", {}), ("blockers", {}), ("find_items", {}),
                       ("get_item", {"item_id": "g1"}),
                       ("explain_term", {"term": "datum"})]:  # fmt: skip
        look(name, args, doc=doc)
    assert doc == before


def test_terms():
    assert texts(look("explain_term", {"term": "Datums"}))[0].startswith("datum: ")
    assert texts(look("explain_term", {"term": "GDT"}))[0].startswith("gd&t: ")
    assert "no entry" in texts(look("explain_term", {"term": "knurling"}))[0]
    assert not any(checks.NUMBER.search(m.replace("H7", "")) for m in terms.TERMS.values())
