"""
POST .../verification/assistant through the whole API, with a stand-in model and in-memory
fakes: an answer, a proposal that writes nothing until it is sent to PATCH, refusals, and a
model that cannot be reached. No model is called.
"""

import pytest
from starlette.testclient import TestClient

from app.services.assistant.core import ModelReply, ReplyFailed
from tests.fakes import FakeRepo, FakeVerificationRepo, add_extracted, sample_extraction


class Script:
    def __init__(self):
        self.replies = []
        self.calls = 0

    async def __call__(self, system, transcript, lookups):
        self.calls += 1
        r = self.replies.pop(0)
        if isinstance(r, BaseException):
            raise r
        return r


@pytest.fixture
def env():
    from app.main import app
    from app.services.drawing_assistant.assistant import get_drawing_assistant_model
    from app.services.drawing_repository import get_drawing_repository
    from app.services.verification.repository import get_verification_repository

    class Env:
        drawings = FakeRepo()
        rows = FakeVerificationRepo(drawings)
        model = Script()
        client = TestClient(app)

        def url(self, drawing, suffix=""):
            return f"/api/v1/drawings/{drawing.id}/verification{suffix}"

        def ask(self, drawing, message="question", revision=1):
            return self.client.post(self.url(drawing, "/assistant"),
                                    json={"message": message, "revision": revision})  # fmt: skip

        def propose(self, drawing, *changes, message="change it", reply="Here is the change."):
            self.model.replies = [
                ModelReply(None, [("propose_changes", {"changes": list(changes)})]),
                ModelReply(reply, []),
            ]
            resp = self.ask(drawing, message)
            assert resp.status_code == 200, resp.text
            return resp.json()

    e = Env()
    app.dependency_overrides[get_drawing_repository] = lambda: e.drawings
    app.dependency_overrides[get_verification_repository] = lambda: e.rows
    app.dependency_overrides[get_drawing_assistant_model] = lambda: e.model
    yield e
    app.dependency_overrides.clear()


def setting(item_id, name, value, section="dimensions"):
    return {"action": "set", "section": section, "item_id": item_id, "field": name,
            "value": value}  # fmt: skip


def test_an_answer_creates_no_row(env):
    drawing = add_extracted(env.drawings)
    env.model.replies = [
        ModelReply(None, [("get_item", {"item_id": "d1"})]),
        ModelReply("d1 is a diameter of 20 mm.", []),
    ]
    body = env.ask(drawing).json()
    assert (body["status"], body["reply"]) == ("answered", "d1 is a diameter of 20 mm.")
    assert body["looked_up"] == ["d1"] and body["proposal"] is None
    assert env.rows.rows == {}


def test_a_proposal_writes_nothing_until_it_is_accepted(env):
    drawing = add_extracted(env.drawings)
    env.client.get(env.url(drawing))
    writes = env.rows.writes
    body = env.propose(drawing, setting("d1", "value", "25"), message="d1 should be 25")
    proposal = body["proposal"]
    assert proposal["changes"] == [
        {"label": "d1 \u00b7 value", "before": "20", "after": "25", "key": "dimensions/0"}
    ]
    assert body["code_lines"][0].startswith("Proposed 1 change.")
    assert env.rows.writes == writes
    assert env.rows.rows[drawing.id].verified_json == sample_extraction()

    accepted = env.client.patch(env.url(drawing), json={
        "expected_revision": proposal["based_on_revision"],
        "operations": proposal["operations"]})  # fmt: skip
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["verified_json"]["dimensions"][0]["value"] == 25


def test_several_changes_add_delete_and_text_that_looks_like_a_number(env):
    drawing = add_extracted(env.drawings)
    body = env.propose(
        drawing,
        setting("m1", "grade", "304", section="material"),
        {"action": "delete", "section": "notes", "item_id": "n2"},
        {"action": "add", "section": "notes",
         "value": '{"note_type": "general", "raw_text": "NO BURRS"}'},
    )
    operations = body["proposal"]["operations"]
    accepted = env.client.patch(env.url(drawing),
                                json={"expected_revision": 1, "operations": operations})  # fmt: skip
    assert accepted.status_code == 200, accepted.text
    doc = accepted.json()["verified_json"]
    assert doc["material"][0]["grade"] == "304"
    assert [n["raw_text"] for n in doc["notes"]] == ["DEBURR", "NO BURRS"]


