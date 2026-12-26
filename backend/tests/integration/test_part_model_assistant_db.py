"""
POST .../part-model/assistant on the migrated + seeded test database, with a stand-in
assistant model and a fake structurer (no Gemini): answers, proposals that write nothing until
they are accepted, the refusals, and the version check on Accept.
"""

import pytest

from app.services.assistant.core import ModelReply
from tests.integration.test_part_model_endpoints import (  # noqa: F401 (fixtures)
    client,
    drawing,
    fake,
    generate,
    url,
)

pytestmark = pytest.mark.usefixtures("tooling_db")


class Script:
    def __init__(self):
        self.replies = []
        self.calls = 0

    async def __call__(self, system, transcript, lookups):
        self.calls += 1
        self.system = system
        return self.replies.pop(0)


@pytest.fixture
def model(client):  # noqa: F811
    from app.main import app
    from app.services.drawing_assistant.assistant import get_drawing_assistant_model

    script = Script()
    app.dependency_overrides[get_drawing_assistant_model] = lambda: script
    yield script
    app.dependency_overrides.pop(get_drawing_assistant_model, None)


def ask(client, drawing_id, model, *calls, reply="Here it is.", version=1, revision=1,  # noqa: F811
        status=200):  # fmt: skip
    model.replies = [ModelReply(None, list(calls)), ModelReply(reply, [])]
    resp = client.post(url(drawing_id, "/assistant"),
                       json={"message": "question", "version": version, "revision": revision})  # fmt: skip
    assert resp.status_code == status, resp.text
    return resp.json()


def propose(client, drawing_id, model, *changes, **kwargs):  # noqa: F811
    return ask(client, drawing_id, model, ("propose_changes", {"changes": list(changes)}), **kwargs)


def change(action, target="", field="", value=None):
    out = {"action": action, "target": target, "field": field}
    return out if value is None else {**out, "value": value}


def current(client, drawing_id):  # noqa: F811
    return client.get(url(drawing_id)).json()


def accept(client, drawing_id, proposal):  # noqa: F811
    return client.patch(url(drawing_id), json={
        "expected_revision": proposal["based_on_revision"],
        "expected_version": proposal["version"],
        "operations": proposal["operations"],
    })  # fmt: skip


def test_the_lookups_answer_from_the_part_model(client, drawing, model):  # noqa: F811
    generate(client, drawing)
    body = ask(client, drawing, model, ("get_feature", {"feature_id": "f1"}),
               ("blockers", {}), reply="F1 is a hole with a diameter of 10 mm.")  # fmt: skip
    assert (body["status"], body["reply"]) == ("answered", "F1 is a hole with a diameter of 10 mm.")
    assert any(f.startswith("Drawing value behind F1: d-4") for f in body["facts"])
    assert any("(F2)" in f for f in body["facts"])  # F2 lacks its depth
    assert "part model" in model.system
    every = ask(client, drawing, model, ("overview", {}), ("find_features", {}),
                ("drawing_values", {}), ("stock", {}))  # fmt: skip
    assert every["looked_up"] == ["the overview", "the features", "drawing values", "stock"]
    other = ask(client, drawing, model, ("feature_types", {"type": "hole"}), ("hand_edits", {}),
                ("explain_term", {"term": "stock"}))  # fmt: skip
    assert len(other["looked_up"]) == 3


def test_a_made_up_number_is_caught(client, drawing, model):  # noqa: F811
    generate(client, drawing)
    body = ask(client, drawing, model, ("get_feature", {"feature_id": "F1"}),
               reply="F1 has a diameter of 12 mm.")  # fmt: skip
    assert (body["status"], body["reply"]) == ("checks_failed", None)


def test_a_feature_change_writes_nothing_until_accepted(client, drawing, model):  # noqa: F811
    generate(client, drawing)
    before = current(client, drawing)
    body = propose(client, drawing, model, change("set", "F2", "depth", "5"),
                   change("set", "F2", "face", "top"))  # fmt: skip
    rows = body["proposal"]["changes"]
    assert [(r["label"], r["before"], r["after"], r["key"]) for r in rows] == [
        ("F2 \u00b7 depth", None, "5", "F2"),
        ("F2 \u00b7 face", "unknown", "top", "F2"),
    ]
    assert current(client, drawing) == before
    resp = accept(client, drawing, body["proposal"])
    assert resp.status_code == 200, resp.text
    f2 = resp.json()["features_json"]["features"][1]
    assert (f2["params"]["depth"], f2["location"]["face"], f2["user_edited"]) == (5, "top", True)


