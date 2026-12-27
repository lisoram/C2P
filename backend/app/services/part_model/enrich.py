"""
Module 2.5: what the code adds to a checked feature from the verified facts it cites -
deterministic, never from Gemini. Each change is recorded as a generation note.

- links():     facts the verified data links to a feature (feature_ref to the Module 1 feature
               the part-model feature cites; dimension_ref to a dimension it cites) belong to it.
- fill_depth(): a feature that cites a depth fact (dimension dim_type "depth", or a thread's
               depth for a threaded hole) but has no depth param gets that depth. Several
               different depths cited -> nothing is filled, the user is asked.
- quantity():  the count its facts state: a cited Module 1 feature's count, or "NX" written in
               a feature, thread or note it cites or is linked to (19X GROOVES -> 19).
- merge_tap_drills(): a HOLE in the same callout as a thread ("M6 x 12 DEEP, DRILL Ø5 x 15
               DEEP") is the thread's tap drill: not a feature of its own; its facts become
               source refs of the threaded hole (the tooling has no tap-drill param).
- check_face(): the face is where the tool enters (the feature's open side), read from a view:
               looking straight into the feature (the face that view shows), or at an edge of
               the view's outline (a slot cut into the bottom edge of the front view -> bottom).
               No named view -> confidence at most medium; a face that does not match -> low.
- check_turned_types(): an internal turned type (ID_BORE, ...) on a part with no outside
               turned feature and a box with no round section is probably a milled hole:
               confidence low and a note; the type is not changed.
- check_geometry(): sizes and axial zones that cannot be: two outside diameters over the same
               axial zone, a bore not smaller than the outside diameter around it, a feature
               longer or larger than the part. Confidence low and a note (a warning; nothing
               is changed or blocked).
"""

import itertools
import re
from collections.abc import Iterable, Mapping

from app.schemas.part_model import (
    OPTIONAL_PARAMS,
    REQUIRED_PARAMS,
    ROTATIONAL_TYPES,
    BoundingBox,
    Feature,
)
from app.services.part_model import facts, stock
from app.services.part_model.axis import EXTENT_PARAM

_THREAD_DEPTH_TYPES = ("THREADED_HOLE", "THREAD_ID")
_THREAD_TYPES = ("THREADED_HOLE", "THREAD_ID")
_CALLOUT_FACTS = ("features[", "threads[")  # facts that are a whole callout
_DRILL_IN_TEXT = re.compile(r"\bDRILL\s*(?:[Ø⌀]|DIA\.?)?\s*(\d+(?:[.,]\d+)?)", re.IGNORECASE)
_METRIC_NOMINAL = re.compile(r"^\s*M\s*(\d+(?:\.\d+)?)", re.IGNORECASE)
EDGES = ("top", "bottom", "left", "right")
# The face at each edge of a view's outline, as the view is drawn on the sheet. A view shows
# the same picture in first- and third-angle projection; the projection decides where the view
# is PLACED (PLACEMENT below). So the edge nearest the front view flips with the projection:
# third angle, the top view is above the front view, its nearest (bottom) edge is the front
# face; first angle, it is below, its nearest (top) edge is the back face. Which view is which
# (an unlabelled view on the right is the right view in third angle, the left view in first
# angle) is the projection-dependent part; without the projection a top/side-view edge is not
# used to check a face.
_EDGE_FACE = {
    "front": {"top": "top", "bottom": "bottom", "left": "left", "right": "right"},
    "back": {"top": "top", "bottom": "bottom", "left": "right", "right": "left"},
    "top": {"top": "back", "bottom": "front", "left": "left", "right": "right"},
    "bottom": {"top": "front", "bottom": "back", "left": "left", "right": "right"},
    "right": {"top": "top", "bottom": "bottom", "left": "front", "right": "back"},
    "left": {"top": "top", "bottom": "bottom", "left": "back", "right": "front"},
}
# where each view sits relative to the front view on the sheet
PLACEMENT = {
    "third": {"top": "above", "bottom": "below", "right": "right", "left": "left"},
    "first": {"top": "below", "bottom": "above", "right": "left", "left": "right"},
}
_TOWARDS = {"above": "bottom", "below": "top", "right": "left", "left": "right"}


