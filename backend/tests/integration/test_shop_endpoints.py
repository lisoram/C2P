"""Module 3, Phase B: /api/v1/shops (Step 1, owned) against the real seeded tooling database.

Every test gets its own empty shop, so tests don't see each other's changes.
"""

import uuid
from urllib.parse import quote

import psycopg
import pytest

URL = "/api/v1/shops"
INSERT = "INS-CNMG120408-M-P25"  # turning insert, interface C-N-12
HOLDER = "TH-PCLNR2525M12"  # external turning holder, interface C-N-12
LATHE = "LMW-SMARTXPRS"  # CNC_LATHE_2AX (turning)
VMC = "VMC-850-TYPICAL"  # VMC_3AX (milling)
DRILL = "DRL-HSSE-JOB-01.00"
KIT = "TYPICAL-JOB-SHOP"


def error(resp, status, code):
    assert resp.status_code == status, resp.text
    body = resp.json()["error"]
    assert body["code"] == code, body
    return body["details"]


@pytest.fixture
def db(tooling_db):
    with psycopg.connect(tooling_db.dsn, autocommit=True) as conn:
        yield conn


@pytest.fixture
def shop(db):
    code = f"TEST-{uuid.uuid4().hex[:8].upper()}"
    db.execute(
        "INSERT INTO shops (shop_code, name, is_sample, is_default) VALUES (%s, %s, true, false)",
        (code, "Phase B test shop"),
    )
    yield code
    db.execute("DELETE FROM shops WHERE shop_code = %s", (code,))  # cascades inventory and events
    # custom machines made by the test (other tests count the catalogue)
    db.execute(
        "DELETE FROM machines m WHERE m.origin = 'user_entered' "
        "AND NOT EXISTS (SELECT 1 FROM shop_machines s WHERE s.machine_code = m.machine_code)"
    )


def events(client, shop, **params):
    resp = client.get(f"{URL}/{shop}/events", params=params)
    assert resp.status_code == 200, resp.text
    return resp.json()


def put_tool(client, shop, code, qty, **body):
    return client.put(f"{URL}/{shop}/tools/{quote(code, safe='')}", json={"qty_owned": qty, **body})


# ── shops and summary ────────────────────────────────────────────────────────
def test_list_shops_default_first(tooling_client):
    shops = tooling_client.get(URL).json()
    assert shops[0]["shop_code"] == "DEV-SHARED" and shops[0]["is_default"]
    assert {"DEV-SHARED", "DEMO-BLR-01"} <= {s["shop_code"] for s in shops}
    assert tooling_client.get(f"{URL}/default").json()["shop_code"] == "DEV-SHARED"


def test_summary_of_an_empty_shop(tooling_client, shop):
    assert tooling_client.get(f"{URL}/{shop}/summary").json() == {
        "shop_code": shop,
        "tool_types_owned": 0,
        "tools_owned_qty": 0,
        "tools_available_qty": 0,
        "machines_owned": 0,
        "machines_available": 0,
        "warnings_count": 0,
        "last_availability_update": None,
    }


def test_unknown_shop_is_404_everywhere(tooling_client):
    for method, path, body in [
        ("get", "summary", None),
        ("get", "tools", None),
        ("get", "machines", None),
        ("get", "warnings", None),
        ("get", "events", None),
        ("put", f"tools/{DRILL}", {"qty_owned": 1}),
        ("delete", f"tools/{DRILL}", None),
        ("post", "tools/bulk", {"items": [{"tool_code": DRILL, "qty_owned": 1}]}),
        ("post", "apply-kit", {"kit_code": KIT}),
        ("put", f"machines/{VMC}", {"qty_owned": 1}),
    ]:
        kwargs = {"json": body} if body is not None else {}
        resp = tooling_client.request(method.upper(), f"{URL}/NO-SUCH-SHOP/{path}", **kwargs)
        assert error(resp, 404, "SHOP_NOT_FOUND") == {"shop_code": "NO-SUCH-SHOP"}, path


# ── owned tools: R1-R4, R6, R7, R10, R11 ─────────────────────────────────────
def test_new_tool_is_fully_free_and_logged(tooling_client, shop):  # R1, R10, R11, R12
    resp = put_tool(tooling_client, shop, DRILL, 3, location="Rack A", updated_by="  Asha  ")
    assert resp.status_code == 200, resp.text
    row = resp.json()
    assert (row["qty_owned"], row["qty_available"], row["unavailable_reason"], row["clamped"]) == (
        3,
        3,
        None,
        False,
    )
    assert row["location"] == "Rack A" and row["category"] == "holemaking"
    assert row["availability_updated_by"] == "Asha"
    assert row["availability_updated_at"].endswith("+05:30")
    [event] = events(tooling_client, shop)
    assert (event["action"], event["item_kind"], event["item_code"], event["changed_by"]) == (
        "added",
        "tool",
        DRILL,
        "Asha",
    )
    assert event["old_value"] is None
    assert event["new_value"] == {"qty_owned": 3, "qty_available": 3, "location": "Rack A"}
    assert event["changed_at"].endswith("+05:30")


