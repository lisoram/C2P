"""Module 4, Phase E: features in readable form with their main size (labels.py)."""

import pytest

from app.schemas.part_model import FEATURE_TYPES, Feature
from app.services.process_plan.labels import SHORT_NAMES, feature_label


def f(ftype, quantity=1, **params):
    return Feature.model_validate({
        "id": "F3", "type": ftype, "params": params, "location": {"face": "unknown"},
        "quantity": quantity, "confidence": "high", "origin": "user",
    })  # fmt: skip


@pytest.mark.parametrize(
    ("feature", "label"),
    [
        (f("ID_BORE", diameter=51, depth=76), "F3 · bore Ø51"),
        (f("THREADED_HOLE", 2, thread_designation="M6"), "F3 · M6 tapped hole x2"),
        (f("THREADED_HOLE", thread_designation="3/8-16 UNC-2B"), "F3 · 3/8-16 UNC-2B tapped hole"),
        (f("HOLE", 4, diameter=6.6, through=True), "F3 · hole Ø6.6 x4"),
        (f("COUNTERBORED_HOLE", thread_designation="M8"), "F3 · M8 counterbored hole"),
        (f("COUNTERSUNK_HOLE", diameter=9, csk_diameter=18), "F3 · countersunk hole Ø9"),
        (f("CHAMFER_EDGE", size=0.5, angle=45), "F3 · chamfer 0.5 x 45°"),
        (f("CHAMFER_EDGE", size=1), "F3 · chamfer 1"),
        (f("PLANAR_FACE", length=80, width=50), "F3 · flat face 80 x 50"),
        (f("POCKET", length=40, width=20, depth=8), "F3 · pocket 40 x 20, depth 8"),
        (f("POCKET", width=20, depth=8), "F3 · pocket, width 20, depth 8"),
        (f("SLOT", width=12, depth=6, length=50), "F3 · slot width 12, depth 6"),
        (f("STEP_SHOULDER", depth=5, width=10), "F3 · step width 10, depth 5"),
        (f("PROFILE_2D", depth=20), "F3 · outside profile, depth 20"),
        (f("SURFACE_3D"), "F3 · 3D surface"),
        (f("TURNED_FACE", diameter=64), "F3 · turned face Ø64"),
        (f("OD_CYLINDER", diameter=60, length=8), "F3 · outer diameter Ø60"),
        (f("OD_PROFILE", max_diameter=40), "F3 · outer profile Ø40 max"),
        (f("AXIAL_HOLE", diameter=8.5, depth=20), "F3 · axial hole Ø8.5"),
        (f("GROOVE_OD", width=2.2, depth=1, diameter=30), "F3 · outer groove Ø30, width 2.2"),
        (f("GROOVE_ID", width=3, depth=1, diameter=40), "F3 · inner groove Ø40, width 3"),
        (f("THREAD_OD", thread_designation="M20x1.5", length=15), "F3 · M20x1.5 outer thread"),
        (f("THREAD_ID", thread_designation="2-7/8-12 UN-2B", depth=10),
         "F3 · 2-7/8-12 UN-2B inner thread"),
        (f("PART_OFF", diameter=64), "F3 · part-off Ø64"),
        (f("OD_CYLINDER", diameter=1250.125), "F3 · outer diameter Ø1250.125"),
    ],
)  # fmt: skip
def test_label(feature, label):
    assert feature_label(feature) == label


def test_a_size_the_part_model_does_not_give_is_left_out():
    assert feature_label(f("ID_BORE")) == "F3 · bore"
    assert feature_label(f("THREADED_HOLE", 3)) == "F3 · tapped hole x3"
    assert feature_label(f("SLOT")) == "F3 · slot"


def test_every_feature_type_has_a_short_name():
    assert set(SHORT_NAMES) == set(FEATURE_TYPES)