def nearest_edge(view: str, projection: str) -> str:
    """The edge of a view (top/bottom/right/left view) nearest the front view on the sheet."""
    return _TOWARDS[PLACEMENT[projection][view]]


def projection_text(projection: str | None) -> str:
    """For Gemini: the projection and where the views sit."""
    if projection is None:
        return (
            "PROJECTION: not given in the verified title block. Use the view labels and the "
            "projection symbol if drawn; if you cannot tell which view is which, give face_view "
            "only for a labelled view and lower the confidence."
        )
    place = PLACEMENT[projection]
    where = ", ".join(f"the {v.upper()} VIEW is {p} it" for v, p in place.items())
    return (
        f"PROJECTION: {projection} angle (verified title block). Relative to the FRONT VIEW: "
        f"{where}. Name views by what they show (the view from the right is the RIGHT VIEW), "
        "not by where they sit."
    )


# turned types made inside the part; a milled part can only have these by mistake
_INTERNAL_TURNED = frozenset({"ID_BORE", "AXIAL_HOLE", "GROOVE_ID", "THREAD_ID"})
_MILLED_ALTERNATIVE = {"ID_BORE": "HOLE", "AXIAL_HOLE": "HOLE", "THREAD_ID": "THREADED_HOLE"}
_ROUND_SECTION = 0.01  # two box sides within 1 % are a diameter
_VIEW_WORDS = (
    ("TOP", "top"),
    ("PLAN", "top"),
    ("BOTTOM", "bottom"),
    ("FRONT", "front"),
    ("REAR", "back"),
    ("BACK", "back"),
    ("LEFT", "left"),
    ("RIGHT", "right"),
)


def _label(f: Feature) -> str:
    return f"{f.id} ({f.type})"


# ── links in the verified data ───────────────────────────────────────────────
def links(verified: dict, cited: Iterable[str], cite_count: dict[str, int]) -> list[str]:
    """Facts linked (feature_ref / dimension_ref) to a fact this feature cites - only when no
    other feature cites that fact, so a link is never split between two features."""
    linked = facts.links(verified)
    out: list[str] = []
    queue = [r for r in cited if cite_count.get(r, 0) == 1]
    seen = set(cited)
    while queue:
        target = queue.pop(0)
        for ref in linked.get(target, []):
            if ref not in seen:
                seen.add(ref)
                out.append(ref)
                queue.append(ref)  # a tolerance of a linked dimension belongs too
    return out


# ── depth ────────────────────────────────────────────────────────────────────
def _depth_candidates(f: Feature, mm: dict) -> list[tuple[float, str, str]]:
    def text(fact: dict) -> str:
        return str(fact.get("raw_text") or "")[:60]

    found: list[tuple[float, str, str]] = []
    if f.type in _THREAD_DEPTH_TYPES:
        for ref in f.source_refs:
            fact = facts.fact_at(mm, ref) if ref.startswith("threads[") else None
            if fact and isinstance(fact.get("depth"), int | float) and fact["depth"] > 0:
                found.append((float(fact["depth"]), ref, text(fact)))
    if not found:
        for ref in f.source_refs:
            fact = facts.fact_at(mm, ref) if ref.startswith("dimensions[") else None
            if (
                fact
                and fact.get("dim_type") == "depth"
                and isinstance(fact.get("value"), int | float)
            ):
                found.append((float(fact["value"]), ref, text(fact)))
    return found


