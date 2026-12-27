"""Module 3: two writers on the same rows at the same time.

Deterministic, no sleeps-and-hope: the "other writer" is a second database transaction
that takes the row lock first and holds it. The API request runs in a thread; the test
waits until Postgres reports that request as blocked on a lock, then lets the other
writer commit (or forces a deadlock), and checks the API's answer. Whatever happens,
the API must answer with a normal result or a clean error in the standard envelope,
never a 500, and free must never exceed owned.

Every Module 3 write locks rows in one order (byte order, `lock_order` in
app/services/shop/common.py), so two API writers can't deadlock each other; a writer
outside the API that does deadlock with one gets that request a 409 CONCURRENT_UPDATE.
"""

import time
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager

import psycopg
import pytest

from tests.integration.shop_helpers import DRILL, URL, error, put_tool

HOLDER_L = "TH-PCLNL2525M12"  # byte order (Python, COLLATE "C") puts this first ...
HOLDER_B = "THB-SNR0016Q11"  # ... the database's en_US collation puts this first
CONCURRENT_UPDATE = (
    "Someone changed the same items at the same moment. Nothing was saved - please try again."
)


@contextmanager
def other_writer(tooling_db) -> Iterator[psycopg.Connection]:
    """A second writer's open transaction (rolled back unless the test commits it)."""
    conn = psycopg.connect(tooling_db.dsn)
    try:
        yield conn
    finally:
        conn.rollback()
        conn.close()


def in_background(call) -> Future:
    return ThreadPoolExecutor(max_workers=1).submit(call)


