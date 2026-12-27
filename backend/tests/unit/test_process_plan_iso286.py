"""
Module 4: IT grade derived from a +/- or limits size tolerance (ISO 286-1).
"""

import itertools

import pytest

from app.schemas.part_model import FeatureTolerance
from app.services.process_plan import iso286
from tests.unit.test_process_plan_operations import feat, ops, run


# ── the table ────────────────────────────────────────────────────────────────
def test_table_shape_and_order():
    rows = iso286.IT_TABLE_UM
    assert len(rows) == 13
    assert rows[0][0] == 0 and rows[-1][1] == 500
    assert all(prev[1] == nxt[0] for prev, nxt in itertools.pairwise(rows))  # contiguous
    for _, _, widths in rows:
        assert len(widths) == 18  # IT1..IT18
        assert all(a < b for a, b in itertools.pairwise(widths))  # looser grade, wider
    for g in range(18):
        column = [widths[g] for _, _, widths in rows]
        assert all(a <= b for a, b in itertools.pairwise(column)), g  # larger size, wider


def test_spot_values():
    assert iso286.row_for(10)[2][7 - 1] == 15  # Ø10 H7: +0.015
    assert iso286.row_for(73)[2][6 - 1] == 19
    assert iso286.row_for(88.9)[2][7 - 1] == 35


@pytest.mark.parametrize(
    "size, expected",
    [(0.5, (0, 3)), (3, (0, 3)), (3.001, (3, 6)), (50, (30, 50)), (50.001, (50, 80)),
     (500, (400, 500)), (500.001, None)],
)  # fmt: skip
def test_size_row_is_above_a_up_to_and_including_b(size, expected):
    row = iso286.row_for(size)
    assert (row[:2] if row else None) == expected


@pytest.mark.parametrize(
    "size, band, grade",
    [
        (73.4822, 0.0254, 6),  # 19 <= 25.4 < 30
        (10, 0.015, 7),  # exactly IT7
        (10, 0.0149, 6),
        (51, 0.1, 9),  # 74 <= 100 < 120
        (73.66, 0.508, 13),  # 460 <= 508 < 740
        (10, 3, 18),
    ],
)
def test_loosest_grade_not_wider_than_the_band(size, band, grade):
    assert iso286.grade_from_band(size, band).grade == grade


def test_no_grade_tighter_than_it1_or_outside_the_table():
    tight = iso286.grade_from_band(10, 0.0005)
    assert tight.grade is None and "tighter than IT1 (0.001 mm)" in tight.problem
    big = iso286.grade_from_band(600, 0.1)
    assert big.grade is None and "outside the ISO 286-1 table" in big.problem


# ── derived on a feature ─────────────────────────────────────────────────────
def limits(lower, upper, nominal, text=None, ref="tolerances[3]", unit="mm"):
    return FeatureTolerance(source_ref=ref, tol_type="limits", lower_mm=lower, upper_mm=upper,
                            nominal_mm=nominal, text=text, text_unit=unit)  # fmt: skip


def plus_minus(upper, lower, nominal, text=None, ref="tolerances[3]"):
    return FeatureTolerance(source_ref=ref, tol_type="plus_minus", upper_mm=upper, lower_mm=lower,
                            nominal_mm=nominal, text=text, text_unit="mm")  # fmt: skip


def test_inch_limits_on_a_bore_give_it6_and_a_precision_bore():
    """The locknut's Ø2.893-2.894" bore: band 0.001" = 0.0254 mm from the exact inch
    conversion (the drawing's rounded [73.49-73.50] would give 0.01 mm, IT5)."""
    tol = limits(73.4822, 73.5076, 73.4822, "Ø2.893-2.894 [73.49-73.50]", unit="inch")
    r = run(feat("ID_BORE", diameter=73.4822, depth=16.002, tolerances=[tol]))
    assert r.inputs.it_grade == 6
    assert r.rule_id == "ID-030"
    assert r.review_reasons == [
        (
            "Tolerance grade IT6 was worked out from the tolerance Ø2.893-2.894 [73.49-73.50] on "
            "Ø73.4822 (drawing tolerance 4). Check that IT6 is right. The band is 0.0254 mm: at least "
            "IT6 (0.019 mm) and less than IT7 (0.03 mm) in ISO 286-1 for sizes 50–80 mm."
        )
    ]


def test_inch_limits_on_a_diameter_give_finish_turning():
    tol = limits(88.8746, 88.9, 88.8746, "Ø3.499-3.500 [88.88-88.90]", unit="inch")
    r = run(feat("OD_CYLINDER", diameter=88.8746, length=69.85, tolerances=[tol]))
    assert (r.inputs.it_grade, r.rule_id) == (6, "OD-020")
    assert [o.optional for o in r.operations] == [False, False]