def fill_depth(
    f: Feature, mm: dict, notes: list[str], contradicted: Mapping[str, set[float]] | None = None
) -> Feature:
    """`contradicted`: per ref, numbers its own text or tolerance contradicts (a value edited in
    review whose text was left as read) - never used to fill a depth."""
    if (
        f.params.depth is not None
        or "depth" not in REQUIRED_PARAMS[f.type] + OPTIONAL_PARAMS[f.type]
    ):
        return f
    bad = contradicted or {}
    found = [
        (v, ref, text)
        for v, ref, text in _depth_candidates(f, mm)
        if facts.number_key(v) not in bad.get(ref, set())
    ]
    values = sorted({facts.number_key(v) for v, _, _ in found})
    if len(values) == 1 and values[0] > 0:
        value, ref, text = found[0]
        notes.append(
            f"{_label(f)}: depth {value:g} filled from {ref} ({text!r}), a depth fact the feature "
            "cites but Gemini did not use."
        )
        return f.model_copy(update={"params": f.params.model_copy(update={"depth": value})})
    if len(values) > 1:
        notes.append(
            f"{_label(f)}: several depths cited ({', '.join(f'{v:g}' for v in values)}); depth "
            "not filled - enter it."
        )
    return f


# ── counterbore depths ───────────────────────────────────────────────────────
# param -> (the dimension's hole_part mark, the words for it)
_CBORE_DEPTHS = {"cbore_depth": ("counterbore", "counterbore depth"),
                 "hole_depth": ("hole", "hole depth")}  # fmt: skip


def fill_counterbore(
    f: Feature, mm: dict, notes: list[str], contradicted: Mapping[str, set[float]] | None = None
) -> Feature:
    """A counterbored hole's two depths come only from cited depth dimensions marked with the
    part they size (`hole_part`, set at extraction or by the reviewer), never from Gemini's
    reading: it has swapped the two before. A depth no marked dimension gives is left empty."""
    if f.type != "COUNTERBORED_HOLE":
        return f
    bad = contradicted or {}
    update: dict = {}
    low = False
    for name, (mark, words) in _CBORE_DEPTHS.items():
        found: dict[float, tuple[float, str]] = {}
        for ref in f.source_refs:
            fact = facts.fact_at(mm, ref) if ref.startswith("dimensions[") else None
            if not fact or fact.get("dim_type") != "depth" or fact.get("hole_part") != mark:
                continue
            value = fact.get("value")
            if isinstance(value, int | float) and value > 0:
                key = facts.number_key(value)
                if key not in bad.get(ref, set()):
                    found.setdefault(key, (float(value), ref))
        read = getattr(f.params, name)
        value, ref = next(iter(found.values())) if len(found) == 1 else (None, None)
        update[name] = value
        if value is not None:
            if read is None or facts.number_key(read) != facts.number_key(value):
                was = "" if read is None else f" (Gemini had {read:g})"
                notes.append(
                    f"{_label(f)}: {words} {value:g} taken from {ref}, marked as the {mark}'s "
                    f"depth{was}."
                )
            continue
        if name == "hole_depth" and f.params.through and not found:
            continue  # a through hole has no depth to write down
        if found:
            why = f"different depths are marked as the {mark}'s ({', '.join(f'{v:g}' for v in found)})"
        else:
            why = f"no depth dimension it cites is marked as the {mark}'s"
        was = ""
        if read is not None:
            low = True
            was = f" Gemini's {read:g} was cleared and confidence set to low."
        notes.append(f"{_label(f)}: {words} left empty - {why}.{was} Check the drawing.")
    if update["hole_depth"] is not None and f.params.through:
        update["through"] = None
        low = True
        notes.append(
            f"{_label(f)}: read as a through hole, but the drawing gives the hole a depth; "
            "'through' cleared and confidence set to low. Check the drawing."
        )
    shallow, deep = update["cbore_depth"], update["hole_depth"]
    if shallow is not None and deep is not None and shallow >= deep:
        low = True
        notes.append(
            f"{_label(f)}: the counterbore depth {shallow:g} is not less than the hole depth "
            f"{deep:g} - the two may be swapped; confidence set to low. Check the drawing."
        )
    out = f.model_copy(update={"params": f.params.model_copy(update=update)})
    return out.model_copy(update={"confidence": "low"}) if low else out


