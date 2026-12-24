"""
Module 4, Phase A: the values a feature's rule conditions are checked against, read from a
confirmed part-model feature.

Decided with the team:
- D: a thread's nominal diameter for features that carry a thread (their type has the
  `thread_designation` param), otherwise `diameter`, otherwise `width` (as the Module 3
  reference resolver does).
- Thread: `thread_designation` is matched to a tooling `metric_threads` row only when its
  diameter and pitch both match that row ("M6x1.0-6H" -> M6, pitch 1.0). A designation with
  no pitch matches the row of exactly that name ("M8", the coarse thread). Anything else -
  inch threads, a pitch the table does not have, text that is not a metric designation - is
  an unknown thread. The class ("-6H") is not read.
- IT grade: the tightest of `it_grade` and the IT number of the feature's size fit codes
  (H7 -> 7, js6 -> 6). Thread classes (6H, 6g, 2B) are not fit codes and are never read as
  IT grades. Sources that disagree -> needs review.
- IT grade derived from a size tolerance (ISO 286-1, iso286.py). A +/- or limits tolerance
  on the feature's diameter or width (its linked size `nominal_mm` equals that param), on a
  feature with no it_grade and no fit code, gives the loosest IT grade whose standard
  tolerance is not larger than the band (upper - lower). Still needs review, saying the
  grade was derived. Never on threads; a tolerance not on a size, with a limit missing, or
  outside the table keeps IT 12 (the tooling rule for "no tolerance") and needs review,
  showing the tolerance. Inch limits: the stored mm limits are exact conversions of the inch
  limits (Module 2.5), never the drawing's rounded mm text.
- Ra: the smallest of `ra`, `floor_ra` and the feature's Ra finish values. Sources that
  disagree -> needs review. A finish that is not Ra (Rz, an N grade left as written) is not
  read and needs review.
"""

import re
from dataclasses import dataclass

from app.schemas.part_model import OPTIONAL_PARAMS, REQUIRED_PARAMS, Feature, FeatureTolerance
from app.schemas.process_plan import RuleInputs, ThreadInputs
from app.services.process_plan import iso286
from app.services.process_plan.rulebook import Facts, MaterialGroup, MetricThread
from app.services.process_plan.wording import in_brackets

DEFAULT_IT = 12  # tooling schema: "A feature with no tolerance is evaluated as IT 12"

_METRIC = re.compile(r"^M(?P<d>\d+(?:\.\d+)?)(?:X(?P<p>\d+(?:\.\d+)?))?(?:-?(?:\d[A-Z]){1,2})?$")
_FIT_CODE = re.compile(r"^(?P<letters>[A-Z]{1,2})(?P<it>\d{1,2})$", re.IGNORECASE)
_THREAD_CLASS = re.compile(r"^(?:\d[A-Z]){1,2}$", re.IGNORECASE)  # 6H, 6g, 2B, 5H6H
_EPS = 1e-9


def has_thread(feature_type: str) -> bool:
    params = REQUIRED_PARAMS[feature_type] + OPTIONAL_PARAMS[feature_type]
    return "thread_designation" in params


def match_thread(written: str, threads: tuple[MetricThread, ...]) -> MetricThread | None:
    text = re.sub(r"\s+", "", written.upper()).replace("×", "X")
    m = _METRIC.match(text)
    if not m:
        return None
    d = float(m["d"])
    if m["p"] is None:
        name = f"M{m['d']}"
        return next((t for t in threads if t.designation.upper() == name), None)
    p = float(m["p"])
    return next(
        (t for t in threads if abs(t.nominal_d_mm - d) < _EPS and abs(t.pitch_mm - p) < _EPS),
        None,
    )


def _num(x: float) -> str:
    return f"{x:g}"


def _tolerance_text(t) -> str:
    if t.text:
        return t.text
    return f"{_num(t.upper_mm) if t.upper_mm is not None else '?'} / " + (
        f"{_num(t.lower_mm) if t.lower_mm is not None else '?'} mm"
    )


