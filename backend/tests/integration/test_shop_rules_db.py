"""Module 3 rules that live in the database transaction or the API layer (R9-R12),
tested against the real test database; nothing is mocked.

R10's rollback tests make a write fail half-way with a temporary trigger (a real
database error inside the real transaction) and check nothing of it remains.
"""

import re
from datetime import datetime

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

IST = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?\+05:30$")


@pytest.fixture
def fail_when(db):
    """fail_when(table, event, condition): the next matching row write raises in Postgres."""
    db.execute(
        "CREATE OR REPLACE FUNCTION c2p_test_fail() RETURNS trigger LANGUAGE plpgsql AS "
        "$$ BEGIN RAISE EXCEPTION 'injected test failure'; END $$"
    )
    made = []

    def install(table: str, event: str, condition: str) -> None:
        name = f"c2p_test_fail_{len(made)}"
        db.execute(
            f"CREATE TRIGGER {name} BEFORE {event} ON {table} FOR EACH ROW "
            f"WHEN ({condition}) EXECUTE FUNCTION c2p_test_fail()"
        )
        made.append((name, table))

    yield install
    for name, table in made:
        db.execute(f"DROP TRIGGER IF EXISTS {name} ON {table}")
    db.execute("DROP FUNCTION IF EXISTS c2p_test_fail()")


def assert_internal_error(resp):
    """A server fault: 500 in the envelope, with the request ID and nothing of the cause."""
    assert resp.status_code == 500, resp.text
    request_id = resp.headers["X-Request-Id"]
    assert resp.json() == {
        "error": {
            "code": "INTERNAL_ERROR",
            "message": "Something went wrong on the server. It has been logged; "
            "quote the request ID if you report it.",
            "details": {"request_id": request_id},
        }
    }
    assert "injected" not in resp.text and "Traceback" not in resp.text


def counts(db, shop):
    return tuple(
        db.execute(f"SELECT count(*) FROM {table} WHERE shop_code = %s", (shop,)).fetchone()[0]
        for table in ("shop_tool_inventory", "shop_machines", "inventory_events")
    )


# ── R9: bulk writes are all-or-nothing ───────────────────────────────────────
def test_r9_bulk_with_one_bad_item_saves_nothing(tooling_client, shop, db):
    resp = tooling_client.post(
        f"{URL}/{shop}/tools/bulk",
        json={
            "items": [{"tool_code": DRILL, "qty_owned": 2}, {"tool_code": INSERT, "qty_owned": 0}]
        },
    )
    assert error(resp, 422, "INVALID_QTY")["invalid_qty"] == [{"tool_code": INSERT, "qty_owned": 0}]
    assert counts(db, shop) == (0, 0, 0)


def test_r9_availability_with_one_bad_row_saves_nothing(tooling_client, shop, db):
    put_tool(tooling_client, shop, DRILL, 5)
    put_tool(tooling_client, shop, INSERT, 5)
    resp = tooling_client.patch(
        f"{URL}/{shop}/availability",
        json={
            "tools": [
                {"tool_code": DRILL, "qty_available": 1},
                {"tool_code": INSERT, "qty_available": 9},
            ]
        },
    )
    error(resp, 422, "QTY_AVAILABLE_OUT_OF_RANGE")
    assert db.execute(
        "SELECT tool_code, qty_available FROM shop_tool_inventory WHERE shop_code = %s ORDER BY 1",
        (shop,),
    ).fetchall() == [(DRILL, 5), (INSERT, 5)]
    assert counts(db, shop) == (2, 0, 2)  # only the two 'added' events


# ── R10: a write and its events commit together or not at all ────────────────
def test_r10_kit_failing_on_its_last_event_leaves_nothing(api, shop, db, fail_when):
    # tools first, machines in code order: VMC-850-TYPICAL's event is the last of 218 writes
    fail_when("inventory_events", "INSERT", f"NEW.shop_code = '{shop}' AND NEW.item_code = '{VMC}'")
    resp = api.post(f"{URL}/{shop}/apply-kit", json={"kit_code": KIT})
    assert_internal_error(resp)  # an injected database failure
    assert counts(db, shop) == (0, 0, 0)


def test_r10_kit_failing_on_an_inventory_row_leaves_no_events(api, shop, db, fail_when):
    fail_when("shop_machines", "INSERT", f"NEW.shop_code = '{shop}' AND NEW.machine_code = '{VMC}'")
    resp = api.post(f"{URL}/{shop}/apply-kit", json={"kit_code": KIT})
    assert_internal_error(resp)
    assert counts(db, shop) == (0, 0, 0)


def test_r10_availability_failing_on_the_second_row_keeps_the_first_unchanged(
    api, shop, db, fail_when
):
    put_tool(api, shop, DRILL, 5)
    put_tool(api, shop, INSERT, 5)
    fail_when(
        "shop_tool_inventory", "UPDATE", f"NEW.shop_code = '{shop}' AND NEW.tool_code = '{INSERT}'"
    )
    resp = api.patch(
        f"{URL}/{shop}/availability",
        json={
            "tools": [
                {"tool_code": DRILL, "qty_available": 1},  # DRL... is written first
                {"tool_code": INSERT, "qty_available": 2},
            ]
        },
    )
    assert_internal_error(resp)
    assert db.execute(
        "SELECT tool_code, qty_available, availability_updated_by FROM shop_tool_inventory "
        "WHERE shop_code = %s ORDER BY 1",
        (shop,),
    ).fetchall() == [(DRILL, 5, "anonymous"), (INSERT, 5, "anonymous")]
    assert [e["action"] for e in events(api, shop)] == ["added", "added"]