# ── quantity ─────────────────────────────────────────────────────────────────
# a count written as "19X", "4 x Ø6.6", "3 X 3/8-16": a whole number, then X, then a word, a
# symbol or a fraction - never a size pair ("40 x 20"), a chamfer ("0.5 x 45°", "2 x 45°") or
# a thread pitch ("M6x1.0": the 6 follows a letter)
_COUNT_IN_TEXT = re.compile(
    r"(?<![\w.,/])(\d+)\s*[X×]\s*(?![\d.,]*\s*°)(?=[^\d.,\s]|\d+/\d+|$)", re.IGNORECASE
)
_COUNT_FACTS = ("features[", "threads[", "notes[")  # callouts and notes that state a count


def counts_in_text(text: str | None) -> list[int]:
    """The "NX" counts written in a text ("19X GROOVES" -> [19])."""
    return [int(m.group(1)) for m in _COUNT_IN_TEXT.finditer(text or "")]


def _linked_up(mm: dict, refs: Iterable[str]) -> list[str]:
    """The refs and every fact they point at through Module 1's links, transitively (a
    tolerance -> its dimension -> the feature that dimension belongs to)."""
    targets: dict[str, list[str]] = {}
    for target, linking in facts.links(mm).items():
        for r in linking:
            targets.setdefault(r, []).append(target)
    out, queue = list(dict.fromkeys(refs)), list(refs)
    while queue:
        for t in targets.get(queue.pop(0), []):
            if t not in out:
                out.append(t)
                queue.append(t)
    return out


def _counts(f: Feature, mm: dict) -> dict[int, list[str]]:
    """count -> the facts that state it: the `count` of a Module 1 feature, and "NX" written in
    a feature, thread or note the feature cites or is linked to."""
    found: dict[int, list[str]] = {}
    for ref in _linked_up(mm, f.source_refs):
        fact = facts.fact_at(mm, ref) if ref.startswith(_COUNT_FACTS) else None
        if not fact:
            continue
        count = fact.get("count") if ref.startswith("features[") else None
        stated = [count] if isinstance(count, int) and not isinstance(count, bool) else []
        for n in [*stated, *counts_in_text(str(fact.get("raw_text") or ""))]:
            if n >= 1 and ref not in found.setdefault(n, []):
                found[n].append(ref)
    return found


def quantity(f: Feature, mm: dict, notes: list[str]) -> Feature:
    """How many of the feature: the one count above 1 its facts state (a count of 1 is
    Module 1's default, so a "19X" in a linked callout wins over it). Different counts above 1
    -> quantity 1 and a note."""
    found = _counts(f, mm)
    many = {n: refs for n, refs in found.items() if n > 1}
    if len(many) == 1:
        n, refs = next(iter(many.items()))
        if not any(r.startswith("features[") and r in f.source_refs for r in refs):
            notes.append(
                f"{_label(f)}: quantity {n} from {', '.join(refs)} ({n}X), linked to the "
                "feature's facts."
            )
        return f.model_copy(update={"quantity": n})
    if len(many) > 1:
        stated = "; ".join(f"{n} in {', '.join(refs)}" for n, refs in sorted(many.items()))
        notes.append(
            f"{_label(f)}: its facts state different counts ({stated}); quantity left at 1 - "
            "check it."
        )
    return f


# ── face ─────────────────────────────────────────────────────────────────────
def view_face(view: str | None) -> str | None:
    """The face a named view looks at ('FRONT VIEW' -> front); None if not clear."""
    text = (view or "").upper()
    hits = {face for word, face in _VIEW_WORDS if re.search(rf"\b{word}\b", text)}
    return hits.pop() if len(hits) == 1 else None


