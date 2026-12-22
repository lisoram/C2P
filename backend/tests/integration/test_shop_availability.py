"""Module 3, Phase C: Step 2 (free now) against the real seeded tooling database.

PATCH /shops/{shop}/availability and POST /shops/{shop}/availability/reset; every test
uses its own empty shop (fixture `shop`).
"""

import pytest

from tests.integration.shop_helpers import (
    DRILL,
    HOLDER,
    INSERT,
    KIT,
    LATHE,
    URL,
    VMC,
    error,
    events,
    put_tool,
)


def patch(client, shop, tools=(), machines=(), **body):
    return client.patch(
        f"{URL}/{shop}/availability",
        json={"tools": list(tools), "machines": list(machines), **body},
    )


def owned(client, shop):
    """{code: (owned, free, reason, availability_updated_by)} for tools and machines."""
    rows = client.get(f"{URL}/{shop}/tools", params={"page_size": 200}).json()["items"]
    rows += client.get(f"{URL}/{shop}/machines").json()
    return {
        r.get("tool_code") or r["machine_code"]: (
            r["qty_owned"],
            r["qty_available"],
            r["unavailable_reason"],
            r["availability_updated_by"],
        )
        for r in rows
    }


@pytest.fixture
def stocked(tooling_client, shop):
    """The shop owns 5 drills, 10 inserts, 1 holder and 2 lathes, all free."""
    put_tool(tooling_client, shop, DRILL, 5, updated_by="Setup")
    put_tool(tooling_client, shop, INSERT, 10, updated_by="Setup")
    put_tool(tooling_client, shop, HOLDER, 1, updated_by="Setup")
    tooling_client.put(
        f"{URL}/{shop}/machines/{LATHE}", json={"qty_owned": 2, "updated_by": "Setup"}
    )
    return shop


# ── PATCH ────────────────────────────────────────────────────────────────────
def test_r5_r6_patch_sets_free_counts_and_reasons(tooling_client, stocked):
    resp = patch(
        tooling_client,
        stocked,
        tools=[
            {"tool_code": DRILL, "qty_available": 3, "unavailable_reason": "regrind"},
            {"tool_code": INSERT, "qty_available": 4},  # R6: no reason -> other
            {"tool_code": HOLDER, "qty_available": 1, "unavailable_reason": "worn"},  # all free
        ],
        machines=[{"machine_code": LATHE, "qty_available": 1, "unavailable_reason": "maintenance"}],
        updated_by="Prags",
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["tools_changed"], body["machines_changed"]) == (2, 1)
    assert body["updated_at"].endswith("+05:30")
    assert owned(tooling_client, stocked) == {
        DRILL: (5, 3, "regrind", "Prags"),
        INSERT: (10, 4, "other", "Prags"),
        HOLDER: (1, 1, None, "Setup"),  # R7: unchanged row keeps its stamp
        LATHE: (2, 1, "maintenance", "Prags"),
    }
    summary = tooling_client.get(f"{URL}/{stocked}/summary").json()
    assert (summary["tools_owned_qty"], summary["tools_available_qty"]) == (16, 8)
    assert (summary["machines_owned"], summary["machines_available"]) == (2, 1)
    assert summary["last_availability_update"] == {"at": body["updated_at"], "by": "Prags"}


def test_patch_logs_availability_changed_events(tooling_client, stocked):
    patch(
        tooling_client,
        stocked,
        tools=[{"tool_code": DRILL, "qty_available": 0, "unavailable_reason": "lost"}],
        updated_by="Prags",
    )
    latest = events(tooling_client, stocked)[0]
    assert (latest["action"], latest["item_kind"], latest["item_code"], latest["changed_by"]) == (
        "availability_changed",
        "tool",
        DRILL,
        "Prags",
    )
    assert latest["old_value"] == {"qty_owned": 5, "qty_available": 5, "unavailable_reason": None}
    assert latest["new_value"] == {"qty_owned": 5, "qty_available": 0, "unavailable_reason": "lost"}


def test_patch_reason_only_change_counts_as_a_change(tooling_client, stocked):
    patch(
        tooling_client,
        stocked,
        tools=[{"tool_code": DRILL, "qty_available": 2, "unavailable_reason": "worn"}],
    )
    body = patch(
        tooling_client,
        stocked,
        tools=[{"tool_code": DRILL, "qty_available": 2, "unavailable_reason": "regrind"}],
    ).json()
    assert body["tools_changed"] == 1
    assert owned(tooling_client, stocked)[DRILL][2] == "regrind"