def test_add_remove_material_size_and_set_aside(client, drawing, model):  # noqa: F811
    generate(client, drawing)
    body = propose(
        client, drawing, model,
        change("remove_feature", "F1"),
        change("set", "F2", "depth", "5"),
        change("add_feature", value='{"type": "HOLE", "params": {"diameter": 5}, '
                                    '"source_refs": ["d-5"]}'),
        change("set", "bounding_box", "z", "25"),
        change("set_aside", "d-4", value="reference only"),
    )  # fmt: skip
    resp = accept(client, drawing, body["proposal"])
    assert resp.status_code == 200, resp.text
    features = resp.json()["features_json"]
    assert [f["id"] for f in features["features"]] == ["F2", "F3"]
    assert features["features"][1]["source_refs"] == ["dimensions[4]"]
    assert features["bounding_box"]["z"] == 25
    assert [a["ref"] for a in features["set_aside"]] == ["dimensions[3]"]


def test_the_suggested_stock_is_accepted_through_the_catalogue(client, drawing, model):  # noqa: F811
    generate(client, drawing)
    body = propose(client, drawing, model, change("suggested_stock", value="5"))
    proposal = body["proposal"]
    assert proposal["suggested_stock_allowance"] == 5 and proposal["operations"] == []
    resp = client.post(url(drawing, "/stock-suggestion"), json={
        "expected_revision": 1, "expected_version": 1, "allowance_per_side_mm": 5})  # fmt: skip
    assert resp.status_code == 200, resp.text
    assert resp.json()["stock_json"]["source"] == "suggested"


@pytest.mark.parametrize(
    "bad, why",
    [
        (change("set", "F9", "depth", "5"), "no feature F9"),
        (change("set", "F1", "colour", "red"), "no editable field"),
        (change("set", "F1", "diameter", "big"), "not valid"),
        (change("set", "F1", "diameter", "10"), "would not change anything"),
        (change("set_aside", "d-99", value="x"), "no drawing value d-99"),
        (change("set", "material", "material_code", "UNOBTAINIUM"), "not valid"),
    ],
)
def test_refused_changes_give_no_proposal(client, drawing, model, bad, why):  # noqa: F811
    generate(client, drawing)
    body = propose(client, drawing, model, bad, reply="I could not propose that.")
    assert body["proposal"] is None
    assert any(why in f for f in body["facts"]), body["facts"]


def test_a_confirmed_model_is_explained_but_not_changed(client, drawing, model):  # noqa: F811
    generate(client, drawing)
    fix = propose(client, drawing, model, change("set", "F2", "depth", "5"),
                  change("set", "F2", "face", "top"))  # fmt: skip
    assert accept(client, drawing, fix["proposal"]).status_code == 200
    confirmed = client.post(url(drawing, "/confirm"), json={"expected_revision": 2})
    assert confirmed.status_code == 200, confirmed.text
    body = propose(client, drawing, model, change("set", "F1", "diameter", "11"),
                   reply="It is read-only.", revision=3)  # fmt: skip
    assert body["proposal"] is None and any("Generate new version" in f for f in body["facts"])


def test_a_proposal_cannot_land_on_a_newer_version(client, drawing, model):  # noqa: F811
    generate(client, drawing)
    old = propose(client, drawing, model, change("set", "F1", "diameter", "11"))["proposal"]
    generate(client, drawing)  # version 2, also at revision 1
    resp = accept(client, drawing, old)
    assert resp.status_code == 409 and resp.json()["error"]["code"] == "STALE_REVISION"
    assert current(client, drawing)["features_json"]["features"][0]["params"]["diameter"] == 10
    stock = client.post(url(drawing, "/stock-suggestion"),
                        json={"expected_revision": 1, "expected_version": 1})  # fmt: skip
    assert stock.status_code == 409
    calls = model.calls
    ask(client, drawing, model, version=1, status=409)
    assert model.calls == calls


def test_the_drawing_values_say_what_was_done_by_hand(client, drawing, model):  # noqa: F811
    generate(client, drawing)
    body = ask(client, drawing, model, ("drawing_values", {"contains": "60"}))
    assert "The record shows nothing changed by hand." in body["facts"]
    fix = propose(client, drawing, model, change("set", "F1", "diameter", "11"))
    assert accept(client, drawing, fix["proposal"]).status_code == 200
    body = ask(client, drawing, model, ("drawing_values", {"contains": "60"}), revision=2)
    assert any(f.startswith("Done by hand") and f.endswith(": F1.") for f in body["facts"])


def test_code_warns_that_regenerating_loses_hand_edits(client, drawing, model):  # noqa: F811
    generate(client, drawing)
    verify = "That is fixed on the Verify page."
    assert ask(client, drawing, model, ("overview", {}), reply=verify)["warning"] is None
    fix = propose(client, drawing, model, change("set", "F1", "diameter", "11"))
    assert accept(client, drawing, fix["proposal"]).status_code == 200
    body = ask(client, drawing, model, ("overview", {}), reply=verify, revision=2)
    assert body["warning"].endswith("by hand: F1.")
    other = ask(client, drawing, model, ("overview", {}), reply="It is a draft.", revision=2)
    assert other["warning"] is None
    failed = ask(client, drawing, model, ("drawing_values", {}), reply="It is 999.", revision=2)
    assert failed["status"] == "checks_failed" and failed["warning"]
