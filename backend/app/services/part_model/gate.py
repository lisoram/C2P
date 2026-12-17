"""
Module 2.5: the confirm gate. Pure: part model + stock in, every unmet condition out (all of
them, in a fixed order, per feature where relevant). Empty list = can be confirmed.

1. material_code resolved                         MATERIAL_MISSING
2. bounding box present                           BOUNDING_BOX_MISSING
   round part: turning axis known (stock.turning_axis)                TURNING_AXIS_UNCLEAR
3. at least one feature                           NO_FEATURES
4. per feature, in order:
   - every required param (tooling required_attributes) present      PARAM_MISSING (one each)
   - turned (rotational) type: axial position present                AXIAL_POSITION_MISSING
   - any other type: face known, or 'unknown' acknowledged           FACE_UNKNOWN
     (on a round part an axial position also places it)
5. stock present                                  STOCK_MISSING
6. stock material = part material                 STOCK_MATERIAL_MISMATCH
7. stock holds the part (stock.stock_fits)        STOCK_TOO_SMALL

A round part is one with a turned-only feature (stock.is_round_part, as in Step 3). User-added
features go through the same checks. 6 needs a part material and 7 a bounding box (and, for a
round part, a known turning axis); when those are missing, 1 / 2 already say so.
"""

from app.schemas.part_model import (
    ROTATIONAL_TYPES,
    BarDimensions,
    BoundingBox,
    Feature,
    GateIssue,
    PartFeatures,
    Stock,
)
from app.services.part_model.stock import (
    is_round_part,
    stock_fits,
    turning_axis,
    turning_axis_problem,
)


def _g(value: float) -> str:
    return f"{value:g}"


def _stock_text(stock: Stock) -> str:
    d = stock.dimensions
    if isinstance(d, BarDimensions):
        return f"{_g(d.diameter)} dia x {_g(d.length)} mm round bar"
    return f"{_g(d.x)} x {_g(d.y)} x {_g(d.z)} mm {stock.shape}"


def _box_text(bbox: BoundingBox) -> str:
    return f"{_g(bbox.x)} x {_g(bbox.y)} x {_g(bbox.z)} mm"


def _feature_issues(f: Feature, round_part: bool) -> list[GateIssue]:
    label = f"{f.id} ({f.type})"
    issues = [
        GateIssue(
            code="PARAM_MISSING",
            feature_id=f.id,
            feature_type=f.type,
            param=p,
            message=f"{label}: {p} missing",
        )
        for p in f.missing_params()
    ]
    if f.type in ROTATIONAL_TYPES:
        if f.location.axial_position is None:
            issues.append(
                GateIssue(
                    code="AXIAL_POSITION_MISSING",
                    feature_id=f.id,
                    feature_type=f.type,
                    message=f"{label}: axial position missing (distance from the left or right "
                    "end of the part)",
                )
            )
    elif (
        f.location.face == "unknown"
        and not f.location.face_acknowledged
        and not (round_part and f.location.axial_position is not None)
    ):
        place = "set a face or an axial position" if round_part else "set it"
        issues.append(
            GateIssue(
                code="FACE_UNKNOWN",
                feature_id=f.id,
                feature_type=f.type,
                message=f"{label}: face unknown - {place}, or acknowledge that it is unknown",
            )
        )
    return issues


def gate_issues(part: PartFeatures, stock: Stock | None) -> list[GateIssue]:
    issues: list[GateIssue] = []
    material = part.material.material_code
    if not material:
        issues.append(
            GateIssue(
                code="MATERIAL_MISSING",
                message="Material not set: choose it from the tooling materials list"
                + (f" (drawing says: {part.material.raw_text})" if part.material.raw_text else ""),
            )
        )
    if part.bounding_box is None:
        issues.append(
            GateIssue(
                code="BOUNDING_BOX_MISSING",
                message="Bounding box (overall size of the part) missing",
            )
        )
    round_part = is_round_part(part.features)
    axis_known = part.bounding_box is not None and (
        not round_part or turning_axis(part.bounding_box) is not None
    )
    if part.bounding_box is not None and not axis_known:
        issues.append(
            GateIssue(code="TURNING_AXIS_UNCLEAR", message=turning_axis_problem(part.bounding_box))
        )
    if not part.features:
        issues.append(GateIssue(code="NO_FEATURES", message="The part model has no features"))
    for f in part.features:
        issues += _feature_issues(f, round_part)

    if stock is None:
        issues.append(GateIssue(code="STOCK_MISSING", message="Stock missing"))
        return issues
    if material and stock.material_code != material:
        issues.append(
            GateIssue(
                code="STOCK_MATERIAL_MISMATCH",
                message=f"Stock material {stock.material_code} is not the part material {material}",
            )
        )
    bbox = part.bounding_box
    if axis_known and not stock_fits(bbox, stock, round_part=round_part):
        issues.append(
            GateIssue(
                code="STOCK_TOO_SMALL",
                message=f"Stock {_stock_text(stock)} cannot hold the part ({_box_text(bbox)}); it "
                "must be larger on every axis",
            )
        )
    return issues