def read_face(view: str | None, edge: str | None) -> str | None:
    """The face a feature opens onto, from the view it was read in and, for a feature cut
    into the view's outline, the edge it is on (FRONT VIEW + bottom edge -> bottom)."""
    looked_at = view_face(view)
    if looked_at is None or edge is None:
        return looked_at
    return _EDGE_FACE[looked_at].get(edge)


def check_face(f: Feature, notes: list[str], projection: str | None = None) -> Feature:
    """`projection`: "first" / "third" from the title block; None = unknown, then an edge of a
    top / bottom / side / rear view is not used to check the face (which view is which depends
    on the projection): confidence at most medium, with a note."""
    face, view, edge = f.location.face, f.location.view, f.location.view_edge
    if f.type in ROTATIONAL_TYPES or face == "unknown":
        return f
    if edge and projection is None and view_face(view) not in (None, "front"):
        notes.append(
            f"{_label(f)}: face {face!r} read at the {edge} edge of the {view}, but the drawing's "
            "projection is not known (title block), so that edge cannot be checked"
            + ("; confidence lowered to medium." if f.confidence == "high" else ".")
            + " Check the face."
        )
        return f.model_copy(update={"confidence": "medium"}) if f.confidence == "high" else f
    seen_from = read_face(view, edge)
    where = f"{view}, {edge} edge" if edge else view
    if seen_from is None:
        if f.confidence == "high":
            notes.append(
                f"{_label(f)}: confidence lowered to medium - face {face!r} is not tied to a named "
                f"drawing view ({'view: ' + repr(view) if view else 'no view given'}). Check the face."
            )
            return f.model_copy(update={"confidence": "medium"})
        return f
    if seen_from != face:
        notes.append(
            f"{_label(f)}: face {face!r} does not match the view it was read from ({where} -> "
            f"{seen_from}); confidence set to low. Check the face."
        )
        return f.model_copy(update={"confidence": "low"})
    return f


# ── turned types on a milled part ────────────────────────────────────────────
def _round_section(bbox: BoundingBox) -> bool:
    if bbox.turning_axis is not None:
        return True
    sides = sorted((bbox.x, bbox.y, bbox.z))
    return any(b - a <= _ROUND_SECTION * b for a, b in itertools.pairwise(sides))


def check_turned_types(
    features: list[Feature], bbox: BoundingBox | None, notes: list[str]
) -> list[Feature]:
    """An internal turned type (ID_BORE...) makes the part 'round' for the stock suggestion
    and the confirm gate. On a part with no outside turned feature and a box with no round
    section (80 x 50 x 30 block) it is almost always a milled hole: flagged, not retyped."""
    if bbox is None or _round_section(bbox):
        return features
    if any(f.type in ROTATIONAL_TYPES - _INTERNAL_TURNED for f in features):
        return features
    out = []
    for f in features:
        if f.type in _INTERNAL_TURNED:
            instead = _MILLED_ALTERNATIVE.get(f.type)
            notes.append(
                f"{_label(f)}: a turned type, but the part has no outside turned feature and its "
                f"box ({bbox.x:g} x {bbox.y:g} x {bbox.z:g}) has no round section - the part "
                "looks milled; confidence set to low."
                + (f" If it is milled, change the type to {instead}." if instead else "")
            )
            f = f.model_copy(update={"confidence": "low"})
        out.append(f)
    return out


# ── tap drills ───────────────────────────────────────────────────────────────
def _callouts(mm: dict, refs: Iterable[str], targets: dict[str, list[str]]) -> set[str]:
    """The whole-callout facts (Module 1 features, threads) these refs are or are linked to."""
    out: set[str] = set()
    for ref in refs:
        for r in (ref, *targets.get(ref, [])):
            if r.startswith(_CALLOUT_FACTS):
                out.add(r)
    return out


def _nominal(mm: dict, refs: Iterable[str], designation: str | None) -> float | None:
    for ref in refs:
        fact = facts.fact_at(mm, ref) if ref.startswith("threads[") else None
        if fact and isinstance(fact.get("nominal_diameter"), int | float):
            return float(fact["nominal_diameter"])
    m = _METRIC_NOMINAL.match(designation or "")
    return float(m.group(1)) if m else None


