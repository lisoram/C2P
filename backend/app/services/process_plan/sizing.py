"""
Module 4, Phase B: the tool size of a rule step (rule_operations.size_rule).

Pure functions on the feature, its Phase A inputs and the rule book's sizing tables
(metric_threads, fastener_holes, ream_allowances). The vocabulary is the tooling schema's
comment above rule_operations; the arithmetic is the Module 3 reference resolver's
(tools/tooling_db/resolve_feature.py, `Resolver.size`), except where noted.

Decided with the team (Phase B):
- SPOT_FOR_D and CORNER_RADIUS_LIMIT follow the schema comment, not the reference resolver:
  a spot drill >= D + 2 x 0.2 mm (else the largest <= 12 mm); an end mill <= 2 x corner radius
  x 0.8, else <= the feature size D.
- Clearance hole and counterbore (fastener_holes) for a thread that has no row of its own
  (M8x1): the row of the same nominal size (M8), named in the size basis. No row for that size
  -> needs review.
- A size that cannot be computed (an unknown thread, a missing size input, no table row) ->
  needs review with the reason; no tool is searched for.
- Wording (23 Dec 2026): problems, caveats and size bases in plain words; a problem that is a
  missing fact names it (`missing`), so the feature's review item for that fact lists the step.
- Inch threads (B1, 24 Dec 2026): sizes from the designation (inputs.inch_thread), each basis
  naming its formula and source; the screw clearance hole table is metric, so an inch screw
  has no clearance hole or counterbore size unless the drawing gives it.
"""

import math
from dataclasses import dataclass

from app.schemas.part_model import Feature
from app.services.process_plan.rulebook import Facts, FastenerHole, MetricThread, RuleBook
from app.services.process_plan.wording import fact_text

SPOT_CHAMFER_MM = 0.2  # schema: "smallest spot drill with dc >= D + 2*0.2 (chamfer)"
SPOT_FALLBACK_MAX_MM = 12.0  # "... else largest <= 12"
CORNER_FACTOR = 0.8  # "end mill dc <= 2 * inner corner radius (0.8 factor)"
PRE_DRILL_RULES = frozenset({"REAM_PREDRILL", "BORE_PREDRILL"})
THREAD_RULES = frozenset({"D_MINUS_P", "D_MINUS_HALF_P", "PITCH", "CLEARANCE_MEDIUM", "CBORE_DIA"})
D_RULES = frozenset(
    {"D", "REAM_PREDRILL", "BORE_PREDRILL", "SPOT_FOR_D", "PARTOFF_WIDTH", "CBORE_DIA"}
)  # rules that need the feature size D


@dataclass(frozen=True)
class StepSize:
    size_mm: float | None = None
    basis: str | None = None
    problem: str | None = None  # the size cannot be found: needs review, no tool search
    caveat: str | None = None  # a size limit that could not be checked: review, tool still found
    missing: str | None = None  # the problem is this missing fact ("depth", "thread size"...)


def _n(x: float) -> str:
    return f"{x:g}"


def screw_row(book: RuleBook, thread: MetricThread) -> tuple[FastenerHole | None, str]:
    """The fastener_holes row for a thread: its own, else the same nominal size's (4B)."""
    own = book.fastener_holes.get(thread.designation)
    if own:
        return own, f"screw clearance hole table, row {own.thread}"
    name = f"M{_n(thread.nominal_d_mm)}"
    row = book.fastener_holes.get(name)
    note = f"screw clearance hole table, row {name} (same nominal size as {thread.designation})"
    return row, note


def bore_size(D: float, thread: MetricThread | None) -> tuple[float, str]:
    """B2 (24 Dec 2026): the diameter a lathe pre-drill is for, and its words: a bore's
    diameter; for an internal thread, the bore it is cut in - its tap drill (cutting) size, the
    size its rule bores to before threading (D_MINUS_P), never its major diameter."""
    if thread is not None and thread.tap_drill_cut_mm is not None:
        cut = thread.tap_drill_cut_mm
        return cut, f"Ø{_n(cut)} (the bore for thread {thread.designation}, its tap drill size)"
    return D, f"Ø{_n(D)}"


def _missing(fact: str, feature: Feature) -> StepSize:
    text = fact_text(fact, feature.type, feature.params.thread_designation)
    return StepSize(problem=text, missing=fact)


