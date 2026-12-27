"""
Module 2.5 (Phase C): the turning axis. Pure: no I/O, nothing calls Gemini.

- place_from_spans(), at generation: works out where turned features start and how long they
  are from what the verified dimensions span (Module 1's span_from / span_to, e.g. "left_end"
  to "f2:right=f3:left"). The axis is a set of points; each dimension sets the distance
  between two of them; chains count (8.55 - 1.00 - 5.19 - .63). A worked-out position
  replaces Gemini's (basis 'dimensions', with its formula), measured from the left end
  whenever the dimensions reach it; a dimension that does not agree
  with the others (beyond what is written) gives a note and low confidence, never a block.
- stretch(): where a turned feature lies along the axis.
- overlap_issues(), for the confirm gate: two coaxial internal features (bore, axial hole,
  internal thread) or two outside ones (outside diameter, external thread) over the same
  stretch. Blocking (AXIAL_OVERLAP) when both positions come from the drawing's dimensions or
  the reviewer; otherwise a warning (AXIAL_OVERLAP_UNCERTAIN). A thread and the plain
  diameter it is cut on are not an overlap (cut_on()).
- recesses(): an internal feature wider than the internal features on both sides of it.
"""

import itertools
import re
from collections import deque
from dataclasses import dataclass, field

from app.core.units import MM_PER_INCH
from app.schemas.part_model import (
    ROTATIONAL_TYPES,
    AxialPosition,
    Feature,
    PartFeatures,
    Recess,
    RecessSide,
)
from app.services.extraction.checks import parse_span_end, span_order_problem
from app.services.part_model import stock

_INCH = float(MM_PER_INCH)
EPS = 0.001  # mm
TOUCH = 0.01  # mm: two stretches this close meet (a recess's neighbours)

# the param that is a turned feature's extent along the axis
EXTENT_PARAM = {
    "OD_CYLINDER": "length",
    "ID_BORE": "depth",
    "AXIAL_HOLE": "depth",
    "THREAD_OD": "length",
    "THREAD_ID": "depth",
    "GROOVE_OD": "width",
    "GROOVE_ID": "width",
}
INTERNAL = ("ID_BORE", "AXIAL_HOLE", "THREAD_ID")
EXTERNAL = ("OD_CYLINDER", "THREAD_OD")
THREADS = ("THREAD_ID", "THREAD_OD")
TRUSTED = ("dimensions", "reviewer")

# basic thread profile (ISO 68-1, the same for unified threads): the external thread's minor
# diameter d3 = D - 1.226869 P is the smallest diameter the profile reaches
_PROFILE_DEPTH = 1.226869


# ── threads ──────────────────────────────────────────────────────────────────
_METRIC = re.compile(r"\bM\s*(\d+(?:\.\d+)?)\s*(?:[xX×]\s*(\d+(?:\.\d+)?))?")
_UNIFIED = re.compile(
    r"^\s*(#\d+|\d+-\d+/\d+|\d+\s+\d+/\d+|\d+/\d+|\d*\.\d+|\d+)\s*-\s*(\d+)(?!\s*/)\b"
)


def _inch_number(text: str) -> float:
    text = text.strip()
    if text.startswith("#"):  # numbered sizes (ASME B1.1): 0.060 + 0.013 n inch
        return 0.060 + 0.013 * int(text[1:])
    whole, _, frac = text.replace(" ", "-").rpartition("-") if "/" in text else ("", "", text)
    if "/" in frac:
        num, den = frac.split("/")
        return (float(whole) if whole else 0.0) + int(num) / int(den)
    return float(frac)


def thread_size(designation: str | None) -> tuple[float, float | None] | None:
    """(nominal diameter mm, pitch mm or None when not written) of a thread designation
    ("M24x2", "M10", "2-7/8-12 UN-2B", "#10-32 UNF"); None when not recognised."""
    if not designation:
        return None
    m = _METRIC.search(designation)
    if m:
        return float(m.group(1)), float(m.group(2)) if m.group(2) else None
    m = _UNIFIED.search(designation)
    if m:
        try:
            nominal = _inch_number(m.group(1)) * _INCH
        except (ValueError, ZeroDivisionError):
            return None
        return nominal, _INCH / int(m.group(2))
    return None