def _drill_in_text(mm: dict, refs: Iterable[str], diameter: float) -> bool:
    """A cited fact's text has the drill callout of this diameter ("DRILL Ø5 x 15 DEEP")."""
    for ref in refs:
        text = str((facts.fact_at(mm, ref) or {}).get("raw_text") or "")
        for m in _DRILL_IN_TEXT.finditer(text):
            if facts.number_key(float(m.group(1).replace(",", "."))) == facts.number_key(diameter):
                return True
    return False


def tap_drill_of(mm: dict, holes: dict[int, tuple], threads: dict[int, tuple]) -> dict[int, int]:
    """{hole index: thread index} for each HOLE that is the tap drill of a thread: it is in the
    same callout - both cite, or are linked to, the same Module 1 feature / thread fact; or,
    for a hole with no callout fact of its own, the thread's callout text has "DRILL Ø<its
    diameter>" - and it is smaller than the thread's nominal size.
    holes: index -> (diameter, source_refs); threads: index -> (designation, source_refs).
    A hole that matches more than one thread is left alone."""
    targets: dict[str, list[str]] = {}
    for target, refs in facts.links(mm).items():
        for r in refs:
            targets.setdefault(r, []).append(target)
    out: dict[int, int] = {}
    for h, (diameter, h_refs) in holes.items():
        if diameter is None:
            continue
        matches = []
        for t, (designation, t_refs) in threads.items():
            h_call, t_call = _callouts(mm, h_refs, targets), _callouts(mm, t_refs, targets)
            nominal = _nominal(mm, [*t_refs, *t_call], designation)
            in_text = _drill_in_text(mm, {*t_refs, *t_call}, diameter)
            # a hole with a callout of its own is in the thread's callout only if they share it;
            # the drill text of the thread's callout decides only for a hole without one
            same = bool(h_call & t_call) if h_call else in_text
            if same and (diameter < nominal if nominal is not None else in_text):
                matches.append(t)
        if len(matches) == 1:
            out[h] = matches[0]
    return out


# ── impossible geometry ──────────────────────────────────────────────────────
# the param that gives a turned feature's extent along the axis, from its axial position
_EXTENT = EXTENT_PARAM  # an external thread's extent is its length (it was read from depth)
_OUTSIDE_DIAMETER = ("OD_CYLINDER",)  # one per axial zone; a groove or thread sits in it
_INSIDE_DIAMETER = ("ID_BORE", "AXIAL_HOLE", "GROOVE_ID")  # must be smaller than the OD around
_LENGTHS = ("length", "depth", "width")
_DIAMETERS = ("diameter", "max_diameter", "hole_diameter", "cbore_diameter", "csk_diameter")
_EPS = 0.001  # mm


def _zone(f: Feature, part_length: float | None) -> tuple[str, float, float] | None:
    """(end, start, stop) of a turned feature along the axis: from the left end when the part
    length is known (a 'right' position converted), else from the end it is measured from."""
    param = _EXTENT.get(f.type)
    extent = getattr(f.params, param) if param else None
    axial = f.location.axial_position
    if extent is None or axial is None:
        return None
    start, stop = axial.distance_mm, axial.distance_mm + extent
    if axial.from_end == "right" and part_length is not None:
        return ("left", part_length - stop, part_length - start)
    return (axial.from_end, start, stop)


def _overlap(a: tuple[str, float, float], b: tuple[str, float, float]) -> bool:
    return a[0] == b[0] and min(a[2], b[2]) - max(a[1], b[1]) > _EPS


def _zone_text(z: tuple[str, float, float]) -> str:
    return f"{z[1]:g}-{z[2]:g} mm from the {z[0]} end"


def _part_size(features: list[Feature], bbox: BoundingBox) -> tuple[float | None, float | None]:
    """(diameter, length) of a round part whose turning axis is known; (None, None) else."""
    if not stock.is_round_part(features) or stock.turning_axis(bbox) is None:
        return None, None
    return stock.round_axes(bbox)