def test_one_sided_plus_minus_gives_it9_and_keeps_the_rule():
    r = run(feat("ID_BORE", diameter=51, depth=76, through=True, ra=3.2,
                 tolerances=[plus_minus(0.1, 0.0, 51, "+0.1")]))  # fmt: skip
    assert (r.inputs.it_grade, r.rule_id) == (9, "ID-040")
    assert r.review_reasons[0].startswith(
        "Tolerance grade IT9 was worked out from the tolerance +0.1 on Ø51 (drawing tolerance 4)."
    )


def test_width_tolerance_counts():
    pocket = run(feat("POCKET", length=40, width=20, depth=8, floor_ra=1.6,
                      tolerances=[plus_minus(0.1, 0.0, 20, "+0.1/0")]))  # fmt: skip
    assert pocket.inputs.it_grade == 10 and pocket.rule_id == "PK-010"
    assert " on width 20 (drawing tolerance 4)." in pocket.review_reasons[0]
    keyway = run(feat("SLOT", width=10, depth=5, length=40,
                      tolerances=[plus_minus(0, -0.036, 10, "0/-0.036")]))  # fmt: skip
    assert (keyway.inputs.it_grade, keyway.rule_id) == (9, "SL-010")


IT12_USED = "has no tolerance grade or fit code, so IT12 is used. Check it."


def test_tolerance_not_on_a_size_is_not_derived():
    depth_tol = plus_minus(0.1, -0.1, 20, "20 ±0.1")
    r = run(feat("HOLE", diameter=10, depth=20, tolerances=[depth_tol]))
    assert r.inputs.it_grade == 12
    assert r.review_reasons == [f"Tolerance 20 ±0.1 (drawing tolerance 4) {IT12_USED}"]


def test_tolerance_without_a_linked_size_is_not_derived():
    r = run(feat("HOLE", diameter=10, depth=20, tolerances=[plus_minus(0.1, -0.1, None, "±0.1")]))
    assert r.inputs.it_grade == 12 and IT12_USED in r.review_reasons[0]


def test_size_and_other_tolerance_together():
    r = run(feat("HOLE", diameter=10, depth=20, tolerances=[
        plus_minus(0.015, 0, 10, "Ø10 +0.015/0", ref="tolerances[1]"),
        plus_minus(0.2, -0.2, 20, "20 ±0.2", ref="tolerances[2]"),
    ]))  # fmt: skip
    assert (r.inputs.it_grade, r.rule_id) == (7, "HOLE-020")
    assert r.review_reasons[0].startswith(
        "Tolerance grade IT7 was worked out from the tolerance Ø10 +0.015/0 on Ø10"
    )
    assert r.review_reasons[1] == (
        "Tolerance 20 ±0.2 (drawing tolerance 3) is not on the feature's diameter or width, so it "
        "is not used for the tolerance grade. Check it."
    )


def test_threads_are_never_derived():
    r = run(feat("THREADED_HOLE", thread_designation="M8", depth=16, through=False,
                 tolerances=[limits(6.65, 6.9, 8, "minor Ø6.65-6.90")]))  # fmt: skip
    assert r.inputs.it_grade == 12
    assert r.review_reasons == [f"Tolerance minor Ø6.65-6.90 (drawing tolerance 4) {IT12_USED}"]


def test_it_grade_or_fit_code_present_means_no_derivation():
    tol = plus_minus(0.1, -0.1, 10, "±0.1")
    r = run(feat("HOLE", diameter=10, depth=20, it_grade=7, tolerances=[tol]))
    assert r.inputs.it_grade == 7 and not r.needs_review


def test_a_missing_limit_is_not_derived():
    r = run(feat("HOLE", diameter=10, depth=20, tolerances=[plus_minus(0.1, None, 10, "+0.1")]))
    assert r.inputs.it_grade == 12
    assert r.review_reasons == [f"Tolerance +0.1 (drawing tolerance 4) {IT12_USED}"]


def test_band_tighter_than_it1_says_why():
    r = run(feat("HOLE", diameter=10, depth=20, tolerances=[plus_minus(0.0005, 0, 10, "+0.0005")]))
    assert r.inputs.it_grade == 12
    assert r.review_reasons == [
        (
            "Tolerance +0.0005 (drawing tolerance 4): band 0.0005 mm is tighter than IT1 (0.001 "
            "mm) for sizes 6-10 mm, so no tolerance grade was worked out from it."
        ),
        f"Tolerance +0.0005 (drawing tolerance 4) {IT12_USED}",
    ]


def test_size_above_the_table_says_why():
    r = run(feat("OD_CYLINDER", diameter=600, length=50, tolerances=[plus_minus(0, -0.2, 600)]))
    assert r.inputs.it_grade == 12
    assert r.review_reasons[0].endswith(
        ": size 600 mm is outside the ISO 286-1 table, so no tolerance grade was worked out from it."
    )
    assert ops(r) == ["TURN_OD_ROUGH", "TURN_OD_FINISH"]