def _where(ref: str | None) -> str:
    return in_brackets(ref)


def it_grade(feature: Feature) -> tuple[int, list[str]]:
    """The tightest IT grade on the feature, and the reasons to review it."""
    reasons: list[str] = []
    sources: list[tuple[int, str]] = []
    if feature.params.it_grade is not None:
        sources.append((feature.params.it_grade, f"part model IT{feature.params.it_grade}"))
    for t in feature.tolerances:
        code = (t.fit_code or "").strip()
        if not code or _THREAD_CLASS.match(code):
            continue
        m = _FIT_CODE.match(code)
        if m and 1 <= int(m["it"]) <= 18:
            sources.append((int(m["it"]), f"fit code {code}{_where(t.source_ref)}"))
        else:
            reasons.append(
                f"Fit code {code}{_where(t.source_ref)} could not be read as a tolerance grade. "
                "Check it."
            )
    if sources:
        grade = min(g for g, _ in sources)
        if len({g for g, _ in sources}) > 1:
            reasons.append(
                "The tolerance grade is given more than once and the values differ "
                f"({', '.join(s for _, s in sources)}). The tightest, IT{grade}, is used. "
                "Check it."
            )
        return grade, reasons
    deviations = [t for t in feature.tolerances if t.tol_type in ("plus_minus", "limits")]
    if not deviations:
        return DEFAULT_IT, reasons
    derived: list[int] = []
    derived_reasons: list[str] = []
    not_derived: list[tuple[FeatureTolerance, str | None]] = []
    for t in deviations:
        grade, why = _derived_grade(feature, t)
        if grade is None:
            not_derived.append((t, why))
        else:
            derived.append(grade)
            derived_reasons.append(why)
    lookup_problems = [
        f"Tolerance {_tolerance_text(t)}{_where(t.source_ref)}: {why}, so no tolerance grade "
        "was worked out from it."
        for t, why in not_derived
        if why
    ]
    if not derived:
        shown = ", ".join(f"{_tolerance_text(t)}{_where(t.source_ref)}" for t in deviations)
        reasons += lookup_problems
        reasons.append(
            f"Tolerance {shown} has no tolerance grade or fit code, so IT{DEFAULT_IT} is used. "
            "Check it."
        )
        return DEFAULT_IT, reasons
    reasons += derived_reasons + lookup_problems
    reasons += [
        f"Tolerance {_tolerance_text(t)}{_where(t.source_ref)} is not on the feature's diameter "
        "or width, so it is not used for the tolerance grade. Check it."
        for t, why in not_derived
        if not why
    ]
    return min(derived), reasons


_SIZE_PARAMS = ("diameter", "width")  # sizes a +/- or limits tolerance gives an IT grade for
_SAME_SIZE_MM = 0.0005


def _derived_grade(feature: Feature, t: FeatureTolerance) -> tuple[int | None, str | None]:
    """IT grade of a +/- or limits tolerance on the feature's diameter or width (ISO 286-1).
    (grade, reason) when derived; (None, problem) when the table gives no grade; (None, None)
    when the tolerance is not one to derive from (a thread, not on a size, a limit missing)."""
    if has_thread(feature.type) or t.nominal_mm is None:
        return None, None
    size = next(
        (
            (name, value)
            for name in _SIZE_PARAMS
            if (value := getattr(feature.params, name)) is not None
            and abs(value - t.nominal_mm) <= _SAME_SIZE_MM
        ),
        None,
    )
    if size is None or t.upper_mm is None or t.lower_mm is None:
        return None, None
    name, value = size
    # +/-: signed deviations; limits: the two sizes. Inch limits were converted to mm at
    # generation (exact for limits given to 0.001"); the drawing's rounded mm text is not read.
    band = round(t.upper_mm - t.lower_mm, 6)
    found = iso286.grade_from_band(value, band)
    if found.grade is None:
        return None, found.problem
    a, b = found.size_range
    g = found.grade
    upper = (
        f" and less than IT{g + 1} ({found.next_width_um / 1000:g} mm)"
        if found.next_width_um is not None
        else ", the loosest grade,"
    )
    shown = "Ø" if name == "diameter" else "width "
    return g, (
        f"Tolerance grade IT{g} was worked out from the tolerance {_tolerance_text(t)} on "
        f"{shown}{value:g}{_where(t.source_ref)}. Check that IT{g} is right. The band is "
        f"{band:g} mm: at least IT{g} ({found.width_um / 1000:g} mm){upper} in ISO 286-1 "
        f"for sizes {a:g}–{b:g} mm."
    )


