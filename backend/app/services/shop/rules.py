"""
Module 3 business rules on owned / free counts. Pure functions (no database), so
each rule has its own unit test (tests/unit/test_shop_rules.py).

  R1  a newly owned item is fully free
  R2  owned up by N  -> free up by N (newly bought items are free)
  R3  owned down below free -> free clamped to owned ("clamped": true)
  R4  owned must be >= 1 (to stop owning something, delete it)
  R5  free must be 0..owned
  R6  free == owned -> no reason; free < owned and no reason given -> 'other'
  R7  the availability stamp moves only when the free count or reason changed
  R8  applying a kit: owned = max(existing, kit qty)
"""

from dataclasses import dataclass

from app.core.errors import AppError

MAX_QTY = 9999  # sanity limit (machines are SMALLINT in the database)


@dataclass(frozen=True)
class Counts:
    qty_owned: int
    qty_available: int
    unavailable_reason: str | None
    clamped: bool = False


def check_owned(qty_owned: int, code: str | None = None) -> None:
    """R4: 1..MAX_QTY. 0 means 'remove', which is a DELETE, not a count."""
    if not 1 <= qty_owned <= MAX_QTY:
        hint = " To stop owning it, remove it instead." if qty_owned < 1 else ""
        raise AppError(
            422,
            "INVALID_QTY",
            f"qty_owned must be between 1 and {MAX_QTY}, got {qty_owned}.{hint}",
            {"code": code, "qty_owned": qty_owned} if code else {"qty_owned": qty_owned},
        )


def reason_for(qty_available: int, qty_owned: int, reason: str | None) -> str | None:
    """R6."""
    if qty_available >= qty_owned:
        return None
    return reason or "other"


def newly_owned(qty_owned: int) -> Counts:
    """R1."""
    return Counts(qty_owned, qty_owned, None)


def owned_changed(current: Counts, qty_owned: int) -> Counts:
    """R2 / R3 (and R6 for the resulting reason)."""
    if qty_owned >= current.qty_owned:
        available = current.qty_available + (qty_owned - current.qty_owned)
        clamped = False
    else:
        available = min(current.qty_available, qty_owned)
        clamped = current.qty_available > qty_owned
    return Counts(
        qty_owned, available, reason_for(available, qty_owned, current.unavailable_reason), clamped
    )


def kit_target(existing_owned: int | None, kit_qty: int) -> int | None:
    """R8: the owned count after applying a kit, or None when nothing changes."""
    if existing_owned is None:
        return kit_qty
    return kit_qty if kit_qty > existing_owned else None


def available_in_range(qty_available: int, qty_owned: int) -> bool:
    """R5: 0..owned."""
    return 0 <= qty_available <= qty_owned


def availability_set(current: Counts, qty_available: int, reason: str | None) -> Counts:
    """Step 2: a new free count (R5 already checked) with the reason from the request (R6)."""
    return Counts(
        current.qty_owned, qty_available, reason_for(qty_available, current.qty_owned, reason)
    )


def availability_changed(before: Counts, after: Counts) -> bool:
    """R7."""
    return (before.qty_available, before.unavailable_reason) != (
        after.qty_available,
        after.unavailable_reason,
    )
