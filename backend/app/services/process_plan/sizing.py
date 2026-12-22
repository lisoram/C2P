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
"""

import math
from dataclasses import dataclass

from app.schemas.part_model import Feature
from app.services.process_plan.rulebook import Facts, FastenerHole, MetricThread, RuleBook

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


def _n(x: float) -> str:
    return f"{x:g}"


def screw_row(book: RuleBook, thread: MetricThread) -> tuple[FastenerHole | None, str]:
    """The fastener_holes row for a thread: its own, else the same nominal size's (4B)."""
    own = book.fastener_holes.get(thread.designation)
    if own:
        return own, f"fastener_holes row {own.thread}"
    name = f"M{_n(thread.nominal_d_mm)}"
    row = book.fastener_holes.get(name)
    note = f"fastener_holes row {name} (same nominal size as {thread.designation})"
    return row, note


def _unknown_thread(written: str | None) -> str:
    return f"thread {written or '(none)'} is not in metric_threads, so no size"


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
        return StepSize(problem=_unknown_thread(written))
    drawing_cbore = size_rule == "CBORE_DIA" and p.cbore_diameter is not None
    if written and thread is None and D is None and size_rule in D_RULES and not drawing_cbore:
        return StepSize(
            problem=_unknown_thread(written)
        )  # the thread gives D: say why it is missing

    if size_rule == "D":
        if D is None:
            return StepSize(problem=f"{d_name} not known, so no size")
        what = (
            f"thread {thread.designation} nominal Ø{_n(D)}"
            if thread
            else f"feature diameter Ø{_n(D)}"
            if p.diameter is not None
            else f"feature width {_n(D)}"
        )
        return StepSize(D, what)

    if size_rule == "D_MINUS_P":
        if thread.tap_drill_cut_mm is None:
            return StepSize(
                problem=f"metric_threads has no cutting tap drill for {thread.designation}"
            )
        return StepSize(
            thread.tap_drill_cut_mm,
            f"tap drill for {thread.designation}, cutting tap (metric_threads): "
            f"{_n(thread.tap_drill_cut_mm)}",
        )

    if size_rule == "D_MINUS_HALF_P":
        if thread.tap_drill_form_mm is None:
            return StepSize(
                problem=f"metric_threads has no forming tap drill for {thread.designation}"
            )
        return StepSize(
            thread.tap_drill_form_mm,
            f"tap drill for {thread.designation}, forming tap (metric_threads): "
            f"{_n(thread.tap_drill_form_mm)}",
        )

    if size_rule == "REAM_PREDRILL":
        if D is None:
            return StepSize(problem=f"{d_name} not known, so no pre-drill size")
        row = next(
            (
                r
                for r in book.ream_allowances
                if r.material_scope == "general" and r.dia_over_mm < D <= r.dia_upto_mm
            ),
            None,
        )
        if row is None:
            return StepSize(problem=f"ream_allowances has no row for Ø{_n(D)}")
        allowance = (row.allowance_min_mm + row.allowance_max_mm) / 2
        size = math.floor((D - allowance) * 10 + 1e-9) / 10
        return StepSize(
            size,
            f"Ø{_n(D)} minus ream allowance {_n(allowance)} (ream_allowances, general, "
            f"Ø{_n(row.dia_over_mm)}-{_n(row.dia_upto_mm)}), rounded down to 0.1: {_n(size)}",
        )

    if size_rule == "BORE_PREDRILL":
        if D is None:
            return StepSize(problem=f"{d_name} not known, so no pre-drill size")
        stock = size_param or 0.0
        size = round(D - 2 * stock, 1)
        return StepSize(size, f"Ø{_n(D)} minus 2 x {_n(stock)} stock per side: {_n(size)}")

    if size_rule in ("CLEARANCE_MEDIUM", "CBORE_DIA"):
        if size_rule == "CBORE_DIA" and p.cbore_diameter is not None:
            return StepSize(
                p.cbore_diameter, f"counterbore Ø{_n(p.cbore_diameter)} from the drawing"
            )
        if thread is None:
            return StepSize(problem=_unknown_thread(written))
        row, where = screw_row(book, thread)
        if row is None:
            same = f"M{_n(thread.nominal_d_mm)}"
            also = f" or {same}" if same != thread.designation else ""
            return StepSize(problem=f"fastener_holes has no row for {thread.designation}{also}")
        value = row.clearance_medium_mm if size_rule == "CLEARANCE_MEDIUM" else row.cbore_dia_mm
        if value is None:
            return StepSize(problem=f"{where} has no value for this size")
        what = (
            "clearance hole (medium, ISO 273)"
            if size_rule == "CLEARANCE_MEDIUM"
            else ("counterbore (ISO 4762)")
        )
        return StepSize(value, f"{what} from {where}: {_n(value)}")

    if size_rule == "CSK_DIA":
        if p.csk_diameter is None:
            return StepSize(problem="countersink diameter not known, so no size")
        return StepSize(p.csk_diameter, f"countersink >= Ø{_n(p.csk_diameter)} from the drawing")

    if size_rule == "SPOT_FOR_D":
        if D is None:
            return StepSize(problem=f"{d_name} not known, so no spot drill size")
        size = round(D + 2 * SPOT_CHAMFER_MM, 4)
        return StepSize(
            size,
            f"spot drill >= Ø{_n(D)} + 2 x {_n(SPOT_CHAMFER_MM)} = {_n(size)}, else the largest "
            f"<= {_n(SPOT_FALLBACK_MAX_MM)}",
        )

    if size_rule == "CORNER_RADIUS_LIMIT":
        if p.corner_radius is not None:
            size = round(2 * p.corner_radius * CORNER_FACTOR, 4)
            return StepSize(
                size, f"end mill <= 2 x R{_n(p.corner_radius)} x {_n(CORNER_FACTOR)} = {_n(size)}"
            )
        if D is None:
            return StepSize(problem="no corner radius and no feature size, so no end mill limit")
        return StepSize(D, f"end mill <= feature size {_n(D)} (no corner radius given)")

    if size_rule == "CONCAVE_RADIUS_LIMIT":
        if p.min_concave_radius is None:
            return StepSize(
                caveat="smallest concave radius not given, so the tool size is not checked"
            )
        size = round(2 * p.min_concave_radius, 4)
        return StepSize(size, f"tool <= 2 x R{_n(p.min_concave_radius)} = {_n(size)}")

    if size_rule == "NOSE_RADIUS_LIMIT":
        if p.min_concave_radius is not None:
            return StepSize(
                caveat=f"insert nose radius against R{_n(p.min_concave_radius)} is not checked "
                "(not in the reference resolver)"
            )
        return StepSize(basis="any finishing insert")

    if size_rule == "WIDTH_FRACTION":
        if facts.width is None:
            return StepSize(problem="width not known, so no end mill limit")
        size = round((size_param or 0) * facts.width, 2)
        return StepSize(
            size, f"end mill <= {_n(size_param or 0)} x width {_n(facts.width)} = {_n(size)}"
        )

    if size_rule == "PITCH":
        return StepSize(basis=f"pitch {_n(thread.pitch_mm)} ({thread.designation}, metric_threads)")

    if size_rule == "WIDTH_LE":
        if facts.width is None:
            return StepSize(problem="width not known, so no insert width")
        return StepSize(facts.width, f"insert width <= {_n(facts.width)}")

    if size_rule == "PARTOFF_WIDTH":
        if D is None:
            return StepSize(problem=f"{d_name} not known, so no parting width")
        size = 2.0 if D <= 25 else 3.0 if D <= 50 else 4.0 if D <= 80 else 5.0
        return StepSize(size, f"parting insert width for bar Ø{_n(D)}: {_n(size)}")

    if size_rule == "ANY":
        return StepSize()

    return StepSize(problem=f"size rule {size_rule} is not one this service knows")
