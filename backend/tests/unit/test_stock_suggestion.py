"""
Module 2.5, Step 3: stock suggestion (pure functions, no database).

Rules under test:
- needed size = bounding box + allowance on every side (2 x allowance per axis)
- prismatic parts get a block or plate, round (turned) parts a round bar
- the part may be turned 90 degrees in the stock (a 46 x 66 block is a 66 x 46 block)
- "round up to the nearest size" = the smallest available stock (by volume) that holds it;
  ties are broken by shape, size and id, so the answer never depends on catalogue order
- the stock must be larger than the part on every axis, even with zero allowance
- no stock for the material, or none big enough -> no_stock_fits;
  only sizes marked not available would fit -> not_available (a different flag)
"""

import math
import random
import uuid

import pytest

from app.schemas.part_model import BoundingBox, Feature
from app.services.part_model.stock import is_round_part, stock_fits, suggest_stock


def item(shape, material, available=True, **dims):
    return {
        "id": uuid.uuid5(uuid.NAMESPACE_URL, f"{shape}{material}{sorted(dims.items())}"),
        "shape": shape,
        "material_code": material,
        "dimensions": dims,
        "available": available,
    }


CATALOG = [
    item("block", "AL_6061_T6", x=50, y=50, z=25),
    item("block", "AL_6061_T6", x=75, y=50, z=30),
    item("block", "AL_6061_T6", x=100, y=75, z=40),
    item("block", "AL_6061_T6", x=150, y=100, z=50),
    item("plate", "AL_6061_T6", x=200, y=150, z=12),
    item("plate", "AL_6061_T6", x=300, y=200, z=20),
    item("round_bar", "AL_6061_T6", diameter=25, length=100),
    item("round_bar", "AL_6061_T6", diameter=40, length=150),
    item("round_bar", "AL_6061_T6", diameter=63, length=200),
    item("block", "MS_E250", x=50, y=50, z=25),
    item("block", "MS_E250", x=100, y=75, z=40),
]


def box(x, y, z):
    return BoundingBox(x=x, y=y, z=z)


def suggest(bbox, material="AL_6061_T6", allowance=3.0, catalog=CATALOG, round_part=False):
    return suggest_stock(bbox, material, catalog, allowance, round_part=round_part)


def dims(suggestion):
    return suggestion.stock.dimensions.model_dump(exclude={"unit"})


# ── the spec example ────────────────────────────────────────────────────────
def test_spec_example_60x40x20_with_3mm_gets_the_75x50x30_block():
    s = suggest(box(60, 40, 20))
    assert s.status == "suggested"
    assert dims(s) == {"x": 75, "y": 50, "z": 30}
    assert s.required_dimensions.model_dump(exclude={"unit"}) == {"x": 66, "y": 46, "z": 26}
    assert s.stock.shape == "block"
    assert s.stock.material_code == "AL_6061_T6"
    assert s.stock.source == "suggested"
    assert s.stock.allowance_per_side_mm == 3
    assert s.stock.catalog_id == CATALOG[1]["id"]
    assert s.reason is None


def test_exact_fit_after_allowance_is_accepted():
    # 69 x 44 x 24 + 6 = 75 x 50 x 30
    assert dims(suggest(box(69, 44, 24))) == {"x": 75, "y": 50, "z": 30}


def test_one_tenth_of_a_mm_too_big_moves_to_the_next_size():
    assert dims(suggest(box(69.1, 44, 24))) == {"x": 100, "y": 75, "z": 40}


def test_allowance_changes_the_answer():
    assert dims(suggest(box(60, 40, 20), allowance=0)) == {"x": 75, "y": 50, "z": 30}
    assert dims(suggest(box(44, 44, 20), allowance=0)) == {"x": 50, "y": 50, "z": 25}
    assert dims(suggest(box(44, 44, 20), allowance=3)) == {"x": 75, "y": 50, "z": 30}
    assert dims(suggest(box(44, 44, 20), allowance=10)) == {"x": 100, "y": 75, "z": 40}


def test_zero_allowance_still_needs_a_bigger_stock():
    """The confirm gate requires stock larger than the part on every axis."""
    # not 50 x 50 x 25 (equal), not 75 x 50 x 30 (50 is not larger than 50)
    assert dims(suggest(box(50, 50, 25), allowance=0)) == {"x": 100, "y": 75, "z": 40}


