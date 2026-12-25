"""
Module 4, Phase E: a feature in readable form with its main size, for the screen and the
process sheet, e.g. "F3 · bore Ø51", "F3 · M6x1.0-6H tapped hole x2" (agreed 23 Dec 2026).

Only values from the part model: the feature's id, type, params and quantity. A size the part
model does not give is left out (the label never guesses one). The short names are the
`feature_types` names (Module 3) in shop-floor words; numbers are in mm, as the part model.
"""

from app.schemas.part_model import Feature

SHORT_NAMES: dict[str, str] = {
    "HOLE": "hole",
    "THREADED_HOLE": "tapped hole",
    "COUNTERBORED_HOLE": "counterbored hole",
    "COUNTERSUNK_HOLE": "countersunk hole",
    "CHAMFER_EDGE": "chamfer",
    "PLANAR_FACE": "flat face",
    "POCKET": "pocket",
    "SLOT": "slot",
    "STEP_SHOULDER": "step",
    "PROFILE_2D": "outside profile",
    "SURFACE_3D": "3D surface",
    "TURNED_FACE": "turned face",
    "OD_CYLINDER": "outer diameter",
    "OD_PROFILE": "outer profile",
    "ID_BORE": "bore",
    "AXIAL_HOLE": "axial hole",
    "GROOVE_OD": "outer groove",
    "GROOVE_ID": "inner groove",
    "THREAD_OD": "outer thread",
    "THREAD_ID": "inner thread",
    "PART_OFF": "part-off",
}
_DIAMETER = frozenset(
    {"HOLE", "COUNTERSUNK_HOLE", "TURNED_FACE", "OD_CYLINDER", "ID_BORE", "AXIAL_HOLE", "PART_OFF"}
)
_THREAD = frozenset({"THREADED_HOLE", "COUNTERBORED_HOLE", "THREAD_OD", "THREAD_ID"})


def _n(x: float) -> str:
    """12.0 -> '12', 6.60 -> '6.6' (no exponent for large sizes)."""
    return f"{x:.3f}".rstrip("0").rstrip(".")


def _joined(*parts: str | None, sep: str = ", ") -> str:
    return sep.join(p for p in parts if p)


def size_text(feature: Feature) -> str:
    """The short name with the main size, e.g. 'bore Ø51', 'pocket 40 x 20, depth 8'."""
    t, p = feature.type, feature.params
    name = SHORT_NAMES.get(t, t)

    def d(label: str, x: float | None) -> str | None:
        return f"{label} {_n(x)}" if x is not None else None

    if t in _THREAD:
        return _joined(p.thread_designation, name, sep=" ")
    if t in _DIAMETER:
        return _joined(name, p.diameter is not None and f"Ø{_n(p.diameter)}" or None, sep=" ")
    if t == "OD_PROFILE":
        return _joined(name, p.max_diameter is not None and f"Ø{_n(p.max_diameter)} max" or None,
                       sep=" ")  # fmt: skip
    if t in ("GROOVE_OD", "GROOVE_ID"):
        dia = f"Ø{_n(p.diameter)}" if p.diameter is not None else None
        return _joined(_joined(name, dia, sep=" "), d("width", p.width))
    if t == "CHAMFER_EDGE":
        size = _n(p.size) if p.size is not None else None
        angle = f"{_n(p.angle)}°" if p.angle is not None else None
        return _joined(name, _joined(size, angle, sep=" x "), sep=" ")
    if t in ("PLANAR_FACE", "POCKET"):
        both = p.length is not None and p.width is not None
        area = f"{_n(p.length)} x {_n(p.width)}" if both else None
        head = _joined(name, area, sep=" ")
        if not both:
            head = _joined(head, d("length", p.length), d("width", p.width))
        return _joined(head, d("depth", p.depth)) if t == "POCKET" else head
    if t in ("SLOT", "STEP_SHOULDER"):
        return _joined(name, _joined(d("width", p.width), d("depth", p.depth)), sep=" ")
    if t == "PROFILE_2D":
        return _joined(name, d("depth", p.depth))
    return name


def feature_label(feature: Feature) -> str:
    """'F3 · bore Ø51'; ' x2' when the part model gives a quantity above 1."""
    many = f" x{feature.quantity}" if feature.quantity > 1 else ""
    return f"{feature.id} · {size_text(feature)}{many}"


def feature_labels(features: list[Feature]) -> dict[str, str]:
    return {f.id: feature_label(f) for f in features}
