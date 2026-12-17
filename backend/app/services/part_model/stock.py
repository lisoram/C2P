"""
Module 2.5: stock suggestion and the stock-fits check. Pure functions: no database,
no clock, no randomness, so the same inputs always give the same answer.

Suggestion:
1. needed size = bounding box + `allowance_mm` on every side (2 x allowance per axis);
2. candidates = catalogue rows of the part's material, of the right kind: round parts
   (see is_round_part) get a round bar, prismatic parts a block or plate;
3. a candidate holds the part if it is at least the needed size and larger than the part
   on every axis; the part may be turned 90 degrees (sorted sizes are compared);
4. the smallest available one wins (by volume; ties: shape, size, id) - "rounded up to the
   nearest available size". Its dimensions are given in the part's own axes.

Round parts: the turning axis (bar length) comes from turning_axis(); when the sizes do not
decide it, nothing is guessed - the user picks it (bounding_box.turning_axis).

If nothing is suggested the status says why: missing_input (no material / bounding box /
unclear turning axis), no_stock_fits (no stock of that material, or all too small) or not_available (only sizes
marked not available would fit). The user then enters stock by hand.
"""

import math
from collections.abc import Iterable, Sequence
from typing import Literal

from app.schemas.part_model import (
    ROTATIONAL_TYPES,
    BarDimensions,
    BlockDimensions,
    BoundingBox,
    Feature,
    Stock,
    StockCatalogItemOut,
    StockSuggestion,
)

AXES = ("x", "y", "z")
_DECIMALS = 3  # sizes are compared after rounding to 0.001 mm (no float noise)
_SHAPE_ORDER = {"block": 0, "plate": 1, "round_bar": 2}
_BY_HAND = "Enter the stock by hand."


def is_round_part(features: Iterable[Feature]) -> bool:
    """A part with any rotational-only feature is turned from round bar."""
    return any(f.type in ROTATIONAL_TYPES for f in features)


def _mm(value: float) -> float:
    return round(value, _DECIMALS)


def _fmt(value: float) -> str:
    return f"{value:g}"


def _size_text(dims: BlockDimensions | BarDimensions) -> str:
    if isinstance(dims, BarDimensions):
        return f"{_fmt(dims.diameter)} dia x {_fmt(dims.length)}"
    return f"{_fmt(dims.x)} x {_fmt(dims.y)} x {_fmt(dims.z)}"


def _covers(have: Sequence[float], need: Sequence[float], part: Sequence[float]) -> bool:
    """have >= need and have > part, element by element."""
    return all(_mm(h) >= _mm(n) and _mm(h) > _mm(p) for h, n, p in zip(have, need, part))


class TurningAxisUnclear(ValueError):
    """A round part whose turning axis the sizes do not decide and the user has not set."""


def turning_axis(bbox: BoundingBox) -> Literal["x", "y", "z"] | None:
    """The axis a round part is turned about (its length).
    1. bounding_box.turning_axis, when the user set it;
    2. otherwise exactly two sides equal (to 0.001 mm): those are the diameter, the third
       side is the length - in any order (Gemini wrote the locknut as length x dia x dia);
    3. otherwise None: all three sides equal, or no two exactly equal (89.5 vs 89.49) -
       not guessed; the confirm gate and the stock suggestion ask the user to pick it."""
    if bbox.turning_axis is not None:
        return bbox.turning_axis
    x, y, z = _mm(bbox.x), _mm(bbox.y), _mm(bbox.z)
    if x == y == z:
        return None
    if x == y:
        return "z"
    if x == z:
        return "y"
    if y == z:
        return "x"
    return None


def turning_axis_problem(bbox: BoundingBox) -> str | None:
    """Why the turning axis is unclear, for the user; None when it is clear."""
    if turning_axis(bbox) is not None:
        return None
    size = f"{_fmt(bbox.x)} x {_fmt(bbox.y)} x {_fmt(bbox.z)} mm"
    if _mm(bbox.x) == _mm(bbox.y) == _mm(bbox.z):
        why = f"all three bounding-box sides are equal ({size}), so the size does not show it"
    else:
        why = (
            f"no two bounding-box sides are equal ({size}), so it is not clear which "
            "sides are the diameter"
        )
    return f"Turning axis unclear: {why}. Pick the turning axis (x, y or z)."


def round_axes(bbox: BoundingBox) -> tuple[float, float]:
    """(diameter, length) of a round part: length along turning_axis(), diameter the larger
    of the other two sides. Raises TurningAxisUnclear when the axis is not known."""
    axis = turning_axis(bbox)
    if axis is None:
        raise TurningAxisUnclear(turning_axis_problem(bbox))
    others = [getattr(bbox, a) for a in AXES if a != axis]
    return (max(others), getattr(bbox, axis))


def _part_size(bbox: BoundingBox, round_part: bool) -> tuple[float, ...]:
    if round_part:
        return round_axes(bbox)  # (diameter, length)
    return (bbox.x, bbox.y, bbox.z)


def _block_fits(have: Sequence[float], part: Sequence[float], allowance: float) -> bool:
    need = [p + 2 * allowance for p in part]
    return _covers(
        sorted(have, reverse=True), sorted(need, reverse=True), sorted(part, reverse=True)
    )