def test_owned_changes_follow_r2_and_r3(tooling_client, shop, db):  # acceptance criterion 4
    put_tool(tooling_client, shop, DRILL, 3)
    row = put_tool(tooling_client, shop, DRILL, 5).json()
    assert (row["qty_owned"], row["qty_available"], row["clamped"]) == (5, 5, False)

    # Step 2 (Phase C) isn't built yet: mark one in use directly
    db.execute(
        "UPDATE shop_tool_inventory SET qty_available = 4, unavailable_reason = 'in_use' "
        "WHERE shop_code = %s AND tool_code = %s",
        (shop, DRILL),
    )
    row = put_tool(tooling_client, shop, DRILL, 2, updated_by="Ravi").json()
    assert (row["qty_owned"], row["qty_available"], row["unavailable_reason"], row["clamped"]) == (
        2,
        2,
        None,
        True,
    )
    assert row["availability_updated_by"] == "Ravi"
    latest = events(tooling_client, shop)[0]
    assert latest["action"] == "qty_owned_changed"
    assert latest["old_value"] == {
        "qty_owned": 5,
        "qty_available": 4,
        "unavailable_reason": "in_use",
    }
    assert latest["new_value"] == {
        "qty_owned": 2,
        "qty_available": 2,
        "unavailable_reason": None,
        "clamped": True,
    }


def test_owned_down_above_free_keeps_the_reason(tooling_client, shop, db):
    put_tool(tooling_client, shop, DRILL, 5)
    db.execute(
        "UPDATE shop_tool_inventory SET qty_available = 1, unavailable_reason = 'regrind' "
        "WHERE shop_code = %s AND tool_code = %s",
        (shop, DRILL),
    )
    row = put_tool(tooling_client, shop, DRILL, 3).json()
    assert (row["qty_owned"], row["qty_available"], row["unavailable_reason"], row["clamped"]) == (
        3,
        1,
        "regrind",
        False,
    )


def test_r7_note_only_change_keeps_availability_stamp(tooling_client, shop):
    first = put_tool(tooling_client, shop, DRILL, 2, updated_by="Asha").json()
    second = put_tool(tooling_client, shop, DRILL, 2, note="blunt tip", updated_by="Ravi").json()
    assert second["note"] == "blunt tip"
    assert second["availability_updated_at"] == first["availability_updated_at"]
    assert second["availability_updated_by"] == "Asha"
    assert second["updated_at"] != first["updated_at"]


def test_put_without_changes_writes_nothing(tooling_client, shop):
    put_tool(tooling_client, shop, DRILL, 2, location="Rack A")
    put_tool(tooling_client, shop, DRILL, 2)  # location left out: kept
    put_tool(tooling_client, shop, DRILL, 2, location="Rack A")
    assert len(events(tooling_client, shop)) == 1


def test_location_left_out_is_kept_and_null_clears(tooling_client, shop):
    put_tool(tooling_client, shop, DRILL, 2, location="Rack A", note="n")
    assert put_tool(tooling_client, shop, DRILL, 3).json()["location"] == "Rack A"
    row = put_tool(tooling_client, shop, DRILL, 3, location=None).json()
    assert row["location"] is None and row["note"] == "n"


@pytest.mark.parametrize("qty", [0, -2, 10000])
def test_r4_invalid_owned_count_is_rejected(tooling_client, shop, qty):
    details = error(put_tool(tooling_client, shop, DRILL, qty), 422, "INVALID_QTY")
    assert details["qty_owned"] == qty
    assert tooling_client.get(f"{URL}/{shop}/tools").json()["total"] == 0
    assert events(tooling_client, shop) == []


def test_unknown_tool_is_404(tooling_client, shop):
    assert error(put_tool(tooling_client, shop, "NO-SUCH-TOOL", 1), 404, "TOOL_NOT_FOUND") == {
        "tool_code": "NO-SUCH-TOOL"
    }