def size_step(
    size_rule: str,
    size_param: float | None,
    feature: Feature,
    facts: Facts,
    thread: MetricThread | None,
    book: RuleBook,
) -> StepSize:
    p = feature.params
    D = facts.D
    d_name = facts.D_name
    written = p.thread_designation

    if size_rule in THREAD_RULES and size_rule not in ("CBORE_DIA",) and thread is None:
        return _missing("thread size", feature)
    drawing_cbore = size_rule == "CBORE_DIA" and p.cbore_diameter is not None
    if written and thread is None and D is None and size_rule in D_RULES and not drawing_cbore:
        return _missing("thread size", feature)  # the thread gives D: say why it is missing

    if size_rule == "D":
        if D is None:
            return _missing(d_name, feature)
        what = (
            f"thread {thread.designation} nominal Ø{_n(D)}"
            if thread
            else f"feature diameter Ø{_n(D)}"
            if p.diameter is not None
            else f"feature width {_n(D)}"
        )
        return StepSize(D, what)

    if size_rule in ("D_MINUS_P", "D_MINUS_HALF_P") and thread.inch:
        cut = size_rule == "D_MINUS_P"
        value = thread.tap_drill_cut_mm if cut else thread.tap_drill_form_mm
        formula = "D − P" if cut else "D − P/2"
        p_text = _n(thread.pitch_mm) if cut else f"{_n(thread.pitch_mm)}/2"
        return StepSize(
            value,
            f"tap drill for {thread.designation}, {'cutting' if cut else 'forming'} tap: "
            f"{formula} = {_n(thread.nominal_d_mm)} − {p_text} = {_n(value)} (Sandvik Coromant "
            "threading formulas; D and P from the designation, ASME B1.1)",
        )

    if size_rule == "D_MINUS_P":
        if thread.tap_drill_cut_mm is None:
            return StepSize(
                problem=f"The metric thread table has no tap drill size for {thread.designation} "
                "(cutting tap). Choose the drill by hand."
            )
        return StepSize(
            thread.tap_drill_cut_mm,
            f"tap drill for {thread.designation}, cutting tap (metric thread table): "
            f"{_n(thread.tap_drill_cut_mm)}",
        )

    if size_rule == "D_MINUS_HALF_P":
        if thread.tap_drill_form_mm is None:
            return StepSize(
                problem=f"The metric thread table has no tap drill size for {thread.designation} "
                "(forming tap). Choose the drill by hand."
            )
        return StepSize(
            thread.tap_drill_form_mm,
            f"tap drill for {thread.designation}, forming tap (metric thread table): "
            f"{_n(thread.tap_drill_form_mm)}",
        )

    if size_rule == "REAM_PREDRILL":
        if D is None:
            return _missing(d_name, feature)
        row = next(
            (
                r
                for r in book.ream_allowances
                if r.material_scope == "general" and r.dia_over_mm < D <= r.dia_upto_mm
            ),
            None,
        )
        if row is None:
            return StepSize(
                problem=f"The reaming allowance table has no row for Ø{_n(D)}. Choose the drill "
                "by hand."
            )
        allowance = (row.allowance_min_mm + row.allowance_max_mm) / 2
        size = math.floor((D - allowance) * 10 + 1e-9) / 10
        return StepSize(
            size,
            f"Ø{_n(D)} minus the reaming allowance {_n(allowance)} (reaming allowance table, "
            f"general, Ø{_n(row.dia_over_mm)}-{_n(row.dia_upto_mm)}), rounded down to 0.1: "
            f"{_n(size)}",
        )

    if size_rule == "BORE_PREDRILL":
        if D is None:
            return _missing(d_name, feature)
        stock = size_param or 0.0
        bore, what = bore_size(D, thread)
        size = round(bore - 2 * stock, 1)
        return StepSize(size, f"{what} minus 2 x {_n(stock)} stock per side: {_n(size)}")

    if size_rule in ("CLEARANCE_MEDIUM", "CBORE_DIA"):
        if size_rule == "CBORE_DIA" and p.cbore_diameter is not None:
            return StepSize(
                p.cbore_diameter, f"counterbore Ø{_n(p.cbore_diameter)} from the drawing"
            )
        if thread is None:
            return _missing("thread size", feature)
        if thread.inch:
            return StepSize(
                problem=f"The screw clearance hole table is for metric screws (ISO 273, ISO 4762), "
                f"so it has no size for inch thread {thread.designation}. Choose the size by hand."
            )
        row, where = screw_row(book, thread)
        if row is None:
            same = f"M{_n(thread.nominal_d_mm)}"
            also = f" or {same}" if same != thread.designation else ""
            return StepSize(
                problem=f"The screw clearance hole table has no row for {thread.designation}"
                f"{also}. Choose the size by hand."
            )
        value = row.clearance_medium_mm if size_rule == "CLEARANCE_MEDIUM" else row.cbore_dia_mm
        if value is None:
            return StepSize(
                problem=f"The {where} has no value for this size. Choose the size by hand."
            )
        what = (
            "clearance hole (medium, ISO 273)"
            if size_rule == "CLEARANCE_MEDIUM"
            else ("counterbore (ISO 4762)")
        )
        return StepSize(value, f"{what} from {where}: {_n(value)}")

    if size_rule == "CSK_DIA":
        if p.csk_diameter is None:
            return _missing("countersink diameter", feature)
        return StepSize(
            p.csk_diameter, f"countersink at least Ø{_n(p.csk_diameter)} from the drawing"
        )

    if size_rule == "SPOT_FOR_D":
        if D is None:
            return _missing(d_name, feature)
        size = round(D + 2 * SPOT_CHAMFER_MM, 4)
        return StepSize(
            size,
            f"spot drill at least Ø{_n(D)} + 2 x {_n(SPOT_CHAMFER_MM)} = {_n(size)}, else the "
            f"largest up to Ø{_n(SPOT_FALLBACK_MAX_MM)}",
        )

    if size_rule == "CORNER_RADIUS_LIMIT":
        if p.corner_radius is not None:
            size = round(2 * p.corner_radius * CORNER_FACTOR, 4)
            return StepSize(
                size,
                f"end mill at most 2 x R{_n(p.corner_radius)} x {_n(CORNER_FACTOR)} = {_n(size)}",
            )
        if D is None:
            return StepSize(
                problem="Neither the corner radius nor the feature size is known, so there is no "
                "end mill size limit. Check the drawing."
            )
        return StepSize(D, f"end mill at most the feature size {_n(D)} (no corner radius given)")

    if size_rule == "CONCAVE_RADIUS_LIMIT":
        if p.min_concave_radius is None:
            return StepSize(
                caveat="The smallest inside radius is not given, so the tool size is not "
                "checked. Check the drawing."
            )
        size = round(2 * p.min_concave_radius, 4)
        return StepSize(size, f"tool at most 2 x R{_n(p.min_concave_radius)} = {_n(size)}")

    if size_rule == "NOSE_RADIUS_LIMIT":
        if p.min_concave_radius is not None:
            return StepSize(
                caveat="The insert nose radius is not checked against the smallest inside "
                f"radius R{_n(p.min_concave_radius)} (this program cannot check it yet). Check it "
                "by hand."
            )
        return StepSize(basis="any finishing insert")

    if size_rule == "WIDTH_FRACTION":
        if facts.width is None:
            return _missing("width", feature)
        size = round((size_param or 0) * facts.width, 2)
        return StepSize(
            size,
            f"end mill at most {_n(size_param or 0)} x width {_n(facts.width)} = {_n(size)}",
        )

    if size_rule == "PITCH":
        if thread.inch:
            return StepSize(
                basis=f"pitch {_n(thread.pitch_mm)} ({thread.designation}: 25.4 / "
                f"{thread.tpi:g} threads per inch)"
            )
        return StepSize(
            basis=f"pitch {_n(thread.pitch_mm)} ({thread.designation}, metric thread table)"
        )

    if size_rule == "WIDTH_LE":
        if facts.width is None:
            return _missing("width", feature)
        return StepSize(facts.width, f"insert width at most {_n(facts.width)}")

    if size_rule == "PARTOFF_WIDTH":
        if D is None:
            return _missing(d_name, feature)
        size = 2.0 if D <= 25 else 3.0 if D <= 50 else 4.0 if D <= 80 else 5.0
        return StepSize(size, f"parting insert width for bar Ø{_n(D)}: {_n(size)}")

    if size_rule == "ANY":
        return StepSize()

    return StepSize(
        problem=f"The tooling data's size rule {size_rule} is not one this program knows. Choose "
        "the size by hand."
    )