def cut_on(thread: Feature, plain: Feature) -> bool | None:
    """Is `plain` (a bore or outside diameter over the same stretch) the diameter `thread` is
    cut on - the bore an internal thread is tapped in (its tap drill or minor diameter), the
    outside diameter an external thread is cut on? Yes when its diameter lies within the
    thread's profile: from the minor diameter d3 = D - 1.226869 P to the nominal size D.
    None when that cannot be told (no diameter, designation not recognised, pitch not written
    and the diameter not above the nominal size)."""
    size = thread_size(thread.params.thread_designation)
    d = plain.params.diameter
    if size is None or d is None:
        return None
    nominal, pitch = size
    if d > nominal + EPS:
        return False
    if pitch is None:
        return None
    return d >= nominal - _PROFILE_DEPTH * pitch - EPS


# ── where a feature lies ─────────────────────────────────────────────────────
def part_length(part: PartFeatures) -> float | None:
    """The length of a round part whose turning axis is known, else None."""
    bbox = part.bounding_box
    if bbox is None or not stock.is_round_part(part.features) or stock.turning_axis(bbox) is None:
        return None
    return stock.round_axes(bbox)[1]


def stretch(f: Feature, length: float | None) -> tuple[str, float, float] | None:
    """(end, start, stop) of a turned feature along the axis, measured from that end: from the
    left end when the part length is known, else from the end its position is measured from.
    A through bore with no depth runs the whole length. None when not known."""
    param = EXTENT_PARAM.get(f.type)
    if param is None:
        return None
    extent = getattr(f.params, param)
    if extent is None and f.params.through and length is not None:
        return ("left", 0.0, length)
    axial = f.location.axial_position
    if extent is None or axial is None:
        return None
    start, stop = axial.distance_mm, axial.distance_mm + extent
    if axial.from_end == "right" and length is not None:
        return ("left", length - stop, length - start)
    return (axial.from_end, start, stop)


def trusted(f: Feature) -> bool:
    """Its position comes from the drawing's dimensions or was entered by the reviewer."""
    axial = f.location.axial_position
    return axial is not None and axial.basis in TRUSTED


def _g(x: float) -> str:
    return f"{round(x, 2):g}"


def _label(f: Feature) -> str:
    if f.params.thread_designation:
        return f"{f.id} ({f.type} {f.params.thread_designation})"
    if f.params.diameter is not None:
        return f"{f.id} ({f.type} Ø{_g(f.params.diameter)})"
    return f"{f.id} ({f.type})"


# ── overlaps (confirm gate) ──────────────────────────────────────────────────
def _issue(code: str, fs: tuple[Feature, Feature], message: str) -> list[dict]:
    return [
        {"code": code, "feature_id": f.id, "feature_type": f.type, "message": message} for f in fs
    ]


def overlap_issues(part: PartFeatures) -> tuple[list[dict], list[dict]]:
    """(blocking AXIAL_OVERLAP, warnings AXIAL_OVERLAP_UNCERTAIN), one entry per feature of
    each pair, as GateIssue fields."""
    length = part_length(part)
    blocking: list[dict] = []
    warnings: list[dict] = []
    zones = {f.id: stretch(f, length) for f in part.features}
    for a, b in itertools.combinations(part.features, 2):
        same_side = (a.type in INTERNAL and b.type in INTERNAL) or (
            a.type in EXTERNAL and b.type in EXTERNAL
        )
        za, zb = zones[a.id], zones[b.id]
        if not same_side or za is None or zb is None or za[0] != zb[0]:
            continue
        lo, hi = max(za[1], zb[1]), min(za[2], zb[2])
        if hi - lo <= EPS:
            continue
        shared = f"{_g(lo)}-{_g(hi)} mm from the {za[0]} end"
        pair = (a, b)
        undecided = False
        if (a.type in THREADS) != (b.type in THREADS):
            thread, plain = (a, b) if a.type in THREADS else (b, a)
            on = cut_on(thread, plain)
            if on:
                continue  # the diameter the thread is cut on
            undecided = on is None
        if undecided:
            warnings += _issue(
                "AXIAL_OVERLAP_UNCERTAIN",
                pair,
                f"{_label(a)} and {_label(b)} share {shared}. Whether "
                f"{_label(plain)} is the diameter the thread is cut on cannot be told (the "
                "thread's pitch or size is not known): check the thread designation, the "
                "diameter and the positions.",
            )
            continue
        if trusted(a) and trusted(b):
            what = " / ".join(dict.fromkeys(EXTENT_PARAM[f.type] for f in pair))
            blocking += _issue(
                "AXIAL_OVERLAP",
                pair,
                f"{_label(a)} and {_label(b)} both cover {shared}, which cannot be: change the "
                f"axial position or the {what} of one of them (or its type or diameter, if it "
                "is misread).",
            )
        else:
            guessed = [f.id for f in pair if not trusted(f)]
            whose = (
                f"the position of {guessed[0]} is"
                if len(guessed) == 1
                else f"the positions of {' and '.join(guessed)} are"
            )
            warnings += _issue(
                "AXIAL_OVERLAP_UNCERTAIN",
                pair,
                f"{_label(a)} and {_label(b)} may both cover {shared}; {whose} only the "
                "model's reading, so this does not block: check the positions against the "
                "drawing and enter the right ones.",
            )
    return blocking, warnings