def test_tool_codes_with_a_slash_work(tooling_client, shop):
    code = "SV-T500-XM20AA-UNC1/4"
    assert put_tool(tooling_client, shop, code, 1).json()["tool_code"] == code
    assert tooling_client.delete(f"{URL}/{shop}/tools/{quote(code, safe='')}").status_code == 204


def test_r11_updated_by_validation(tooling_client, shop):
    assert put_tool(tooling_client, shop, DRILL, 1).json()["availability_updated_by"] == "anonymous"
    error(put_tool(tooling_client, shop, DRILL, 1, updated_by="x" * 51), 422, "VALIDATION_ERROR")
    error(put_tool(tooling_client, shop, DRILL, 1, updated_by="   "), 422, "VALIDATION_ERROR")
    error(put_tool(tooling_client, shop, DRILL, 1, colour="red"), 422, "VALIDATION_ERROR")


def test_delete_tool(tooling_client, shop):
    put_tool(tooling_client, shop, DRILL, 2, location="Rack A")
    resp = tooling_client.delete(f"{URL}/{shop}/tools/{DRILL}", params={"updated_by": "Asha"})
    assert resp.status_code == 204 and resp.content == b""
    latest = events(tooling_client, shop)[0]
    assert (latest["action"], latest["changed_by"], latest["new_value"]) == (
        "removed",
        "Asha",
        None,
    )
    assert latest["old_value"] == {
        "qty_owned": 2,
        "qty_available": 2,
        "unavailable_reason": None,
        "location": "Rack A",
    }
    error(tooling_client.delete(f"{URL}/{shop}/tools/{DRILL}"), 404, "NOT_OWNED")


def test_owned_tools_list_filters_and_pages(tooling_client, shop, db):
    tooling_client.post(f"{URL}/{shop}/apply-kit", json={"kit_code": KIT})
    body = tooling_client.get(f"{URL}/{shop}/tools", params={"page_size": 10}).json()
    assert body["total"] == 214 and len(body["items"]) == 10
    taps = tooling_client.get(
        f"{URL}/{shop}/tools", params={"q": "m8", "category": "threading"}
    ).json()
    assert taps["total"] >= 1 and all(
        "M8" in i["tool_code"] or "M8" in i["name"] for i in taps["items"]
    )
    db.execute(
        "UPDATE shop_tool_inventory SET qty_available = 0, unavailable_reason = 'lost' "
        "WHERE shop_code = %s AND tool_code = %s",
        (shop, DRILL),
    )
    free = tooling_client.get(
        f"{URL}/{shop}/tools", params={"only_available": True, "page_size": 200}
    )
    assert free.json()["total"] == 213


# ── bulk: R9 ─────────────────────────────────────────────────────────────────
def test_bulk_adds_and_updates(tooling_client, shop):
    put_tool(tooling_client, shop, DRILL, 1)
    resp = tooling_client.post(
        f"{URL}/{shop}/tools/bulk",
        json={
            "items": [
                {"tool_code": DRILL, "qty_owned": 4},
                {"tool_code": INSERT, "qty_owned": 10},
                {"tool_code": HOLDER, "qty_owned": 1},
            ],
            "updated_by": "Asha",
        },
    )
    assert resp.json() == {"added": 2, "updated": 1}
    owned = {
        i["tool_code"]: (i["qty_owned"], i["qty_available"])
        for i in tooling_client.get(f"{URL}/{shop}/tools").json()["items"]
    }
    assert owned == {DRILL: (4, 4), INSERT: (10, 10), HOLDER: (1, 1)}
    assert len(events(tooling_client, shop)) == 4


def test_bulk_is_all_or_nothing_and_lists_every_problem(tooling_client, shop):
    resp = tooling_client.post(
        f"{URL}/{shop}/tools/bulk",
        json={
            "items": [
                {"tool_code": DRILL, "qty_owned": 2},
                {"tool_code": "NOPE-1", "qty_owned": 1},
                {"tool_code": "NOPE-2", "qty_owned": 1},
                {"tool_code": INSERT, "qty_owned": 0},
            ]
        },
    )
    assert error(resp, 422, "UNKNOWN_CODES") == {
        "unknown_codes": ["NOPE-1", "NOPE-2"],
        "invalid_qty": [{"tool_code": INSERT, "qty_owned": 0}],
        "duplicate_codes": [],
    }
    resp = tooling_client.post(
        f"{URL}/{shop}/tools/bulk",
        json={
            "items": [{"tool_code": DRILL, "qty_owned": 2}, {"tool_code": INSERT, "qty_owned": 0}]
        },
    )
    assert error(resp, 422, "INVALID_QTY")["invalid_qty"] == [{"tool_code": INSERT, "qty_owned": 0}]
    resp = tooling_client.post(
        f"{URL}/{shop}/tools/bulk",
        json={
            "items": [{"tool_code": DRILL, "qty_owned": 2}, {"tool_code": DRILL, "qty_owned": 3}]
        },
    )
    assert error(resp, 422, "DUPLICATE_CODES")["duplicate_codes"] == [DRILL]
    assert tooling_client.get(f"{URL}/{shop}/tools").json()["total"] == 0
    assert events(tooling_client, shop) == []


