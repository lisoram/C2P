"""Module 3: two writers on the same rows at the same time.

Deterministic, no sleeps-and-hope: the "other writer" is a second database transaction
that takes the row lock first and holds it. The API request runs in a thread; the test
waits until Postgres reports that request as blocked on a lock, then lets the other
writer commit (or forces a deadlock), and checks the API's answer. Whatever happens,
the API must answer with a normal result or a clean error in the standard envelope,
never a 500, and free must never exceed owned.
"""

import time
from collections.abc import Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager

import psycopg
import pytest

from tests.integration.shop_helpers import DRILL, URL, error, put_tool

HOLDER_L = "TH-PCLNL2525M12"  # Python sorts this first ...
HOLDER_B = "THB-SNR0016Q11"  # ... Postgres (en_US collation) sorts this first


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


def wait_until_blocked(db, tooling_db, request: Future, timeout: float = 15) -> None:
    """Until a session of the test database waits for a lock (the API request)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        assert not request.done(), f"the request finished without waiting: {request.result()}"
        waiting = db.execute(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = %s AND wait_event_type = 'Lock'",
            (tooling_db.name,),
        ).fetchone()[0]
        if waiting:
            return
        time.sleep(0.02)
    raise AssertionError("the API request never waited for the other writer's lock")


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


@pytest.mark.xfail(
    strict=True,
    reason="today: plain-text 500. Fix (consistent lock order + 409 CONCURRENT_UPDATE) "
    "pending a decision",
)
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
    error(resp, 409, "CONCURRENT_UPDATE")
    assert row(db, shop, HOLDER_L) == (1, 1, None)  # nothing of the bulk request was saved
    assert row(db, shop, HOLDER_B) == (1, 1, None)