def test_r7_patch_without_changes_writes_nothing(tooling_client, stocked):  # R7
    before = len(events(tooling_client, stocked))
    body = patch(
        tooling_client,
        stocked,
        tools=[{"tool_code": DRILL, "qty_available": 5, "unavailable_reason": "worn"}],
        machines=[{"machine_code": LATHE, "qty_available": 2}],
        updated_by="Prags",
    ).json()
    assert body == {"tools_changed": 0, "machines_changed": 0, "updated_at": None}
    assert len(events(tooling_client, stocked)) == before
    assert owned(tooling_client, stocked)[DRILL] == (5, 5, None, "Setup")


def test_r9_one_invalid_row_writes_nothing_and_every_bad_row_is_listed(tooling_client, stocked):
    before = len(events(tooling_client, stocked))  # acceptance criterion 5 (R9)
    resp = patch(
        tooling_client,
        stocked,
        tools=[
            {"tool_code": DRILL, "qty_available": 2},  # valid
            {"tool_code": INSERT, "qty_available": 11},  # above owned
            {"tool_code": HOLDER, "qty_available": -1},  # below 0
        ],
        machines=[{"machine_code": LATHE, "qty_available": 3}],  # above owned
    )
    details = error(resp, 422, "QTY_AVAILABLE_OUT_OF_RANGE")
    assert details == {
        "not_owned": [],
        "out_of_range": [
            {"item_kind": "tool", "code": INSERT, "qty_available": 11, "qty_owned": 10},
            {"item_kind": "tool", "code": HOLDER, "qty_available": -1, "qty_owned": 1},
            {"item_kind": "machine", "code": LATHE, "qty_available": 3, "qty_owned": 2},
        ],
    }
    assert owned(tooling_client, stocked)[DRILL] == (5, 5, None, "Setup")
    assert len(events(tooling_client, stocked)) == before


def test_items_the_shop_does_not_own_are_404_and_listed(tooling_client, stocked):
    resp = patch(
        tooling_client,
        stocked,
        tools=[
            {"tool_code": DRILL, "qty_available": 2},
            {"tool_code": "NO-SUCH-TOOL", "qty_available": 0},
            {"tool_code": INSERT, "qty_available": 99},
        ],
        machines=[{"machine_code": VMC, "qty_available": 0}],
    )
    details = error(resp, 404, "NOT_OWNED")
    assert details["not_owned"] == [
        {"item_kind": "tool", "code": "NO-SUCH-TOOL"},
        {"item_kind": "machine", "code": VMC},
    ]
    assert details["out_of_range"] == [
        {"item_kind": "tool", "code": INSERT, "qty_available": 99, "qty_owned": 10}
    ]
    assert owned(tooling_client, stocked)[DRILL][1] == 5


def test_duplicate_rows_are_rejected(tooling_client, stocked):
    resp = patch(
        tooling_client,
        stocked,
        tools=[{"tool_code": DRILL, "qty_available": 2}, {"tool_code": DRILL, "qty_available": 3}],
    )
    assert error(resp, 422, "DUPLICATE_CODES") == {
        "duplicate_codes": [{"item_kind": "tool", "code": DRILL}]
    }


@pytest.mark.parametrize(
    "body",
    [
        {"tools": [{"tool_code": DRILL, "qty_available": 1, "unavailable_reason": "broken"}]},
        # a machine reason on a tool
        {"tools": [{"tool_code": DRILL, "qty_available": 1, "unavailable_reason": "maintenance"}]},
        {"machines": [{"machine_code": LATHE, "qty_available": 1, "unavailable_reason": "worn"}]},
        {"tools": [], "machines": []},  # nothing to do
        {"tools": [{"tool_code": DRILL, "qty_available": 1, "colour": "red"}]},
        {"tools": [{"tool_code": DRILL, "qty_available": 1}], "updated_by": "x" * 51},
    ],
)
def test_invalid_bodies_are_validation_errors(tooling_client, stocked, body):
    resp = tooling_client.patch(f"{URL}/{stocked}/availability", json=body)
    error(resp, 422, "VALIDATION_ERROR")


def test_r3_clamping_after_marking_some_busy(tooling_client, stocked):  # acceptance criterion 4
    patch(
        tooling_client,
        stocked,
        tools=[{"tool_code": DRILL, "qty_available": 4, "unavailable_reason": "in_use"}],
    )
    row = put_tool(tooling_client, stocked, DRILL, 2, updated_by="Prags").json()
    assert (row["qty_owned"], row["qty_available"], row["unavailable_reason"], row["clamped"]) == (
        2,
        2,
        None,
        True,
    )
    row = put_tool(tooling_client, stocked, DRILL, 6).json()  # R2: the 4 new ones are free
    assert (row["qty_owned"], row["qty_available"], row["clamped"]) == (6, 6, False)