# ── starter kits: R8 ─────────────────────────────────────────────────────────
def test_typical_job_shop_kit_on_an_empty_shop(tooling_client, shop):  # acceptance criterion 6
    resp = tooling_client.post(
        f"{URL}/{shop}/apply-kit", json={"kit_code": KIT, "updated_by": "Asha"}
    )
    assert resp.json() == {
        "tools_added": 214,
        "tools_updated": 0,
        "machines_added": 4,
        "machines_updated": 0,
    }
    assert tooling_client.get(f"{URL}/{shop}/warnings").json() == []
    summary = tooling_client.get(f"{URL}/{shop}/summary").json()
    assert summary["warnings_count"] == 0 and summary["machines_owned"] == 4
    assert summary["tools_owned_qty"] == summary["tools_available_qty"] > 214
    assert summary["last_availability_update"]["by"] == "Asha"
    logged = events(tooling_client, shop, limit=200)
    assert len(logged) == 200 and {e["action"] for e in logged} == {"kit_applied"}
    assert logged[0]["new_value"]["kit_code"] == KIT

    again = tooling_client.post(f"{URL}/{shop}/apply-kit", json={"kit_code": KIT})
    assert again.json() == {
        "tools_added": 0,
        "tools_updated": 0,
        "machines_added": 0,
        "machines_updated": 0,
    }
    assert events(tooling_client, shop, limit=1)[0]["changed_by"] == "Asha"  # nothing new logged


def test_kit_raises_counts_but_never_lowers_them(tooling_client, shop):
    put_tool(tooling_client, shop, DRILL, 99)  # kit has 5
    tooling_client.put(f"{URL}/{shop}/machines/{VMC}", json={"qty_owned": 3})  # kit has 1
    resp = tooling_client.post(f"{URL}/{shop}/apply-kit", json={"kit_code": KIT}).json()
    assert (resp["tools_added"], resp["tools_updated"], resp["machines_added"]) == (213, 0, 3)
    tools = {
        i["tool_code"]: i["qty_owned"]
        for i in tooling_client.get(f"{URL}/{shop}/tools", params={"q": DRILL}).json()["items"]
    }
    assert tools[DRILL] == 99
    machines = {
        m["machine_code"]: m["qty_owned"]
        for m in tooling_client.get(f"{URL}/{shop}/machines").json()
    }
    assert machines[VMC] == 3


def test_unknown_kit_is_404(tooling_client, shop):
    resp = tooling_client.post(f"{URL}/{shop}/apply-kit", json={"kit_code": "NO-KIT"})
    assert error(resp, 404, "KIT_NOT_FOUND") == {"kit_code": "NO-KIT"}


# ── warnings ─────────────────────────────────────────────────────────────────
def test_insert_holder_and_machine_warnings(tooling_client, shop):  # acceptance criterion 7
    def warnings():
        return {
            (w["warning"], w["tool_code"])
            for w in tooling_client.get(f"{URL}/{shop}/warnings").json()
        }

    put_tool(tooling_client, shop, INSERT, 10)
    assert warnings() == {("insert_without_holder", INSERT), ("no_machine_for_tool", INSERT)}
    put_tool(tooling_client, shop, HOLDER, 1)
    assert warnings() == {("no_machine_for_tool", INSERT), ("no_machine_for_tool", HOLDER)}
    tooling_client.put(f"{URL}/{shop}/machines/{LATHE}", json={"qty_owned": 1})
    assert warnings() == set()
    assert tooling_client.get(f"{URL}/{shop}/summary").json()["warnings_count"] == 0

    tooling_client.delete(f"{URL}/{shop}/tools/{INSERT}")
    assert warnings() == {("holder_without_insert", HOLDER)}


def test_milling_machine_does_not_clear_a_turning_warning(tooling_client, shop):
    put_tool(tooling_client, shop, HOLDER, 1)
    tooling_client.put(f"{URL}/{shop}/machines/{VMC}", json={"qty_owned": 1})
    kinds = {w["warning"] for w in tooling_client.get(f"{URL}/{shop}/warnings").json()}
    assert "no_machine_for_tool" in kinds