def _check_size(f: Feature, zone, part: tuple, bbox: BoundingBox | None, flag) -> None:
    """One feature against the part: its extent along the axis (round part, axis known),
    else its lengths against the box's longest side; its diameters against the part's
    diameter (a bore must be smaller), else against the longest side."""
    diameter, length, largest = part
    param = _EXTENT.get(f.type)
    extent = getattr(f.params, param) if param else None
    if length is not None and extent is not None and extent > length + _EPS:
        flag([f], f"{param} {extent:g} mm is longer than the part ({length:g} mm)")
    elif length is not None and zone is not None and (zone[1] < -_EPS or zone[2] > length + _EPS):
        flag(
            [f], f"its axial zone ({_zone_text(zone)}) runs past the part's length ({length:g} mm)"
        )
    if largest is not None and (length is None or param is None):
        for p in _LENGTHS:
            v = getattr(f.params, p)
            if v is not None and v > largest + _EPS:
                size = f"{bbox.x:g} x {bbox.y:g} x {bbox.z:g} mm"
                flag([f], f"{p} {v:g} mm is larger than the part ({size})")
    limit = diameter if diameter is not None else largest
    inside = f.type in _INSIDE_DIAMETER and diameter is not None
    what = "the part's diameter" if diameter is not None else "the part"
    for p in _DIAMETERS:
        v = getattr(f.params, p)
        if limit is None or v is None:
            continue
        if inside and v >= limit - _EPS:
            flag([f], f"{p} {v:g} mm is not smaller than {what} ({limit:g} mm)")
        elif v > limit + _EPS:
            flag([f], f"{p} {v:g} mm is larger than {what} ({limit:g} mm)")


def check_geometry(
    features: list[Feature], bbox: BoundingBox | None, notes: list[str]
) -> list[Feature]:
    """Geometry that cannot be machined as written - almost always a misread type, size or
    position. Each problem: a note naming the features; their confidence set to low. Nothing
    is changed or removed, and the confirm gate does not block on it."""
    flagged: dict[str, None] = {}
    diameter, length = _part_size(features, bbox) if bbox else (None, None)
    largest = max(bbox.x, bbox.y, bbox.z) if bbox else None
    zones = {f.id: _zone(f, length) for f in features}

    def flag(fs: list[Feature], text: str) -> None:
        names = " and ".join(_label(f) for f in fs)
        notes.append(
            f"{names}: {text} - impossible; confidence set to low. Check the type, size and "
            "axial position."
        )
        flagged.update(dict.fromkeys(f.id for f in fs))

    for a, b in itertools.combinations(features, 2):
        za, zb = zones[a.id], zones[b.id]
        da, db = a.params.diameter, b.params.diameter
        if za is None or zb is None or da is None or db is None or not _overlap(za, zb):
            continue
        if a.type in _OUTSIDE_DIAMETER and b.type in _OUTSIDE_DIAMETER and abs(da - db) > _EPS:
            flag(
                [a, b],
                f"two outside diameters (Ø{da:g}, Ø{db:g}) over the same axial zone "
                f"({_zone_text(za)}; {_zone_text(zb)})",
            )
        for od, bore, d_od, d_bore in ((a, b, da, db), (b, a, db, da)):
            if (
                od.type in _OUTSIDE_DIAMETER
                and bore.type in _INSIDE_DIAMETER
                and d_bore >= d_od - _EPS
            ):
                flag(
                    [bore, od],
                    f"bore Ø{d_bore:g} is not smaller than the outside diameter Ø{d_od:g} in "
                    f"the same axial zone ({_zone_text(zones[bore.id])})",
                )

    for f in features:
        _check_size(f, zones[f.id], (diameter, length, largest), bbox, flag)

    return [f.model_copy(update={"confidence": "low"}) if f.id in flagged else f for f in features]