# ── orientation ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "part, expected",
    [
        ((60, 40, 20), {"x": 75, "y": 50, "z": 30}),
        ((40, 60, 20), {"x": 50, "y": 75, "z": 30}),
        ((20, 40, 60), {"x": 30, "y": 50, "z": 75}),
        ((40, 20, 60), {"x": 50, "y": 30, "z": 75}),
    ],
)
def test_the_part_may_be_turned_and_the_stock_is_given_in_the_parts_axes(part, expected):
    s = suggest(box(*part))
    assert dims(s) == expected
    assert stock_fits(box(*part), s.stock, round_part=False, allowance_mm=3)


def test_a_thin_part_gets_a_plate():
    # 180 x 120 x 8 + 6 = 186 x 126 x 14: no block, plate 200 x 150 x 12 too thin
    s = suggest(box(180, 120, 8))
    assert (s.stock.shape, dims(s)) == ("plate", {"x": 300, "y": 200, "z": 20})
    s = suggest(box(180, 120, 5))
    assert (s.stock.shape, dims(s)) == ("plate", {"x": 200, "y": 150, "z": 12})


def test_smallest_volume_wins_over_listing_order():
    s = suggest(box(40, 40, 10), allowance=0)
    assert dims(s) == {"x": 50, "y": 50, "z": 25}  # 62 500 mm3, not the plate


def test_smallest_volume_wins_over_the_smallest_longest_side():
    cube = item("block", "AL_6061_T6", x=60, y=60, z=60)  # 216 000 mm3, longest side 60
    bar_like = item("block", "AL_6061_T6", x=80, y=30, z=30)  # 72 000 mm3, longest side 80
    s = suggest(box(25, 25, 25), allowance=0, catalog=[cube, bar_like])
    assert s.stock.catalog_id == bar_like["id"]


# ── determinism ─────────────────────────────────────────────────────────────
def test_same_input_same_answer_whatever_the_catalogue_order():
    expected = suggest(box(60, 40, 20))
    rng = random.Random(7)
    for _ in range(25):
        shuffled = CATALOG[:]
        rng.shuffle(shuffled)
        assert suggest(box(60, 40, 20), catalog=shuffled) == expected


def test_equal_volumes_are_broken_by_shape_then_size_then_id():
    a = item("block", "AL_6061_T6", x=80, y=40, z=30)  # 96 000
    b = item("block", "AL_6061_T6", x=60, y=40, z=40)  # 96 000
    c = item("plate", "AL_6061_T6", x=120, y=80, z=10)  # 96 000, too thin anyway
    for catalog in ([a, b, c], [c, b, a], [b, c, a]):
        s = suggest(box(30, 30, 20), allowance=0, catalog=catalog)
        assert s.stock.catalog_id == b["id"]  # sorted size (60,40,40) < (80,40,30)


# ── round parts ─────────────────────────────────────────────────────────────
def test_round_part_gets_a_round_bar():
    # 30 dia x 90 long + 3 per side = 36 x 96 -> bar 40 x 150
    s = suggest(box(30, 30, 90), round_part=True)
    assert s.status == "suggested"
    assert s.stock.shape == "round_bar"
    assert dims(s) == {"diameter": 40, "length": 150}
    assert s.required_dimensions.model_dump(exclude={"unit"}) == {"diameter": 36, "length": 96}


def test_round_part_needs_diameter_and_length():
    # 36 dia + 6 = 42 > 40 -> 63 bar even though the length would fit the 40 bar
    assert dims(suggest(box(36, 36, 50), round_part=True)) == {"diameter": 63, "length": 200}


def test_round_part_with_no_equal_sides_waits_for_the_turning_axis():
    """Until Step 5 fix 3 this guessed (larger of x / y, length z); now the user picks."""
    assert suggest(box(18, 33, 50), round_part=True).status == "missing_input"
    picked = BoundingBox(x=18, y=33, z=50, turning_axis="z")
    assert dims(suggest(picked, round_part=True)) == {"diameter": 40, "length": 150}


def test_round_part_never_gets_a_block_and_prismatic_never_a_bar():
    s = suggest(box(30, 30, 90), material="MS_E250", round_part=True)
    assert s.status == "no_stock_fits"
    assert "round bar" in s.reason and "MS_E250" in s.reason
    s = suggest(box(20, 20, 300), round_part=False)  # 26 x 26 x 306: no block or plate
    assert s.status == "no_stock_fits"