def _bar_fits(
    diameter: float, length: float, bbox: BoundingBox, round_part: bool, allowance: float
) -> bool:
    if round_part:
        part = _part_size(bbox, True)
        need = [p + 2 * allowance for p in part]
        return _covers((diameter, length), need, part)
    # a prismatic part cut from bar: try each axis as the bar axis; the cross-section
    # (with allowance) must fit inside the circle
    sizes = (bbox.x, bbox.y, bbox.z)
    for i in range(3):
        cross = [sizes[j] + 2 * allowance for j in range(3) if j != i]
        cross_part = [sizes[j] for j in range(3) if j != i]
        if _covers(
            (diameter, length),
            (math.hypot(*cross), sizes[i] + 2 * allowance),
            (math.hypot(*cross_part), sizes[i]),
        ):
            return True
    return False


def _fits(
    shape: str,
    dims: BlockDimensions | BarDimensions,
    bbox: BoundingBox,
    round_part: bool,
    allowance: float,
) -> bool:
    if shape == "round_bar":
        return _bar_fits(dims.diameter, dims.length, bbox, round_part, allowance)
    if round_part:  # a cylinder in a block: its bounding square prism
        diameter, length = round_axes(bbox)
        part = (diameter, diameter, length)
    else:
        part = (bbox.x, bbox.y, bbox.z)
    return _block_fits((dims.x, dims.y, dims.z), part, allowance)


def stock_fits(
    bbox: BoundingBox, stock: Stock, *, round_part: bool, allowance_mm: float = 0.0
) -> bool:
    """Can `stock` hold the part (with `allowance_mm` per side)? Also used by the gate.
    Raises TurningAxisUnclear for a round part whose turning axis is not known."""
    return _fits(stock.shape, stock.dimensions, bbox, round_part, allowance_mm)


def _volume(item: StockCatalogItemOut) -> float:
    d = item.dimensions
    if isinstance(d, BarDimensions):
        return math.pi / 4 * d.diameter**2 * d.length
    return d.x * d.y * d.z


def _sort_key(item: StockCatalogItemOut) -> tuple:
    d = item.dimensions
    sizes = (d.diameter, d.length) if isinstance(d, BarDimensions) else (d.x, d.y, d.z)
    return (
        _mm(_volume(item)),
        _SHAPE_ORDER[item.shape],
        tuple(sorted((_mm(s) for s in sizes), reverse=True)),
        str(item.id),
    )


def _in_part_axes(dims: BlockDimensions, bbox: BoundingBox) -> BlockDimensions:
    """Largest stock size along the part's largest axis, and so on (ties: x, y, z)."""
    part = {"x": bbox.x, "y": bbox.y, "z": bbox.z}
    axes = sorted(AXES, key=lambda a: (-part[a], a))
    sizes = sorted((dims.x, dims.y, dims.z), reverse=True)
    return BlockDimensions(**dict(zip(axes, sizes)))


def _required(bbox: BoundingBox, round_part: bool, allowance: float):
    if round_part:
        diameter, length = _part_size(bbox, True)
        return BarDimensions(
            diameter=_mm(diameter + 2 * allowance), length=_mm(length + 2 * allowance)
        )
    return BlockDimensions(**{a: _mm(getattr(bbox, a) + 2 * allowance) for a in AXES})


def suggest_stock(
    bbox: BoundingBox | None,
    material_code: str | None,
    catalog: Iterable[StockCatalogItemOut | dict],
    allowance_mm: float,
    *,
    round_part: bool,
) -> StockSuggestion:
    if allowance_mm < 0:
        raise ValueError(f"allowance_mm must not be negative: {allowance_mm}")
    if bbox is None:
        return StockSuggestion(
            status="missing_input",
            reason=f"The part's bounding box is missing, so no stock can be suggested. {_BY_HAND}",
        )
    if not material_code:
        return StockSuggestion(
            status="missing_input",
            reason=f"The part's material is not set, so no stock can be suggested. {_BY_HAND}",
        )
    if round_part and turning_axis(bbox) is None:
        return StockSuggestion(
            status="missing_input",
            reason=f"{turning_axis_problem(bbox)} Then ask for a suggestion again, or "
            "enter the stock by hand.",
        )

    kind = "round bar" if round_part else "block or plate"
    shapes = {"round_bar"} if round_part else {"block", "plate"}
    required = _required(bbox, round_part, allowance_mm)
    items = [StockCatalogItemOut.model_validate(i) for i in catalog]
    candidates = sorted(
        (i for i in items if i.material_code == material_code and i.shape in shapes),
        key=_sort_key,
    )
    if not candidates:
        return StockSuggestion(
            status="no_stock_fits",
            required_dimensions=required,
            reason=f"The catalogue has no {kind} of {material_code}. {_BY_HAND}",
        )

    fitting = [
        i for i in candidates if _fits(i.shape, i.dimensions, bbox, round_part, allowance_mm)
    ]
    available = [i for i in fitting if i.available]
    if available:
        best = available[0]
        dims = best.dimensions if round_part else _in_part_axes(best.dimensions, bbox)
        return StockSuggestion(
            status="suggested",
            required_dimensions=required,
            stock=Stock(
                shape=best.shape,
                dimensions=dims,
                material_code=material_code,
                source="suggested",
                allowance_per_side_mm=allowance_mm,
                catalog_id=best.id,
            ),
        )
    if fitting:
        smallest = fitting[0]
        return StockSuggestion(
            status="not_available",
            required_dimensions=required,
            reason=f"Every {kind} of {material_code} that holds the part is marked not "
            f"available (smallest: {_size_text(smallest.dimensions)} mm "
            f"{smallest.shape.replace('_', ' ')}). {_BY_HAND}",
        )
    return StockSuggestion(
        status="no_stock_fits",
        required_dimensions=required,
        reason=f"No {kind} of {material_code} holds the part with {_fmt(allowance_mm)} mm per "
        f"side ({_size_text(required)} mm needed). {_BY_HAND}",
    )