def test_a_made_up_number_is_not_shown_but_the_proposal_is(env):
    drawing = add_extracted(env.drawings)
    body = env.propose(drawing, setting("d1", "value", "25"), reply="d1 should really be 30.")
    assert (body["status"], body["reply"]) == ("checks_failed", None)
    assert body["proposal"]["changes"][0]["after"] == "25"


@pytest.mark.parametrize(
    "change, why",
    [
        (setting("d9", "value", "25"), "There is no item d9"),
        (setting("d1", "value", "big"), "not valid"),
        (setting("d1", "value", "20"), "would not change anything"),
        (setting("g1", "recheck_symbol", "flatness", section="gdt"), "recheck_symbol"),
        (setting("g1", "symbol_checked", "position", section="gdt"), "only when the user says"),
        (setting("d1", "raw_text", "x"), "original callout text"),
    ],
)
def test_a_change_that_is_refused_gives_no_proposal(env, change, why):
    drawing = add_extracted(env.drawings)
    body = env.propose(drawing, change, reply="I could not propose that.")
    assert body["proposal"] is None
    assert any(why in f for f in body["facts"]), body["facts"]


def test_a_confirmed_verification_is_explained_but_not_changed(env):
    drawing = add_extracted(env.drawings)
    env.client.get(env.url(drawing))
    env.rows.rows[drawing.id].status = "confirmed"
    body = env.propose(drawing, setting("d1", "value", "25"), reply="It is read-only.")
    assert body["proposal"] is None and any("read-only" in f for f in body["facts"])


def test_an_old_revision_is_409_without_calling_the_model(env):
    drawing = add_extracted(env.drawings)
    env.client.get(env.url(drawing))
    resp = env.ask(drawing, revision=7)
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "STALE_REVISION"
    assert env.model.calls == 0


def test_an_unreadable_reply_says_so(env):
    drawing = add_extracted(env.drawings)
    env.model.replies = [ReplyFailed("empty")]
    body = env.ask(drawing).json()
    assert body["status"] == "not_read" and body["note"] and body["reply"] is None


@pytest.mark.parametrize("message", ["", "x" * 2001])
def test_a_bad_message_is_422(env, message):
    assert env.ask(add_extracted(env.drawings), message).status_code == 422


def test_a_grade_and_heat_treatment_said_in_words_become_one_proposal(env):
    """The user's own words ("Quench and temper") are read as the fixed value, and a refused
    first try still leaves calls for a second one, whose proposal is shown."""
    drawing = add_extracted(env.drawings)
    treatment = {"action": "add", "section": "material",
                 "value": '{"item_kind": "heat_treatment", "family": "steel", '
                          '"process": "Quench and temper", "hardness_min": 28, '
                          '"hardness_max": 32, "hardness_unit": "hrc", '
                          '"raw_text": "Quench and temper to 28-32 HRC"}'}  # fmt: skip
    bad = {"action": "set", "section": "material", "item_id": "m1", "field": "process",
           "value": "boil it"}  # fmt: skip
    good = [setting("m1", "grade", "AISI 4140", section="material"), treatment]
    env.model.replies = [
        ModelReply(None, [("get_item", {"item_id": "m1"})]),
        ModelReply(None, [("propose_changes", {"changes": [bad]})]),
        ModelReply(None, [("propose_changes", {"changes": good})]),
        ModelReply(None, [("get_item", {"item_id": "m1"})]),  # still no text: out of calls
    ]
    body = env.ask(drawing, "Use material grade AISI 4140 and heat treatment: Quench and "
                            "temper to 28-32 HRC.").json()  # fmt: skip
    assert body["status"] == "no_answer" and body["proposal"] is not None
    assert body["code_lines"][0] == "Proposed 2 changes. Nothing changes until you accept."
    accepted = env.client.patch(env.url(drawing), json={
        "expected_revision": 1, "operations": body["proposal"]["operations"]})  # fmt: skip
    assert accepted.status_code == 200, accepted.text
    m1, ht = accepted.json()["verified_json"]["material"][:2]
    assert m1["grade"] == "AISI 4140"
    assert (ht["item_kind"], ht["process"], ht["hardness_unit"]) == (
        "heat_treatment", "harden_and_temper", "HRC")