# ── recesses ─────────────────────────────────────────────────────────────────
def recesses(part: PartFeatures) -> list[Recess]:
    """Internal features (bore, axial hole) wider than the internal features right next to
    them on both sides. Uses only features whose positions come from the drawing's
    dimensions or the reviewer. The opening through an internal thread is the bore it is cut
    in (cut_on), else its nominal size. A side with no known neighbour, or open to an end of
    the part, is no recess."""
    length = part_length(part)
    inside = [f for f in part.features if f.type in INTERNAL and trusted(f)]
    zones = {f.id: stretch(f, length) for f in inside}
    inside = [f for f in inside if zones[f.id] is not None]

    def overlaps(a: Feature, b: Feature) -> bool:
        za, zb = zones[a.id], zones[b.id]
        return za[0] == zb[0] and min(za[2], zb[2]) - max(za[1], zb[1]) > EPS

    cores: dict[str, list[Feature]] = {}  # thread id -> the bores it is cut in
    for t in (f for f in inside if f.type == "THREAD_ID"):
        cores[t.id] = [
            b for b in inside if b.type not in THREADS and overlaps(t, b) and cut_on(t, b)
        ]
    core_ids = {b.id for bs in cores.values() for b in bs}

    def opening(f: Feature) -> float | None:
        if f.type == "THREAD_ID":
            if cores.get(f.id):
                return min(b.params.diameter for b in cores[f.id])
            size = thread_size(f.params.thread_designation)
            return size[0] if size else None
        return f.params.diameter

    found = []
    for b in inside:
        d = b.params.diameter
        if b.type == "THREAD_ID" or b.id in core_ids or d is None:
            continue
        end, start, stop = zones[b.id]
        if start <= TOUCH or (end == "left" and length is not None and stop >= length - TOUCH):
            continue  # open to an end of the part
        sides = []
        # (the neighbour's stop meets b's start), (the neighbour's start meets b's stop)
        for side, meets in ((2, start), (1, stop)):
            options = [
                (n, w)
                for n in inside
                if n.id != b.id
                and n.id not in core_ids
                and zones[n.id][0] == end
                and abs(zones[n.id][side] - meets) <= TOUCH
                and (w := opening(n)) is not None
            ]
            sides.append(min(options, key=lambda x: x[1]) if options else None)
        if None in sides or any(d <= w + EPS for _, w in sides):
            continue
        near, far = sides
        if end == "right":  # measured from the right end: the first side is the right one
            near, far = far, near
        found.append(
            Recess(
                feature_id=b.id,
                diameter_mm=d,
                left=RecessSide(feature_id=near[0].id, opening_mm=round(near[1], 4)),
                right=RecessSide(feature_id=far[0].id, opening_mm=round(far[1], 4)),
            )
        )
    return found


# ── positions from what the dimensions span (generation) ─────────────────────
_NUMBER = re.compile(r"\d*\.\d+|\d+")


@dataclass
class _Edge:
    ref: str  # "dimensions[3]"
    start: str  # the point nearer the left (its group's root)
    stop: str
    value: float  # mm
    allowance: float  # mm: half its tolerance band (+ half the last written digit, inch)
    term: str  # the number as written
    unit: str  # the drawing unit it is written in
    reference: bool


@dataclass
class _Point:
    component: int
    x: float  # mm from the component's root
    terms: dict[int, int] = field(default_factory=dict)  # edge index -> +1 / -1