def wait_until_blocked(db, tooling_db, *requests: Future, timeout: float = 15) -> None:
    """Until as many sessions of the test database wait for a lock as there are requests."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for request in requests:
            assert not request.done(), f"a request finished without waiting: {request.result()}"
        waiting = db.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = %s AND wait_event_type = 'Lock'",
            (tooling_db.name,),
        ).fetchone()[0]
        if waiting >= len(requests):
            return
        time.sleep(0.02)
    activity = db.execute(
        "SELECT state, wait_event_type, wait_event, left(query, 120) FROM pg_stat_activity "
        "WHERE datname = %s",
        (tooling_db.name,),
    ).fetchall()
    raise AssertionError(f"the API requests never all waited for the lock: {activity}")


def row(db, shop, code):
    return db.execute(
        "SELECT qty_owned, qty_available, unavailable_reason FROM shop_tool_inventory "
        "WHERE shop_code = %s AND tool_code = %s",
        (shop, code),
    ).fetchone()


def lock_row(conn, shop, code):
    conn.execute(
        "SELECT 1 FROM shop_tool_inventory WHERE shop_code = %s AND tool_code = %s FOR UPDATE",
        (shop, code),
    )


# ── a writer finishes first; the API request then works on the new state ─────
def test_free_count_checked_against_the_owned_count_another_writer_just_saved(
    api, db, tooling_db, shop
):
    put_tool(api, shop, DRILL, 5)
    with other_writer(tooling_db) as other:
        lock_row(other, shop, DRILL)
        other.execute(
            "UPDATE shop_tool_inventory SET qty_owned = 2, qty_available = 2 "
            "WHERE shop_code = %s AND tool_code = %s",
            (shop, DRILL),
        )
        request = in_background(
            lambda: api.patch(
                f"{URL}/{shop}/availability",
                json={"tools": [{"tool_code": DRILL, "qty_available": 4}]},
            )
        )
        wait_until_blocked(db, tooling_db, request)
        other.commit()
    details = error(request.result(timeout=15), 422, "QTY_AVAILABLE_OUT_OF_RANGE")
    assert details["out_of_range"] == [
        {"item_kind": "tool", "code": DRILL, "qty_available": 4, "qty_owned": 2}
    ]
    assert row(db, shop, DRILL) == (2, 2, None)


def test_free_count_for_a_tool_another_writer_just_removed(api, db, tooling_db, shop):
    put_tool(api, shop, DRILL, 5)
    with other_writer(tooling_db) as other:
        other.execute(
            "DELETE FROM shop_tool_inventory WHERE shop_code = %s AND tool_code = %s", (shop, DRILL)
        )
        request = in_background(
            lambda: api.patch(
                f"{URL}/{shop}/availability",
                json={"tools": [{"tool_code": DRILL, "qty_available": 1}]},
            )
        )
        wait_until_blocked(db, tooling_db, request)
        other.commit()
    details = error(request.result(timeout=15), 404, "NOT_OWNED")
    assert details["not_owned"] == [{"item_kind": "tool", "code": DRILL}]


def test_owned_change_clamps_against_the_free_count_another_writer_just_saved(
    api, db, tooling_db, shop
):
    put_tool(api, shop, DRILL, 5)
    with other_writer(tooling_db) as other:
        lock_row(other, shop, DRILL)
        other.execute(
            "UPDATE shop_tool_inventory SET qty_available = 4, unavailable_reason = 'in_use' "
            "WHERE shop_code = %s AND tool_code = %s",
            (shop, DRILL),
        )
        request = in_background(lambda: put_tool(api, shop, DRILL, 2))
        wait_until_blocked(db, tooling_db, request)
        other.commit()
    resp = request.result(timeout=15)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["qty_owned"], body["qty_available"], body["clamped"]) == (2, 2, True)
    assert row(db, shop, DRILL) == (2, 2, None)


def test_two_writers_adding_the_same_new_tool(api, db, tooling_db, shop):
    with other_writer(tooling_db) as other:
        other.execute(
            "INSERT INTO shop_tool_inventory (shop_code, tool_code, qty_owned, qty_available) "
            "VALUES (%s, %s, 3, 3)",
            (shop, DRILL),
        )
        request = in_background(lambda: put_tool(api, shop, DRILL, 5))
        wait_until_blocked(db, tooling_db, request)  # waits on the uncommitted insert
        other.commit()
    resp = request.result(timeout=15)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert (body["qty_owned"], body["qty_available"]) == (5, 5)  # R2 on top of the other's 3
    assert row(db, shop, DRILL) == (5, 5, None)


# ── a writer that locks the same rows in the opposite order: deadlock ────────
@pytest.fixture
def victim_after(db, tooling_db):
    """Postgres aborts whichever session's deadlock_timeout runs out first. New sessions of
    the test database (the API's) get 3 s; the other writer sets 60 s, so the API request
    is always the one aborted."""
    db.execute(f"ALTER DATABASE \"{tooling_db.name}\" SET deadlock_timeout = '3s'")
    yield
    db.execute(f'ALTER DATABASE "{tooling_db.name}" RESET deadlock_timeout')


def test_deadlock_is_a_clean_conflict_error(api, db, tooling_db, shop, victim_after):
    put_tool(api, shop, HOLDER_L, 1)
    put_tool(api, shop, HOLDER_B, 1)
    with other_writer(tooling_db) as other:
        other.execute("SET LOCAL deadlock_timeout = '60s'")
        lock_row(other, shop, HOLDER_B)  # the other writer holds B ...
        request = in_background(  # ... the API locks L, then waits for B
            lambda: api.post(
                f"{URL}/{shop}/tools/bulk",
                json={
                    "items": [
                        {"tool_code": HOLDER_L, "qty_owned": 3},
                        {"tool_code": HOLDER_B, "qty_owned": 3},
                    ]
                },
            )
        )
        wait_until_blocked(db, tooling_db, request)
        lock_l = in_background(lambda: lock_row(other, shop, HOLDER_L))  # ... and now wants L
        resp = request.result(timeout=30)
        lock_l.result(timeout=30)
    assert resp.status_code != 500, resp.text
    assert resp.json() == {
        "error": {"code": "CONCURRENT_UPDATE", "message": CONCURRENT_UPDATE, "details": {}}
    }
    assert row(db, shop, HOLDER_L) == (1, 1, None)  # nothing of the bulk request was saved
    assert row(db, shop, HOLDER_B) == (1, 1, None)


# ── two API writers on the same new rows: one lock order, so no deadlock ──────
def test_kit_and_bulk_on_the_same_rows_both_succeed(api, db, tooling_db, shop):
    """The kit and a bulk request both want HOLDER_L and HOLDER_B, which byte order and the
    database collation sort differently. A third writer's uncommitted insert of HOLDER_L
    (first in byte order) makes both requests queue on it; then it goes away. Locking in
    one order, whoever gets HOLDER_L first also gets HOLDER_B first: both succeed. (With
    the kit in collation order, the kit held HOLDER_B already, and the two could deadlock.)"""
    assert api.get(f"{URL}/{shop}/summary").status_code == 200  # the engine's first connect, alone
    with other_writer(tooling_db) as other:
        other.execute(
            "INSERT INTO shop_tool_inventory (shop_code, tool_code, qty_owned, qty_available) "
            "VALUES (%s, %s, 1, 1)",
            (shop, HOLDER_L),
        )
        kit = in_background(
            lambda: api.post(f"{URL}/{shop}/apply-kit", json={"kit_code": "TYPICAL-JOB-SHOP"})
        )
        bulk = in_background(
            lambda: api.post(
                f"{URL}/{shop}/tools/bulk",
                json={
                    "items": [
                        {"tool_code": HOLDER_B, "qty_owned": 3},
                        {"tool_code": HOLDER_L, "qty_owned": 3},
                    ]
                },
            )
        )
        wait_until_blocked(db, tooling_db, kit, bulk)
        other.rollback()
    kit_resp, bulk_resp = kit.result(timeout=60), bulk.result(timeout=60)
    assert kit_resp.status_code == 200, kit_resp.text
    assert bulk_resp.status_code == 200, bulk_resp.text
    assert row(db, shop, HOLDER_L) == (3, 3, None)  # the kit only raises, never lowers
    assert row(db, shop, HOLDER_B) == (3, 3, None)
    assert (
        db.execute(
            "SELECT count(*) FROM shop_tool_inventory WHERE shop_code = %s", (shop,)
        ).fetchone()[0]
        == 214
    )


def test_lock_order_is_byte_order_for_every_tool_code(db):
    """Python's sorted() (bulk) and ORDER BY ... COLLATE "C" (kit, availability, reset) must
    agree on every code in the catalogue, including the non-ASCII ones (e.g. '●')."""
    in_db = [r[0] for r in db.execute('SELECT tool_code FROM tools ORDER BY tool_code COLLATE "C"')]
    assert len(in_db) == 5413
    assert in_db == sorted(in_db)
    by_collation = [r[0] for r in db.execute("SELECT tool_code FROM tools ORDER BY tool_code")]
    assert by_collation != in_db  # why the explicit order matters


# ── deterministic: every multi-row write takes HOLDER_L before HOLDER_B ───────
def _probe_is_free(tooling_db, sql: str, params) -> bool:
    """Can a third writer take this row right now? (it gives up after 300 ms)"""
    with psycopg.connect(tooling_db.dsn) as probe:
        probe.execute("SET LOCAL lock_timeout = '300ms'")
        try:
            probe.execute(sql, params)
            return True
        except psycopg.errors.LockNotAvailable:
            return False
        finally:
            probe.rollback()


@pytest.mark.parametrize("operation", ["bulk", "availability", "reset"])
def test_existing_rows_are_locked_in_byte_order(api, db, tooling_db, shop, operation):
    for code in (HOLDER_L, HOLDER_B):
        put_tool(api, shop, code, 5)
    api.patch(  # 2 of 5 free, so reset has something to change
        f"{URL}/{shop}/availability",
        json={"tools": [{"tool_code": c, "qty_available": 2} for c in (HOLDER_L, HOLDER_B)]},
    )
    call = {
        "bulk": lambda: api.post(
            f"{URL}/{shop}/tools/bulk",
            json={
                "items": [
                    {"tool_code": HOLDER_B, "qty_owned": 6},
                    {"tool_code": HOLDER_L, "qty_owned": 6},
                ]
            },
        ),
        "availability": lambda: api.patch(
            f"{URL}/{shop}/availability",
            json={
                "tools": [
                    {"tool_code": HOLDER_B, "qty_available": 1},
                    {"tool_code": HOLDER_L, "qty_available": 1},
                ]
            },
        ),
        "reset": lambda: api.post(f"{URL}/{shop}/availability/reset"),
    }[operation]
    with other_writer(tooling_db) as other:
        lock_row(other, shop, HOLDER_L)  # first in byte order: the request must stop here
        request = in_background(call)
        wait_until_blocked(db, tooling_db, request)
        b_untouched = _probe_is_free(
            tooling_db,
            "SELECT 1 FROM shop_tool_inventory WHERE shop_code = %s AND tool_code = %s FOR UPDATE",
            (shop, HOLDER_B),
        )
        other.rollback()
    assert request.result(timeout=30).status_code == 200
    assert b_untouched, f"{operation} locked {HOLDER_B} before {HOLDER_L}"


def test_kit_adds_rows_in_byte_order(api, db, tooling_db, shop):
    assert api.get(f"{URL}/{shop}/summary").status_code == 200
    with other_writer(tooling_db) as other:
        other.execute(  # an uncommitted insert of HOLDER_L: the kit must stop here
            "INSERT INTO shop_tool_inventory (shop_code, tool_code, qty_owned, qty_available) "
            "VALUES (%s, %s, 1, 1)",
            (shop, HOLDER_L),
        )
        request = in_background(
            lambda: api.post(f"{URL}/{shop}/apply-kit", json={"kit_code": "TYPICAL-JOB-SHOP"})
        )
        wait_until_blocked(db, tooling_db, request)
        b_untouched = _probe_is_free(
            tooling_db,
            "INSERT INTO shop_tool_inventory (shop_code, tool_code, qty_owned, qty_available) "
            "VALUES (%s, %s, 1, 1) ON CONFLICT DO NOTHING",
            (shop, HOLDER_B),
        )
        other.rollback()
    assert request.result(timeout=60).status_code == 200
    assert b_untouched, f"the kit added {HOLDER_B} before {HOLDER_L}"