# ── nothing suitable ────────────────────────────────────────────────────────
def test_material_without_stock_is_no_stock_fits():
    s = suggest(box(10, 10, 10), material="EN8_C40")
    assert s.status == "no_stock_fits"
    assert s.stock is None
    assert s.reason == "The catalogue has no block or plate of EN8_C40. Enter the stock by hand."


def test_part_larger_than_every_stock_is_no_stock_fits():
    s = suggest(box(400, 100, 10))
    assert s.status == "no_stock_fits"
    assert s.stock is None
    assert s.reason == (
        "No block or plate of AL_6061_T6 holds the part with 3 mm per side "
        "(406 x 106 x 16 mm needed). Enter the stock by hand."
    )
    assert s.required_dimensions.model_dump(exclude={"unit"}) == {"x": 406, "y": 106, "z": 16}


def test_only_unavailable_sizes_fit_is_not_available():
    catalog = [
        item("block", "AL_6061_T6", x=50, y=50, z=25),
        item("block", "AL_6061_T6", available=False, x=75, y=50, z=30),
    ]
    s = suggest(box(60, 40, 20), catalog=catalog)
    assert s.status == "not_available"
    assert s.stock is None
    assert "75 x 50 x 30" in s.reason and "not available" in s.reason


def test_unavailable_sizes_are_skipped_when_an_available_one_fits():
    catalog = [
        item("block", "AL_6061_T6", available=False, x=75, y=50, z=30),
        item("block", "AL_6061_T6", x=100, y=75, z=40),
    ]
    assert dims(suggest(box(60, 40, 20), catalog=catalog)) == {"x": 100, "y": 75, "z": 40}


@pytest.mark.parametrize(
    "bbox, material, reason",
    [
        (None, "AL_6061_T6", "The part's bounding box is missing"),
        (box(60, 40, 20), None, "The part's material is not set"),
    ],
)
def test_missing_input(bbox, material, reason):
    s = suggest(bbox, material=material)
    assert s.status == "missing_input"
    assert s.stock is None
    assert s.reason.startswith(reason)


def test_negative_allowance_is_a_programming_error():
    with pytest.raises(ValueError):
        suggest(box(60, 40, 20), allowance=-1)


# ── stock_fits (also used by the confirm gate for user-entered stock) ───────
def stock(shape, **d):
    from app.schemas.part_model import Stock

    return Stock(shape=shape, dimensions=d, material_code="AL_6061_T6", source="user")


@pytest.mark.parametrize(
    "part, s, round_part, fits",
    [
        ((60, 40, 20), stock("block", x=61, y=41, z=21), False, True),
        ((60, 40, 20), stock("block", x=21, y=61, z=41), False, True),  # turned
        ((60, 40, 20), stock("block", x=60, y=41, z=21), False, False),  # equal is not larger
        ((60, 40, 20), stock("plate", x=100, y=100, z=19), False, False),
        ((30, 30, 90), stock("round_bar", diameter=31, length=91), True, True),
        ((30, 30, 90), stock("round_bar", diameter=30, length=91), True, False),
        # a prismatic part cut from bar: the cross-section diagonal must fit
        ((20, 20, 50), stock("round_bar", diameter=29, length=51), False, True),
        ((20, 20, 50), stock("round_bar", diameter=28, length=51), False, False),
        ((50, 20, 20), stock("round_bar", diameter=29, length=51), False, True),  # any axis
        # a round part from a block
        ((30, 30, 90), stock("block", x=31, y=31, z=91), True, True),
    ],
)
def test_stock_fits(part, s, round_part, fits):
    assert stock_fits(box(*part), s, round_part=round_part) is fits


def test_stock_fits_with_allowance():
    s = stock("block", x=66, y=46, z=26)
    assert stock_fits(box(60, 40, 20), s, round_part=False, allowance_mm=3)
    assert not stock_fits(box(60, 40, 20), s, round_part=False, allowance_mm=3.5)
    assert math.isclose(66 - 2 * 3, 60)


# ── is_round_part ───────────────────────────────────────────────────────────
def feat(i, type_):
    return Feature(
        id=f"F{i}",
        type=type_,
        location={"face": "unknown"},
        source_refs=["features[0]"],
        confidence="high",
    )


