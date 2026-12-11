"""Module 3 rules R1-R4, R6, R8 (pure functions; database rules: integration tests)."""

import pytest

from app.core.errors import AppError
from app.services.shop import rules
from app.services.shop.rules import Counts


def test_r1_new_item_is_fully_free():
    assert rules.newly_owned(3) == Counts(3, 3, None)


@pytest.mark.parametrize(
    ("before", "owned", "after"),
    [
        (Counts(3, 3, None), 5, Counts(5, 5, None)),  # acceptance 4: 3 -> 5 makes free 3 -> 5
        (Counts(5, 2, "worn"), 8, Counts(8, 5, "worn")),  # +3 bought, all free; still 3 away
        (Counts(5, 5, None), 5, Counts(5, 5, None)),  # no change
    ],
)
def test_r2_owned_up_adds_the_same_to_free(before, owned, after):
    assert rules.owned_changed(before, owned) == after


def test_r3_owned_below_free_clamps():
    # acceptance 4: owned 5 -> 2 with free 4 gives free 2, clamped
    assert rules.owned_changed(Counts(5, 4, "in_use"), 2) == Counts(2, 2, None, clamped=True)


def test_r3_owned_down_but_still_above_free_is_not_clamped():
    assert rules.owned_changed(Counts(5, 1, "regrind"), 3) == Counts(3, 1, "regrind")


def test_r3_owned_down_to_exactly_free_is_not_clamped():
    assert rules.owned_changed(Counts(5, 2, "lost"), 2) == Counts(2, 2, None)


@pytest.mark.parametrize("qty", [0, -1, rules.MAX_QTY + 1])
def test_r4_owned_must_be_at_least_one(qty):
    with pytest.raises(AppError) as err:
        rules.check_owned(qty, "TOOL-X")
    assert err.value.status_code == 422
    assert err.value.code == "INVALID_QTY"
    assert err.value.details == {"code": "TOOL-X", "qty_owned": qty}


@pytest.mark.parametrize("qty", [1, rules.MAX_QTY])
def test_r4_valid_counts_pass(qty):
    rules.check_owned(qty)


@pytest.mark.parametrize(
    ("free", "owned", "reason", "expected"),
    [
        (3, 3, "worn", None),  # all free: no reason
        (2, 3, None, "other"),  # lowered without a reason
        (2, 3, "regrind", "regrind"),
        (0, 3, "lost", "lost"),
    ],
)
def test_r6_reason(free, owned, reason, expected):
    assert rules.reason_for(free, owned, reason) == expected


@pytest.mark.parametrize(
    ("existing", "kit_qty", "target"),
    [
        (None, 2, 2),  # not owned yet: add with the kit qty
        (1, 2, 2),  # fewer than the kit: raise to the kit qty
        (2, 2, None),  # same: nothing to do (idempotent)
        (5, 2, None),  # more than the kit: never lowered
    ],
)
def test_r8_kit_target_is_max(existing, kit_qty, target):
    assert rules.kit_target(existing, kit_qty) == target


@pytest.mark.parametrize(
    ("free", "owned", "ok"),
    [(0, 3, True), (3, 3, True), (-1, 3, False), (4, 3, False)],
)
def test_r5_free_must_be_between_zero_and_owned(free, owned, ok):
    assert rules.available_in_range(free, owned) is ok


@pytest.mark.parametrize(
    ("free", "reason", "expected"),
    [
        (1, "regrind", Counts(3, 1, "regrind")),  # reason kept
        (1, None, Counts(3, 1, "other")),  # R6: lowered, no reason -> other
        (3, "worn", Counts(3, 3, None)),  # R6: all free -> reason dropped
        (0, "lost", Counts(3, 0, "lost")),
    ],
)
def test_r6_step2_reason_follows_the_new_free_count(free, reason, expected):
    assert rules.availability_set(Counts(3, 2, "in_use"), free, reason) == expected


@pytest.mark.parametrize(
    ("after", "changed"),
    [
        (Counts(3, 2, "in_use"), False),  # same count and reason: no stamp, no event
        (Counts(3, 1, "in_use"), True),  # count changed
        (Counts(3, 2, "worn"), True),  # only the reason changed
        (Counts(5, 2, "in_use"), False),  # owned alone is not an availability change
    ],
)
def test_r7_availability_changed(after, changed):
    assert rules.availability_changed(Counts(3, 2, "in_use"), after) is changed
