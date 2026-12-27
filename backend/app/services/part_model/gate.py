"""
Module 2.5: the confirm gate. Pure: part model + stock in, every unmet condition out (all of
them, in a fixed order, per feature where relevant). Empty list = can be confirmed.

1. material_code resolved                         MATERIAL_MISSING
2. bounding box present                           BOUNDING_BOX_MISSING
   round part: turning axis known (stock.turning_axis)                TURNING_AXIS_UNCLEAR
3. at least one feature                           NO_FEATURES
4. per feature, in order:
   - every required param (tooling required_attributes) present      PARAM_MISSING (one each)
   - no param outside the type's params (a row stored before         PARAM_NOT_ALLOWED
     generation / PATCH refused them)
   - no tolerance typed "limits" whose values look like deviations   TOLERANCE_TYPE_SUSPECT
     (zero / negative, or under 10 % of the nominal size): the type
     is fixed in verification, never converted here
   - turned (rotational) type: axial position present                AXIAL_POSITION_MISSING
   - any other type: face known, or 'unknown' acknowledged           FACE_UNKNOWN
     (on a round part an axial position also places it)
   every required verified fact used by a feature (or the bounding   UNASSIGNED_FACT
   box), or set aside with a reason (PartFeatures.unassigned_required, (one each)
   computed at generation and on every edit)
   no two coaxial internal features (bore, axial hole, internal       AXIAL_OVERLAP
   thread), or two outside ones (outside diameter, external thread),  (one per feature
   over the same stretch of the axis, when both positions come from   of each pair)
   the drawing's dimensions or the reviewer (axis.overlap_issues); a
   thread and the diameter it is cut on are not an overlap. With a
   position that is only the model's reading: a warning instead
   (AXIAL_OVERLAP_UNCERTAIN, overlap_warnings), never a block
5. stock present                                  STOCK_MISSING
6. stock material = part material                 STOCK_MATERIAL_MISMATCH
   stock shape fits the part: round bar for a round part, block /   STOCK_SHAPE_MISMATCH
   plate otherwise - unless the user acknowledged the shape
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
    FeatureTolerance,
    GateIssue,
    PartFeatures,
    Stock,
)
from app.services.part_model.axis import overlap_issues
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


DEVIATION_SHARE = 0.1  # "limits" under 10 % of the nominal size are deviations, not sizes
_SIZE_PARAMS = (
    "diameter",
    "length",
    "width",
    "depth",
    "max_diameter",
    "hole_diameter",
    "cbore_diameter",
    "csk_diameter",
    "size",
)


def _limits_problem(t: FeatureTolerance, f: Feature) -> str | None:
    """Why a tolerance typed 'limits' (upper / lower SIZE) looks like deviations; None if not.
    Nominal = the tolerance's linked dimension, else the feature's smallest size param."""
    values = [v for v in (t.upper_mm, t.lower_mm) if v is not None]
    if t.tol_type != "limits" or not values:
        return None
    if any(v <= 0 for v in values):
        return "a size cannot be zero or negative"
    sizes = [v for p in _SIZE_PARAMS if (v := getattr(f.params, p)) is not None and v > 0]
    nominal = t.nominal_mm or min(sizes, default=None)
    if nominal is None or max(values) >= DEVIATION_SHARE * nominal:
        return None
    return f"far smaller than the nominal size {_g(nominal)} mm"


def _tolerance_issues(f: Feature, label: str) -> list[GateIssue]:
    issues = []
    for t in f.tolerances:
        why = _limits_problem(t, f)
        if why is None:
            continue
        values = " / ".join(_g(v) if v is not None else "-" for v in (t.upper_mm, t.lower_mm))
        what = f"{t.text!r}" if t.text else "a tolerance"
        ref = f" ({t.source_ref})" if t.source_ref else ""
        issues.append(
            GateIssue(
                code="TOLERANCE_TYPE_SUSPECT",
                feature_id=f.id,
                feature_type=f.type,
                message=f"{label}: tolerance {what}{ref} is typed 'limits' (upper / lower size) "
                f"but {values} mm look like deviations - {why}. Fix the tolerance type in "
                "verification (limits -> plus/minus) and generate the part model again.",
            )
        )
    return issues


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
    extra = f.params_not_allowed()
    if extra:
        issues.append(
            GateIssue(
                code="PARAM_NOT_ALLOWED",
                feature_id=f.id,
                feature_type=f.type,
                param=extra[0],
                message=f"{label}: {', '.join(extra)} not a param of {f.type} - remove it",
            )
        )
    issues += _tolerance_issues(f, label)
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


def overlap_warnings(part: PartFeatures) -> list[GateIssue]:
    """Overlaps that do not block (a position that is only the model's reading, or a thread
    whose pitch is unknown): shown as warnings."""
    return [GateIssue(**i) for i in overlap_issues(part)[1]]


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
    issues += [GateIssue(**i) for i in overlap_issues(part)[0]]
    for ref in part.unassigned_required:
        issues.append(
            GateIssue(
                code="UNASSIGNED_FACT",
                source_ref=ref,
                message=f"{ref} is a required fact of the verified drawing that no feature "
                "uses: assign it to a feature, or set it aside with a reason",
            )
        )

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
    wrong_shape = stock.shape == "round_bar" if not round_part else stock.shape != "round_bar"
    if wrong_shape and not stock.shape_acknowledged:
        want = "round bar" if round_part else "block or plate"
        issues.append(
            GateIssue(
                code="STOCK_SHAPE_MISMATCH",
                message=f"Stock is a {stock.shape.replace('_', ' ')} but the part is "
                f"{'round (turned)' if round_part else 'not round'}: use {want} stock, or "
                "acknowledge the shape",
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