def test_only_available_filter_follows_step_2(tooling_client, stocked):
    patch(tooling_client, stocked, tools=[{"tool_code": DRILL, "qty_available": 0}])
    free = tooling_client.get(f"{URL}/{stocked}/tools", params={"only_available": True}).json()
    assert {i["tool_code"] for i in free["items"]} == {INSERT, HOLDER}


def test_tool_codes_with_a_slash(tooling_client, shop):
    code = "SV-T500-XM20AA-UNC1/4"
    put_tool(tooling_client, shop, code, 2)
    body = patch(tooling_client, shop, tools=[{"tool_code": code, "qty_available": 1}]).json()
    assert body["tools_changed"] == 1


# ── reset ────────────────────────────────────────────────────────────────────
def test_reset_marks_everything_free(tooling_client, stocked):
    patch(
        tooling_client,
        stocked,
        tools=[
            {"tool_code": DRILL, "qty_available": 0, "unavailable_reason": "lost"},
            {"tool_code": INSERT, "qty_available": 7},
        ],
        machines=[{"machine_code": LATHE, "qty_available": 1, "unavailable_reason": "breakdown"}],
    )
    resp = tooling_client.post(f"{URL}/{stocked}/availability/reset", json={"updated_by": "Prags"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["tools_changed"], body["machines_changed"]) == (2, 1)
    assert owned(tooling_client, stocked) == {
        DRILL: (5, 5, None, "Prags"),
        INSERT: (10, 10, None, "Prags"),
        HOLDER: (1, 1, None, "Setup"),  # was already free: untouched (R7)
        LATHE: (2, 2, None, "Prags"),
    }
    reset_events = [e for e in events(tooling_client, stocked) if e["changed_by"] == "Prags"]
    assert len(reset_events) == 3
    assert {e["action"] for e in reset_events} == {"availability_changed"}

    again = tooling_client.post(f"{URL}/{stocked}/availability/reset").json()  # no body
    assert again == {"tools_changed": 0, "machines_changed": 0, "updated_at": None}


def test_reset_without_body_is_anonymous(tooling_client, stocked):
    patch(tooling_client, stocked, tools=[{"tool_code": DRILL, "qty_available": 1}])
    tooling_client.post(f"{URL}/{stocked}/availability/reset")
    assert owned(tooling_client, stocked)[DRILL] == (5, 5, None, "anonymous")


def test_unknown_shop(tooling_client):
    error(
        patch(tooling_client, "NO-SUCH-SHOP", tools=[{"tool_code": DRILL, "qty_available": 1}]),
        404,
        "SHOP_NOT_FOUND",
    )
    error(tooling_client.post(f"{URL}/NO-SUCH-SHOP/availability/reset"), 404, "SHOP_NOT_FOUND")


# ── acceptance criterion 8: every write is logged with who and when ─────────
def test_r10_every_write_appears_in_events(tooling_client, shop):
    by = "Auditor"
    tooling_client.post(f"{URL}/{shop}/apply-kit", json={"kit_code": KIT, "updated_by": by})
    put_tool(tooling_client, shop, DRILL, 8, updated_by=by)
    tooling_client.post(
        f"{URL}/{shop}/tools/bulk",
        json={"items": [{"tool_code": INSERT, "qty_owned": 40}], "updated_by": by},  # kit: 30
    )
    tooling_client.delete(f"{URL}/{shop}/tools/{HOLDER}", params={"updated_by": by})
    tooling_client.put(f"{URL}/{shop}/machines/{LATHE}", json={"qty_owned": 2, "updated_by": by})
    tooling_client.post(
        f"{URL}/{shop}/machines/custom",
        json={"machine_type": "VMC_3AX", "model": "Old mill", "updated_by": by},
    )
    patch(tooling_client, shop, tools=[{"tool_code": DRILL, "qty_available": 1}], updated_by=by)
    tooling_client.post(f"{URL}/{shop}/availability/reset", json={"updated_by": by})

    logged = events(tooling_client, shop, limit=200)
    assert {e["changed_by"] for e in logged} == {by}
    assert all(e["changed_at"].endswith("+05:30") for e in logged)
    newest_first = [e["action"] for e in logged[:8]]
    assert newest_first == [
        "availability_changed",  # reset
        "availability_changed",  # patch
        "added",  # custom machine
        "qty_owned_changed",  # lathe 1 -> 2
        "removed",  # holder
        "qty_owned_changed",  # bulk insert
        "qty_owned_changed",  # drill
        "kit_applied",
    ]
    times = [e["changed_at"] for e in logged]
    assert times == sorted(times, reverse=True)