def required_ra(feature: Feature) -> tuple[float | None, list[str]]:
    """The smallest required Ra (µm), or None when nothing is required."""
    reasons: list[str] = []
    sources: list[tuple[float, str]] = []
    if feature.params.ra is not None:
        sources.append((feature.params.ra, f"part model Ra {_num(feature.params.ra)}"))
    if feature.params.floor_ra is not None:
        sources.append(
            (feature.params.floor_ra, f"part model floor Ra {_num(feature.params.floor_ra)}")
        )
    for s in feature.surface_finishes:
        if s.parameter == "Ra" and s.value is not None:
            sources.append((s.value, f"drawing Ra {_num(s.value)}{_where(s.source_ref)}"))
        elif s.value is not None or s.text:
            shown = s.text or f"{s.parameter} {_num(s.value)}"
            reasons.append(
                f"Surface finish {shown}{_where(s.source_ref)} is not an Ra value, and the "
                "methods read Ra only. Check the finish."
            )
    if not sources:
        return None, reasons
    ra = min(v for v, _ in sources)
    if len({round(v, 6) for v, _ in sources}) > 1:
        reasons.append(
            "The surface finish is given more than once and the values differ "
            f"({', '.join(s for _, s in sources)}). The smallest, Ra {_num(ra)} µm, is used. "
            "Check it."
        )
    return ra, reasons


@dataclass(frozen=True)
class FeatureInputs:
    facts: Facts
    shown: RuleInputs
    reasons: list[str]
    thread: MetricThread | None = None  # the matched metric_threads row


def feature_inputs(
    feature: Feature, threads: tuple[MetricThread, ...], material: MaterialGroup | None
) -> FeatureInputs:
    p = feature.params
    reasons: list[str] = []
    thread_shown: ThreadInputs | None = None
    thread: MetricThread | None = None
    if has_thread(feature.type):
        written = p.thread_designation or ""
        thread = match_thread(written, threads) if written else None
        thread_shown = ThreadInputs(
            written=written,
            matched=thread.designation if thread else None,
            nominal_d_mm=thread.nominal_d_mm if thread else None,
            pitch_mm=thread.pitch_mm if thread else None,
            series=thread.series if thread else None,
        )
        D = thread.nominal_d_mm if thread else None
        D_name = "thread size"
    else:
        D = p.diameter if p.diameter is not None else p.width
        D_name = "diameter"
    it, it_reasons = it_grade(feature)
    ra, ra_reasons = required_ra(feature)
    reasons += it_reasons + ra_reasons
    facts = Facts(
        D=D,
        D_name=D_name,
        depth=p.depth,
        it_grade=it,
        ra=ra,
        through=p.through,
        width=p.width,
        flatness=p.flatness,
        pitch=thread.pitch_mm if thread else None,
        series=thread.series if thread else None,
        iso_group=material.iso_group if material else None,
        hardness_hrc=material.hardness_hrc_typ if material else None,
    )
    shown = RuleInputs(
        D=D,
        depth_ratio=facts.depth_ratio,
        it_grade=it,
        ra=ra,
        through=p.through,
        width=p.width,
        flatness=p.flatness,
        thread=thread_shown,
    )
    return FeatureInputs(facts=facts, shown=shown, reasons=reasons, thread=thread)