@pytest.mark.parametrize(
    "types, expected",
    [
        (["OD_CYLINDER", "THREAD_OD"], True),
        (["OD_CYLINDER", "HOLE", "CHAMFER_EDGE"], True),  # turned, with a cross hole
        (["OD_CYLINDER", "SLOT"], True),  # turned, then a milled slot
        (["HOLE", "POCKET"], False),
        (["HOLE", "THREADED_HOLE", "CHAMFER_EDGE"], False),  # 'both' types alone: prismatic
        ([], False),
    ],
)
def test_is_round_part(types, expected):
    assert is_round_part([feat(i, t) for i, t in enumerate(types, 1)]) is expected


# ── round part: which axis is the length (found in the live model comparison) ──
@pytest.mark.parametrize(
    "part",
    [(30, 30, 90), (90, 30, 30), (30, 90, 30)],  # the two equal sides are the diameter
)
def test_round_part_axis_does_not_depend_on_which_side_gemini_called_z(part):
    s = suggest(box(*part), round_part=True)
    assert dims(s) == {"diameter": 40, "length": 150}
    assert s.required_dimensions.model_dump(exclude={"unit"}) == {"diameter": 36, "length": 96}


def test_round_part_axes():
    from app.services.part_model.stock import round_axes

    assert round_axes(box(216.916, 89.5096, 89.5096)) == (89.5096, 216.916)  # the locknut
    assert round_axes(box(89.5096, 89.5096, 216.916)) == (89.5096, 216.916)


# ── turning axis: never guessed ──────────────────────────────────────────────
@pytest.mark.parametrize(
    "sides, why",
    [
        ((50, 50, 50), "all three bounding-box sides are equal (50 x 50 x 50 mm)"),
        ((89.5, 89.49, 216.9), "no two bounding-box sides are equal (89.5 x 89.49 x 216.9 mm)"),
        ((18, 33, 50), "no two bounding-box sides are equal"),
    ],
)
def test_unclear_turning_axis_is_flagged_not_guessed(sides, why):
    from app.services.part_model.stock import (
        TurningAxisUnclear,
        round_axes,
        turning_axis,
        turning_axis_problem,
    )

    bbox = box(*sides)
    assert turning_axis(bbox) is None
    assert why in turning_axis_problem(bbox)
    assert turning_axis_problem(bbox).endswith("Pick the turning axis (x, y or z).")
    with pytest.raises(TurningAxisUnclear):
        round_axes(bbox)
    with pytest.raises(TurningAxisUnclear):
        stock_fits(bbox, stock("round_bar", diameter=300, length=300), round_part=True)

    s = suggest(bbox, round_part=True)
    assert (s.status, s.stock, s.required_dimensions) == ("missing_input", None, None)
    assert s.reason.startswith("Turning axis unclear: ") and why in s.reason


def test_a_prismatic_part_needs_no_turning_axis():
    assert suggest(box(40, 40, 40)).status == "suggested"
    assert stock_fits(box(18, 33, 50), stock("block", x=20, y=35, z=52), round_part=False)


@pytest.mark.parametrize(
    "sides, axis, expected",
    [
        ((50, 50, 50), "z", (50, 50)),
        ((89.5, 89.49, 216.9), "z", (89.5, 216.9)),  # diameter: the larger of the other two
        ((216.9, 89.5, 89.49), "x", (89.5, 216.9)),
        ((30, 30, 90), "x", (90, 30)),  # the user's choice wins over the equal-sides rule
    ],
)
def test_the_users_turning_axis_is_used_as_given(sides, axis, expected):
    from app.services.part_model.stock import round_axes, turning_axis, turning_axis_problem

    bbox = BoundingBox(x=sides[0], y=sides[1], z=sides[2], turning_axis=axis)
    assert turning_axis(bbox) == axis and turning_axis_problem(bbox) is None
    assert round_axes(bbox) == expected
    assert suggest(bbox, round_part=True).status in ("suggested", "no_stock_fits")


def test_sides_equal_to_a_thousandth_count_as_equal():
    from app.services.part_model.stock import turning_axis

    assert turning_axis(box(89.5096, 89.50961, 216.916)) == "z"  # float noise only
    assert turning_axis(box(89.509, 89.51, 216.916)) is None  # 0.001 mm apart