class _Groups:
    """Points with several names (f2:right=f3:left) are one point."""

    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, name: str) -> str:
        self.parent.setdefault(name, name)
        while self.parent[name] != name:
            self.parent[name] = self.parent[self.parent[name]]
            name = self.parent[name]
        return name

    def union(self, names: list[str]) -> None:
        for n in names[1:]:
            self.parent[self.find(n)] = self.find(names[0])

    def members(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for n in list(self.parent):
            out.setdefault(self.find(n), []).append(n)
        return out


def _written(dim: dict) -> tuple[str, int]:
    """(the dimension's number as written in its raw_text, its decimals)."""
    value = dim.get("value")
    for token in _NUMBER.findall(str(dim.get("raw_text") or "")):
        try:
            if value is not None and abs(float(token) - float(value)) < 1e-9:
                return token, len(token.split(".")[1]) if "." in token else 0
        except ValueError:
            continue
    text = f"{value:g}" if isinstance(value, int | float) else str(value)
    return text, len(text.split(".")[1]) if "." in text else 0


def _two_ends(names: list[str]) -> bool:
    """One point named as both ends of the part, or of one feature."""
    ends = set(names)
    return {"left_end", "right_end"} <= ends or any(
        n.endswith(":left") and n[:-5] + ":right" in ends for n in ends
    )


def _edges(original: dict, mm: dict) -> tuple[list[_Edge], _Groups, list[str]]:
    """The usable span dimensions, the point groups, and notes on spans not used."""
    notes: list[str] = []
    feature_ids = {f.get("id") for f in original.get("features") or [] if isinstance(f, dict)}
    tolerances: dict[str, list[dict]] = {}
    for t in mm.get("tolerances") or []:
        if isinstance(t, dict) and t.get("dimension_ref"):
            tolerances.setdefault(t["dimension_ref"], []).append(t)
    groups = _Groups()
    spans = []
    for i, d in enumerate(original.get("dimensions") or []):
        if not isinstance(d, dict) or not (d.get("span_from") and d.get("span_to")):
            continue
        ends = [parse_span_end(d.get("span_from")), parse_span_end(d.get("span_to"))]
        if None in ends or any(
            ":" in n and n.split(":")[0] not in feature_ids for e in ends for n in e
        ):
            continue  # Module 1's SPAN_REF_UNKNOWN says why
        if span_order_problem(ends[0], ends[1]):
            continue  # SPAN_ORDER
        for e in ends:
            groups.union(e)
        spans.append((i, d, ends))
    # one point may not end up as two ends of one thing through several dimensions
    bad_roots = {root for root, names in groups.members().items() if _two_ends(names)}
    edges: list[_Edge] = []
    for i, d, ends in spans:
        ref = f"dimensions[{i}]"
        start, stop = groups.find(ends[0][0]), groups.find(ends[1][0])
        if start in bad_roots or stop in bad_roots or start == stop:
            notes.append(
                f"{ref} ('{d.get('raw_text', '')}'): what it spans names one point as two "
                "different ends together with other dimensions - not used to place features."
            )
            continue
        conv = mm["dimensions"][i]
        value = conv.get("value")
        if not isinstance(value, int | float) or isinstance(value, bool) or value <= 0:
            continue
        unit = d.get("unit") or "mm"
        factor = _INCH if unit == "inch" else 1.0
        term, decimals = _written(d)
        # an inch number's decimals are its precision (.XX); a metric number is exact as
        # written (trailing zeros are left out): only its own tolerance
        allowance = 0.5 * 10.0 ** (-decimals) * factor if unit == "inch" else 0.0
        for t in tolerances.get(d.get("id"), []):
            up, low = t.get("upper"), t.get("lower")
            if not isinstance(up, int | float) or not isinstance(low, int | float):
                continue
            if t.get("tol_type") == "limits":
                value = (up + low) / 2
                term = f"{value / factor:g}"
            elif t.get("tol_type") == "plus_minus":
                value += (up + low) / 2
            allowance += abs(up - low) / 2
            break
        edges.append(
            _Edge(
                ref, start, stop, float(value), allowance, term, unit, bool(d.get("is_reference"))
            )
        )
    return edges, groups, notes


def _solve(
    edges: list[_Edge], roots: list[str]
) -> tuple[dict[str, _Point], list[tuple[int, float]]]:
    """Coordinates of every point reached, per connected component (the left end's first,
    then the right end's, then the rest), and the dimensions that do not agree: (edge index,
    by how much in mm). Reference dimensions place a point only when nothing else does."""
    adjacency: dict[str, list[int]] = {}
    for k, e in enumerate(edges):
        adjacency.setdefault(e.start, []).append(k)
        adjacency.setdefault(e.stop, []).append(k)
    points: dict[str, _Point] = {}
    used: set[int] = set()
    component = 0
    for root in [*roots, *adjacency]:
        if root in points or root not in adjacency:
            continue
        points[root] = _Point(component, 0.0)
        for with_reference in (False, True):
            queue = deque(n for n, p in points.items() if p.component == component)
            while queue:
                here = queue.popleft()
                for k in adjacency.get(here, []):
                    e = edges[k]
                    if k in used or (e.reference and not with_reference):
                        continue
                    other, sign = (e.stop, 1) if e.start == here else (e.start, -1)
                    if other in points:
                        continue
                    used.add(k)
                    p = points[here]
                    terms = dict(p.terms)
                    terms[k] = terms.get(k, 0) + sign
                    points[other] = _Point(component, p.x + sign * e.value, terms)
                    queue.append(other)
        component += 1
    disagree = []
    for k, e in enumerate(edges):
        if k in used:
            continue
        a, b = points[e.start], points[e.stop]
        off = abs(b.x - a.x - e.value)
        allowed = e.allowance + _allowance(edges, a.terms) + _allowance(edges, b.terms)
        if off > allowed + EPS:
            disagree.append((k, off))
    return points, disagree


def _allowance(edges: list[_Edge], terms: dict[int, int]) -> float:
    return sum(abs(c) * edges[k].allowance for k, c in terms.items())


def _diff(a: dict[int, int], b: dict[int, int]) -> dict[int, int]:
    out = dict(a)
    for k, c in b.items():
        out[k] = out.get(k, 0) - c
    return {k: c for k, c in out.items() if c}


def _formula(edges: list[_Edge], terms: dict[int, int], result_mm: float) -> str:
    parts = []
    units = {edges[k].unit for k in terms}
    for n, (k, c) in enumerate(sorted(terms.items())):
        e = edges[k]
        text = e.term if abs(c) == 1 else f"{abs(c)} x {e.term}"
        if len(units) > 1:
            text += f" {'in' if e.unit == 'inch' else e.unit}"
        parts.append(text if n == 0 and c > 0 else f"{'+' if c > 0 else '-'} {text}")
    unit = "" if len(units) != 1 else f" {'in' if units.pop() == 'inch' else 'mm'}"
    text = f"{' '.join(parts)}{unit} = {_g(result_mm)} mm"
    return text if len(text) <= 200 else text[:197] + "..."


def place_from_spans(
    features: list[Feature], original: dict, mm: dict, notes: list[str]
) -> list[Feature]:
    """Turned features placed from what the verified dimensions span (see the module doc).
    `original` is the verified data as written, `mm` the same in mm (facts.in_mm)."""
    edges, groups, span_notes = _edges(original, mm)
    notes += span_notes
    if not edges:
        return features
    left, right = groups.find("left_end"), groups.find("right_end")
    points, disagree = _solve(edges, [left, right])
    unsure_components = set()
    for k, off in disagree:
        e = edges[k]
        unsure_components.add(points[e.start].component)
        notes.append(
            f"{e.ref} ({e.term}{' in' if e.unit == 'inch' else ' mm'}) does not agree with the "
            f"other dimensions along the axis: {_g(off)} mm off. Positions worked out from them "
            "are less certain (confidence set to low): check them."
        )
    length = (
        points[right].x - points[left].x
        if left in points and right in points and points[left].component == points[right].component
        else None
    )

    ext_ids = [f.get("id") if isinstance(f, dict) else None for f in original.get("features") or []]
    cited: dict[str, list[str]] = {}  # part feature id -> the extraction features it cites
    for f in features:
        ids = []
        for r in f.source_refs:
            m = re.fullmatch(r"features\[(\d+)\]", r)
            if m and int(m.group(1)) < len(ext_ids) and ext_ids[int(m.group(1))]:
                e = ext_ids[int(m.group(1))]
                if f"{e}:left" in groups.parent or f"{e}:right" in groups.parent:
                    ids.append(e)
        cited[f.id] = list(dict.fromkeys(ids))
    users: dict[str, list[str]] = {}
    for fid, ids in cited.items():
        for e in ids:
            users.setdefault(e, []).append(fid)

    out = []
    for f in features:
        ids = cited[f.id]
        if f.type not in ROTATIONAL_TYPES or not ids:
            out.append(f)
            continue
        label = f"{f.id} ({f.type})"
        if len(ids) > 1 or len(users[ids[0]]) > 1:
            notes.append(
                f"{label}: not placed from the drawing's dimensions - "
                + (
                    f"it is built from several spanned features ({', '.join(ids)})"
                    if len(ids) > 1
                    else f"{ids[0]} is used by {', '.join(users[ids[0]])}"
                )
                + "."
            )
            out.append(f)
            continue
        out.append(_place(f, ids[0], label, edges, groups, points, (left, right), length,
                          unsure_components, notes))  # fmt: skip
    return out


def _place(
    f: Feature,
    ext: str,
    label: str,
    edges: list[_Edge],
    groups: _Groups,
    points: dict[str, _Point],
    ends: tuple[str, str],
    length: float | None,
    unsure: set[int],
    notes: list[str],
) -> Feature:
    left, right = ends

    def point(name: str) -> _Point | None:
        return points.get(groups.find(name)) if name in groups.parent else None

    lp, rp = point(f"{ext}:left"), point(f"{ext}:right")
    params = f.params
    said: list[str] = []
    refs: list[int] = []
    extent = extent_formula = None
    if lp and rp and lp.component == rp.component:
        terms = _diff(rp.terms, lp.terms)
        extent = rp.x - lp.x
        if extent <= EPS:
            notes.append(
                f"{label}: the dimensions put its right end at or before its left end - not "
                "placed from them."
            )
            return f
        extent_formula = _formula(edges, terms, extent)
        refs += terms
        param = EXTENT_PARAM.get(f.type)
        if param is not None:
            old = getattr(params, param)
            if old is None or abs(old - extent) > _allowance(edges, terms) + EPS:
                said.append(
                    f"{param} {_g(extent)} mm ({extent_formula})"
                    + (f"; it was {_g(old)} mm" if old is not None else "")
                )
                params = params.model_copy(update={param: round(extent, 4)})
            if (
                params.through
                and length is not None
                and lp.component == points[left].component
                and (
                    lp.x - points[left].x > EPS or extent < length - _allowance(edges, terms) - EPS
                )
            ):
                params = params.model_copy(update={"through": False})
                said.append("not through: the dimensions put its ends inside the part")

    old_axial = f.location.axial_position
    options = []
    if lp and left in points and lp.component == points[left].component:
        options.append(("left", _diff(lp.terms, points[left].terms), lp.x - points[left].x))
    if rp and right in points and rp.component == points[right].component:
        options.append(("right", _diff(points[right].terms, rp.terms), points[right].x - rp.x))
    # from the left end whenever the dimensions reach it, so all positions share one frame
    # (the bounding box holds the upper size, for stock: converting through it would shift
    # positions measured from the right)
    axial = old_axial
    if options and options[0][2] >= -EPS:
        end, terms, distance = options[0]
        distance = max(distance, 0.0)
        formula = _formula(edges, terms, distance) if terms else f"at the {end} end"
        refs += terms
        axial = AxialPosition(
            from_end=end,
            distance_mm=round(distance, 4),
            basis="dimensions",
            formula=formula,
            extent_formula=extent_formula,
        )
        if (
            old_axial is None
            or old_axial.from_end != end
            or (abs(old_axial.distance_mm - distance) > _allowance(edges, terms) + EPS)
        ):
            said.insert(
                0,
                f"{_g(distance)} mm from the {end} end ({formula})"
                + (
                    f"; Gemini gave {_g(old_axial.distance_mm)} mm from the {old_axial.from_end} end"
                    if old_axial is not None
                    else ""
                ),
            )
    elif axial is not None and extent_formula is not None:
        axial = axial.model_copy(update={"extent_formula": extent_formula})

    if axial is old_axial and params is f.params:
        return f
    position_refs = list(f.location.position_refs)
    for k in refs:
        ref = edges[k].ref
        if ref not in position_refs and ref not in f.source_refs:
            position_refs.append(ref)
    low = any(p.component in unsure for p in (lp, rp) if p is not None)
    if said:
        notes.append(f"{label}: from the drawing's dimensions - {'; '.join(said)}.")
    return f.model_copy(
        update={
            "params": params,
            "location": f.location.model_copy(
                update={"axial_position": axial, "position_refs": position_refs}
            ),
            "confidence": "low" if low else f.confidence,
        }
    )