# ── machines ─────────────────────────────────────────────────────────────────
def test_machine_put_list_and_delete(tooling_client, shop, db):
    row = tooling_client.put(
        f"{URL}/{shop}/machines/{LATHE}", json={"qty_owned": 2, "note": "bay 2"}
    ).json()
    assert (
        row["qty_owned"],
        row["qty_available"],
        row["machine_kind"],
        row["origin"],
        row["note"],
    ) == (2, 2, "turning", "catalogue", "bay 2")
    db.execute(
        "UPDATE shop_machines SET qty_available = 1, unavailable_reason = 'maintenance' "
        "WHERE shop_code = %s AND machine_code = %s",
        (shop, LATHE),
    )
    row = tooling_client.put(f"{URL}/{shop}/machines/{LATHE}", json={"qty_owned": 1}).json()
    assert (row["qty_available"], row["unavailable_reason"], row["clamped"], row["note"]) == (
        1,
        None,
        False,
        "bay 2",
    )
    assert [m["machine_code"] for m in tooling_client.get(f"{URL}/{shop}/machines").json()] == [
        LATHE
    ]
    assert tooling_client.delete(f"{URL}/{shop}/machines/{LATHE}").status_code == 204
    error(tooling_client.delete(f"{URL}/{shop}/machines/{LATHE}"), 404, "NOT_OWNED")
    assert [e["action"] for e in events(tooling_client, shop)] == [
        "removed",
        "qty_owned_changed",
        "added",
    ]


def test_machine_errors(tooling_client, shop):
    error(
        tooling_client.put(f"{URL}/{shop}/machines/NO-MACHINE", json={"qty_owned": 1}),
        404,
        "MACHINE_NOT_FOUND",
    )
    error(
        tooling_client.put(f"{URL}/{shop}/machines/{VMC}", json={"qty_owned": 0}),
        422,
        "INVALID_QTY",
    )


def test_custom_machine(tooling_client, shop, db):
    resp = tooling_client.post(
        f"{URL}/{shop}/machines/custom",
        json={
            "machine_type": "VMC_3AX",
            "make": "Acme",
            "model": "Mill 600 / II",
            "qty_owned": 2,
            "specs": {"max_rpm": 8000, "spindle_interface": "BT40", "x_travel_mm": 600},
            "updated_by": "Asha",
        },
    )
    assert resp.status_code == 201, resp.text
    row = resp.json()
    code = row["machine_code"]
    assert code.startswith("USR-MILL-600-II-") and len(code) == len("USR-MILL-600-II-") + 6
    assert (row["origin"], row["make"], row["model"], row["qty_owned"], row["qty_available"]) == (
        "user_entered",
        "Acme",
        "Mill 600 / II",
        2,
        2,
    )
    stored = db.execute(
        "SELECT origin, source_id, max_rpm, spindle_interface, is_generic_profile "
        "FROM machines WHERE machine_code = %s",
        (code,),
    ).fetchone()
    assert stored == ("user_entered", "USER-ENTERED", 8000, "BT40", False)
    event = events(tooling_client, shop)[0]
    assert event["action"] == "added" and event["new_value"]["custom"] is True


def test_custom_machine_rejects_unknown_type_and_specs(tooling_client, shop):
    resp = tooling_client.post(
        f"{URL}/{shop}/machines/custom", json={"machine_type": "LASER", "model": "X"}
    )
    details = error(resp, 422, "UNKNOWN_MACHINE_TYPE")
    assert details["machine_type"] == "LASER" and "VMC_3AX" in details["allowed"]
    error(
        tooling_client.post(
            f"{URL}/{shop}/machines/custom",
            json={"machine_type": "VMC_3AX", "model": "X", "specs": {"colour": "red"}},
        ),
        422,
        "VALIDATION_ERROR",
    )
    assert tooling_client.get(f"{URL}/{shop}/machines").json() == []


# ── events ───────────────────────────────────────────────────────────────────
def test_events_newest_first_with_limit(tooling_client, shop):
    for qty in (1, 2, 3):
        put_tool(tooling_client, shop, DRILL, qty)
    logged = events(tooling_client, shop, limit=2)
    assert [e["new_value"]["qty_owned"] for e in logged] == [3, 2]
    error(tooling_client.get(f"{URL}/{shop}/events", params={"limit": 0}), 422, "VALIDATION_ERROR")
    error(
        tooling_client.get(f"{URL}/{shop}/events", params={"limit": 201}), 422, "VALIDATION_ERROR"
    )