def test_r10_delete_failing_on_its_event_keeps_the_row(api, shop, db, fail_when):
    put_tool(api, shop, DRILL, 2)
    fail_when("inventory_events", "INSERT", f"NEW.shop_code = '{shop}' AND NEW.action = 'removed'")
    assert_internal_error(api.delete(f"{URL}/{shop}/tools/{DRILL}"))
    assert counts(db, shop) == (1, 0, 1)


# ── R11: updated_by is optional, 1-50 characters, "anonymous" by default ─────
def test_r11_every_write_defaults_to_anonymous(tooling_client, shop):
    c = tooling_client
    put_tool(c, shop, DRILL, 2)
    c.post(f"{URL}/{shop}/tools/bulk", json={"items": [{"tool_code": INSERT, "qty_owned": 2}]})
    c.post(f"{URL}/{shop}/apply-kit", json={"kit_code": KIT})
    c.put(f"{URL}/{shop}/machines/{LATHE}", json={"qty_owned": 3})
    c.post(f"{URL}/{shop}/machines/custom", json={"machine_type": "VMC_3AX", "model": "M"})
    c.patch(
        f"{URL}/{shop}/availability", json={"tools": [{"tool_code": DRILL, "qty_available": 1}]}
    )
    c.post(f"{URL}/{shop}/availability/reset")
    c.delete(f"{URL}/{shop}/tools/{HOLDER}")
    c.delete(f"{URL}/{shop}/machines/{VMC}")
    logged = events(c, shop, limit=200)
    assert {e["action"] for e in logged} == {
        "added",
        "qty_owned_changed",
        "kit_applied",
        "availability_changed",
        "removed",
    }
    assert {e["changed_by"] for e in logged} == {"anonymous"}


def test_r11_names_are_trimmed_and_limited_to_50(tooling_client, shop):
    row = put_tool(tooling_client, shop, DRILL, 1, updated_by="  Asha  ").json()
    assert row["availability_updated_by"] == "Asha"
    assert put_tool(tooling_client, shop, DRILL, 2, updated_by="x" * 50).status_code == 200
    for bad in ("x" * 51, "", "   "):
        error(put_tool(tooling_client, shop, DRILL, 3, updated_by=bad), 422, "VALIDATION_ERROR")
        error(
            tooling_client.patch(
                f"{URL}/{shop}/availability",
                json={"tools": [{"tool_code": DRILL, "qty_available": 0}], "updated_by": bad},
            ),
            422,
            "VALIDATION_ERROR",
        )


def test_r11_delete_takes_the_name_from_the_query_with_the_same_rules(tooling_client, shop):
    put_tool(tooling_client, shop, DRILL, 1)
    for bad in ("x" * 51, "", "   "):
        resp = tooling_client.delete(f"{URL}/{shop}/tools/{DRILL}", params={"updated_by": bad})
        error(resp, 422, "VALIDATION_ERROR")
    resp = tooling_client.delete(f"{URL}/{shop}/tools/{DRILL}", params={"updated_by": " Ravi "})
    assert resp.status_code == 204
    assert events(tooling_client, shop)[0]["changed_by"] == "Ravi"


# ── R12: every timestamp is IST ISO 8601 ─────────────────────────────────────
def _timestamps(value, path=""):
    """Every *_at value in a JSON document, with where it was found."""
    if isinstance(value, dict):
        for k, v in value.items():
            if (k.endswith("_at") or k == "at") and v is not None:
                yield f"{path}.{k}", v
            else:
                yield from _timestamps(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _timestamps(v, f"{path}[{i}]")


def test_r12_every_timestamp_in_every_response_is_ist(tooling_client, shop):
    c = tooling_client
    put_tool(c, shop, INSERT, 3)
    bodies = {
        "put tool": put_tool(c, shop, DRILL, 2).json(),
        "put machine": c.put(f"{URL}/{shop}/machines/{LATHE}", json={"qty_owned": 1}).json(),
        "custom machine": c.post(
            f"{URL}/{shop}/machines/custom", json={"machine_type": "VMC_3AX", "model": "M"}
        ).json(),
        "patch": c.patch(
            f"{URL}/{shop}/availability", json={"tools": [{"tool_code": DRILL, "qty_available": 1}]}
        ).json(),
        "reset": c.post(f"{URL}/{shop}/availability/reset").json(),
        "shops": c.get(URL).json(),
        "default": c.get(f"{URL}/default").json(),
        "summary": c.get(f"{URL}/{shop}/summary").json(),
        "tools": c.get(f"{URL}/{shop}/tools").json(),
        "machines": c.get(f"{URL}/{shop}/machines").json(),
        "events": c.get(f"{URL}/{shop}/events").json(),
    }
    found = [(name, path, v) for name, body in bodies.items() for path, v in _timestamps(body)]
    assert {name for name, _, _ in found} == set(bodies)  # every response carries some
    for name, path, value in found:
        assert IST.match(value), f"{name} {path} = {value}"
        assert datetime.fromisoformat(value).utcoffset().total_seconds() == 5.5 * 3600


def test_r12_shop_timestamps_are_stored_with_time_zone(db):
    rows = db.execute(
        "SELECT table_name, column_name, data_type FROM information_schema.columns "
        "WHERE table_name IN ('shops', 'shop_tool_inventory', 'shop_machines', 'inventory_events') "
        "AND column_name LIKE '%%_at'"
    ).fetchall()
    assert len(rows) == 8  # shops 1, tool and machine inventory 3 each, events 1
    assert {r[2] for r in rows} == {"timestamp with time zone"}
