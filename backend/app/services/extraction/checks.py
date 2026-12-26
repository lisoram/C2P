"""
Code checks on a Gemini extraction (rules_version "6").

Gemini only reads and sorts; this module decides priority and what is missing.
Source of truth: docs/modules/EXTRACTION_DESIGN.md (priority table + 19 checks).
These checks are pure code: nothing here calls Gemini. The optional GD&T re-check
(recheck.py, on by default since rules v5) adds its own flags to the result in service.py.

Input: the stored raw_json dict (ExtractionResult.to_storage()).
Output (stored in extractions.checks_json):
    {"rules_version": "6", "priorities": {id: "P1"|"P2"|"P3"},
     "flags": [{code, priority, item_id, message}], "excluded_items": [id, ...]}
Pure functions, no I/O: same input -> same output.

v2 (30 Nov 2026): + TOLERANCE_UNLINKED; a grade that is only a family word
("STEEL") counts as MATERIAL_GRADE_MISSING.
v3 (1-2 Dec 2026): + GDT_FORM_WITH_DATUM (15), TEXT_CORRUPTED (16),
GDT_DUPLICATE_FRAME (17); results may also carry the GDT_* re-check
flags and the checks_json["gdt_recheck"] block (added in service.py, see recheck.py).
v4 (24 Dec 2026): + VALUE_NOT_IN_TEXT (18), VALUE_OUTSIDE_TOLERANCE (19).
v5 (25 Dec 2026, Module 2.5 Phase B), warnings: + COUNTERBORE_TYPE_SUSPECT (20),
COUNTERBORE_INCOMPLETE (21), COUNT_MISMATCH (22), SURFACE_FINISH_UNLINKED (23).
v6 (26 Dec 2026, Module 2.5 Phase C), warnings: + SPAN_REF_UNKNOWN (24), SPAN_ORDER (25) on
what a dimension spans (span_from / span_to, typed by the reviewer in verification - they are
not in Gemini's schema; see parse_span_end).
"""

import re
from decimal import Decimal
from fractions import Fraction
from typing import Any

from app.core.units import MM_PER_INCH, N_GRADE_RA_UM, RA_SERIES_UIN_TO_UM, UM_PER_UIN

RULES_VERSION = "6"

# Grade values that only name a material family (compared after normalising case/spaces)
FAMILY_ONLY_GRADES = {
    "STEEL", "ALUMINIUM", "ALUMINUM", "BRASS", "BRONZE", "COPPER", "CAST IRON",
    "TITANIUM", "PLASTIC",
}

# ── Tolerance written inside a dimension's raw_text (TOLERANCE_UNLINKED) ─────
_NUM = r"(?:\d+(?:\.\d+)?|\.\d+)"
# Limits "20.02-19.98", "Ø2.90-2.92"; not US fractions like "2-7/8"
_LIMITS = re.compile(rf"(?<![\d./]){_NUM}\s*[-–]\s*{_NUM}(?![\d./])")
_PLUS_MINUS = re.compile(r"±|\+\s*/\s*-|%%[pP]")
# "+0.02/-0.01", "+.002 -.001"
_PLUS_THEN_MINUS = re.compile(rf"\+\s*{_NUM}\s*/?\s*[-−]\s*{_NUM}")
# ISO 286 fit code right after a number: "Ø20 H7", "Ø140 n6", "8 js6". Letters I, L, O, Q, W
# are not fit letters; x/X is left out so a chamfer "1x45°" never matches.
_FIT = re.compile(r"\d\s*(?:JS|ZA|ZB|ZC|js|za|zb|zc|[A-HJKMNP-VYZ]|[a-hjkmnp-vyz])\d{1,2}\b")


def has_tolerance_text(raw_text: str) -> bool:
    return any(p.search(raw_text) for p in (_LIMITS, _PLUS_MINUS, _PLUS_THEN_MINUS, _FIT))


def _is_family_only(grade: str) -> bool:
    return " ".join(re.sub(r"[^A-Za-z ]", " ", grade).upper().split()) in FAMILY_ONLY_GRADES

# Form tolerances control a feature's own shape: they never reference a datum.
FORM_SYMBOLS = {"flatness", "straightness", "circularity", "cylindricity"}
# Control characters never belong in drawing text (tab / newline / return are fine).
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
P1_DIM_TYPES = {"diameter", "length", "depth", "other"}
P2_DIM_TYPES = {"chamfer", "radius", "angle", "location"}
HARDENABLE_FAMILIES = {"steel", "tool_steel"}
P1_CHECK_CATEGORIES = (
    "material", "heat_treatment", "manufacturing_notes", "features",
    "dimensions", "tolerances", "gdt", "threads",
)

# ── Thread regex (guards the "M10 lost its 10" bug) ──────────────────────────
_METRIC = re.compile(r"\bM\s*(\d+(?:\.\d+)?)", re.IGNORECASE)
# Inch sizes: "2-7/8" (US mixed number, hyphen), "1 1/2", "1/4", "10" / "0.25"
_SIZE = r"(\d+-\d+/\d+|\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)"
# "1/4-20 UNC", "2-7/8-12 UN-2B", "1 1/2-6 UNC", "0.25-20 UNF"
_UNIFIED = re.compile(_SIZE + r"\s*-\s*\d+\s*UN", re.IGNORECASE)
# "G1/4", "Rp 1/2", "R1", "G 1 1/2"
_PIPE_PREFIX = re.compile(r"\b(?:G|Rp|Rc|R)\s*" + _SIZE + r"\b")
# "1/4 NPT", "1-1/2 NPT", "1/2-14 NPT"
_PIPE_NPT = re.compile(_SIZE + r"\s*-?\s*(?:\d+\s*)?NPT", re.IGNORECASE)


def _to_number(text: str) -> float:
    """'1/4' -> 0.25, '1 1/2' -> 1.5, '2-7/8' -> 2.875, '10' -> 10.0"""
    total = Fraction(0)
    for part in text.replace("-", " ").split():
        total += Fraction(part)
    return float(total)


def parse_thread_nominal(raw_text: str, standard: str | None = None) -> float | None:
    """Nominal size number as written, parsed from raw_text. None if not recognised."""
    patterns = {
        "metric": [_METRIC],
        "unified": [_UNIFIED],
        "pipe": [_PIPE_PREFIX, _PIPE_NPT],
    }.get(standard or "", [_METRIC, _UNIFIED, _PIPE_PREFIX, _PIPE_NPT])
    for pattern in patterns:
        m = pattern.search(raw_text)
        if m:
            try:
                return _to_number(m.group(1))
            except (ValueError, ZeroDivisionError):
                return None
    return None


# ── A value against its own text (VALUE_NOT_IN_TEXT, VALUE_OUTSIDE_TOLERANCE) ──
# Every way a number can be written: "2-7/8" and "1 1/2" (mixed), "3/8", ".38", "0,5", "2.766"
_TEXT_MIXED = re.compile(r"(?<![\d./])(\d+)(?:-|\s+)(\d+)/(\d+)(?![\d/])")
_TEXT_FRACTION = re.compile(r"(?<![\d./])(\d+)/(\d+)(?![\d/])")
_TEXT_DECIMAL = re.compile(r"\d+(?:[.,]\d+)?|[.,]\d+")
_TEXT_N_GRADE = re.compile(r"(?<![A-Za-z])N\s*(\d{1,2})(?!\d)")
_SAME = 1e-9
# A rounded converted / fraction value is at most this share off (76 for 3 in = 76.2: 0.26%)
ROUNDING_SHARE = 0.005
UM_TO_UIN = {um: uin for uin, um in RA_SERIES_UIN_TO_UM.items()}


def _fractions(text: str) -> list[float]:
    """The fractions "3/8" and mixed numbers "2-7/8" / "1 1/2" written in a text."""
    found = [int(m.group(1)) / int(m.group(2))
             for m in _TEXT_FRACTION.finditer(text) if int(m.group(2))]
    found += [int(m.group(1)) + int(m.group(2)) / int(m.group(3))
              for m in _TEXT_MIXED.finditer(text) if int(m.group(3))]
    return found


def text_numbers(text: str) -> list[float]:
    """Every number written in a text, in every reading: decimals (also ".38" and "0,5"),
    fractions "3/8" and mixed numbers "2-7/8" / "1 1/2" (plus their parts, since "2X 3/8" or
    a limit "2.766-2.770" also reads that way). Generous on purpose: a value in this list is
    accepted, so a reading too many can only hide a flag, never raise a false one."""
    found: list[float] = []
    for m in _TEXT_DECIMAL.finditer(text):
        token = m.group(0)
        found.append(float(token.replace(",", ".")))
        if "," in token:  # "1,000" may also be a thousands separator
            found.extend(float(part) for part in token.split(",") if part)
    return found + _fractions(text)


def _half_step(value: float) -> float:
    """Half of the last written decimal place of a value: 70.26 -> 0.005, 3.0 -> 0.5."""
    exponent = Decimal(repr(float(value))).normalize().as_tuple().exponent
    return 0.5 * 10.0 ** min(int(exponent), 0) if isinstance(exponent, int) else 0.0


def _same(value: float, target: float) -> bool:
    return abs(abs(value) - abs(target)) <= _SAME * max(1.0, abs(target))


def _rounds_to(value: float, target: float) -> bool:
    """`value` is `target` rounded (a converted or fraction value is rounded: 2.766 in =
    70.2564 mm stored as 70.26): within half the last decimal `value` is written with, and
    never more than ROUNDING_SHARE of `target` - a float does not keep how many decimals were
    written, so 3.0 alone would allow ±0.5 (and match 2.77)."""
    slack = min(_half_step(value), ROUNDING_SHARE * abs(target))
    return abs(abs(value) - abs(target)) <= slack + _SAME * max(1.0, abs(target))


def length_matches(value: float, text: str) -> bool:
    """A length (or a GD&T tolerance value) matches its text: as written; a fraction or mixed
    number, rounded (3/8 -> 0.375, 1/3 -> 0.333); or converted inch <-> mm (x / ÷ 25.4) and
    rounded. A decimal as written is never rounded: 3.0 does not match "2.766"."""
    if any(_same(value, n) for n in text_numbers(text)):
        return True
    if any(_rounds_to(value, n) for n in _fractions(text)):
        return True
    return any(_rounds_to(value, n * MM_PER_INCH) or _rounds_to(value, n / MM_PER_INCH)
               for n in text_numbers(text))


def angle_matches(value: float, text: str) -> bool:
    return any(_same(value, n) for n in text_numbers(text))


def roughness_matches(value: float, text: str) -> bool:
    """A roughness value matches its text: as written; µin <-> µm (the standard Ra series,
    or x / ÷ 0.0254 rounded); or an ISO 1302 grade "N8" read as Ra 3.2 µm (or its µin)."""
    for n in text_numbers(text):
        if _same(value, n):
            return True
        if float(n).is_integer() and int(n) in RA_SERIES_UIN_TO_UM \
                and _same(value, RA_SERIES_UIN_TO_UM[int(n)]):
            return True
        if any(_same(n, um) and _same(value, uin) for um, uin in UM_TO_UIN.items()):
            return True
        if _rounds_to(value, n * UM_PER_UIN) or _rounds_to(value, n / UM_PER_UIN):
            return True
    for m in _TEXT_N_GRADE.finditer(text):
        um = N_GRADE_RA_UM.get(int(m.group(1)))
        if um is not None and (_same(value, um) or _same(value, UM_TO_UIN.get(um, -1.0))):
            return True
    return False


def _number(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def value_text_mismatches(data: dict, excluded: set[str]) -> list[tuple[dict, str, float]]:
    """(item, field, value) for every stored number its own raw_text does not show, as written
    or converted (check 18). Also used by Module 2.5 to clear a param taken from such a value."""
    found: list[tuple[dict, str, float]] = []

    def check(item: dict, field: str, matches) -> None:
        number = _number(item.get(field))
        text = str(item.get("raw_text") or "")
        if number is not None and text_numbers(text) and not matches(number, text):
            found.append((item, field, number))

    for d in data.get("dimensions", []):
        if d.get("id") in excluded:
            continue
        check(d, "value", angle_matches if d.get("unit") == "deg" else length_matches)
        check(d, "secondary_value", angle_matches)
    for s in data.get("surface_finish", []):
        check(s, "value", roughness_matches)
    for g in data.get("gdt", []):
        if g.get("kind") == "frame":
            check(g, "value", length_matches)
    return found


_WHAT = {"dimensions": "Dimension", "surface_finish": "Surface finish", "gdt": "GD&T frame"}


def value_not_in_text_flags(data: dict, excluded: set[str], priorities: dict) -> list[dict]:
    """
    Check 18, VALUE_NOT_IN_TEXT: a stored number that its own raw_text does not show, as
    written or converted (fractions, inch <-> mm, µin <-> µm, N grades). An edited value
    whose text was left as read (5.jpeg: d3 2.766 changed to 3.0) is caught here. Skipped
    when the text has no number at all. Nothing is edited: fix the value or the text.
    """
    section = {id(x): key for key in _WHAT for x in data.get(key, [])}
    return [
        _flag("VALUE_NOT_IN_TEXT",
              f"{_WHAT[section[id(item)]]} '{_label(item)}': {field} {number:g} is not in its "
              "text, as written or converted. Correct the value or the text.",
              item.get("id"), priorities.get(item.get("id"), "P1"))
        for item, field, number in value_text_mismatches(data, excluded)
    ]


def _deviation_like(upper: float, lower: float, value: float) -> bool:
    """Limits that are really deviations (+0.02 / -0.01): a limit at or below zero, or both
    far smaller than the size (the same rule as Module 2.5's TOLERANCE_TYPE_SUSPECT)."""
    return lower <= 0 or upper <= 0 or max(upper, lower) < 0.1 * abs(value)


def values_outside_tolerance(data: dict, excluded: set[str]) -> list[tuple[dict, dict]]:
    """
    (dimension, tolerance) for every dimension whose value lies outside the limits of the
    tolerance linked to it (tol_type limits; check 19). The value may be in the other unit
    (inch <-> mm, rounded). Deviation-like limits are skipped (Module 2.5 flags those).
    """
    dims = {d.get("id"): d for d in data.get("dimensions", []) if d.get("id") not in excluded}
    found: list[tuple[dict, dict]] = []
    for t in data.get("tolerances", []):
        d = dims.get(t.get("dimension_ref"))
        upper, lower = _number(t.get("upper")), _number(t.get("lower"))
        value = _number(d.get("value")) if d else None
        if t.get("tol_type") != "limits" or value is None or upper is None or lower is None:
            continue
        lo, hi = min(upper, lower), max(upper, lower)
        if _deviation_like(hi, lo, value):
            continue
        slack = _half_step(value)
        inside = any(lo * f - _SAME * hi <= value <= hi * f + _SAME * hi
                     or (f != 1 and lo * f - slack <= value <= hi * f + slack)
                     for f in (1, MM_PER_INCH, 1 / MM_PER_INCH))
        if not inside:
            found.append((d, t))
    return found


def tolerance_limits(t: dict) -> tuple[float, float]:
    return min(t["upper"], t["lower"]), max(t["upper"], t["lower"])


def value_outside_tolerance_flags(data: dict, excluded: set[str], priorities: dict) -> list[dict]:
    """Check 19, VALUE_OUTSIDE_TOLERANCE (values_outside_tolerance) as flags."""
    flags = []
    for d, t in values_outside_tolerance(data, excluded):
        lo, hi = tolerance_limits(t)
        flags.append(_flag("VALUE_OUTSIDE_TOLERANCE",
                           f"Dimension '{_label(d)}': value {d['value']:g} is outside its "
                           f"tolerance {t.get('id')} ({lo:g} to {hi:g}). Correct the value "
                           "or the tolerance.", d.get("id"), priorities.get(d.get("id"), "P1")))
    return flags

# ── Helpers ──────────────────────────────────────────────────────────────────
def _flag(code: str, message: str, item_id: str | None = None, priority: str = "P1") -> dict:
    return {"code": code, "priority": priority, "item_id": item_id, "message": message}


def _label(item: dict) -> str:
    return item.get("raw_text") or item.get("id") or "?"


def _datum_letters(entry: str) -> list[str]:
    """'A' -> ['A'];  'A-B' -> ['A', 'B'];  'B(M)' -> ['B']"""
    cleaned = re.sub(r"\([^)]*\)", "", entry.upper())
    return [tok for tok in re.split(r"[^A-Z]+", cleaned) if tok]


def form_with_datum_flag(g: dict, symbol: str | None) -> dict | None:
    """Check 15 for one frame, judged on `symbol` (the first-pass or the re-checked read)."""
    datums = [d for d in g.get("datums") or [] if str(d).strip()]
    if symbol not in FORM_SYMBOLS or not datums:
        return None
    return _flag("GDT_FORM_WITH_DATUM",
                 f"GD&T frame '{_label(g)}' is a form tolerance ({symbol}) but references "
                 f"datum(s) {', '.join(datums)}. Form tolerances take no datum: check the "
                 "drawing or the symbol.", g["id"])


def refresh_form_flags(checks_json: dict, data: dict, rechecked: dict[str, str]) -> None:
    """
    Redo check 15 once the GD&T re-check is in: a frame is judged on its re-checked symbol
    when there is one ("unknown" does not count), else on the first-pass symbol. So a
    misread that the re-check corrected raises no P1 false alarm, and a misread the
    other way (e.g. parallelism that is really flatness) is caught.
    """
    kept = [f for f in checks_json["flags"] if f["code"] != "GDT_FORM_WITH_DATUM"]
    for g in data.get("gdt", []):
        if g.get("kind") != "frame":
            continue
        again = rechecked.get(g["id"])
        flag = form_with_datum_flag(g, again if again not in (None, "unknown") else g.get("symbol"))
        if flag:
            kept.append(flag)
    checks_json["flags"] = kept


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from _strings(v)


def corrupted_text_flags(data: dict) -> list[dict]:
    """
    Check 16, TEXT_CORRUPTED: Gemini sometimes returns control characters where a symbol
    such as Ø, ± or µ belongs. Which symbol was lost can't be worked out from the code
    (it differs between runs), so nothing is guessed or edited: the item is flagged.
    """
    flags = []
    for key, items in data.items():
        if not isinstance(items, list):
            continue
        for item in items:
            bad = next((s for s in _strings(item) if _CONTROL.search(s)), None)
            if bad is None:
                continue
            shown = _CONTROL.sub("\ufffd", bad)
            flags.append(_flag("TEXT_CORRUPTED",
                               f"Text in {key} has unreadable characters where a symbol such "
                               f"as Ø or ± should be: '{shown}'. Check it on the drawing.",
                               item.get("id") if isinstance(item, dict) else None))
    return flags


def _frame_content(g: dict) -> tuple:
    return (g.get("symbol"), g.get("value"), g.get("diameter_zone"), g.get("modifier"),
            tuple(g.get("datums") or []))


def _boxes_overlap(a, b) -> bool:
    """True if two [ymin, xmin, ymax, xmax] boxes share some area. Unusable boxes: False."""
    if not (a and b and len(a) == 4 and len(b) == 4):
        return False
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def duplicate_frame_flags(gdt: list[dict]) -> list[dict]:
    """
    Check 17, GDT_DUPLICATE_FRAME: the same frame listed twice. Needs BOTH the same
    content and overlapping boxes: an identical callout repeated in another view is a
    real frame and must not be flagged. Nothing is removed.
    """
    frames = [g for g in gdt if g.get("kind") == "frame"]
    flags = []
    for i, g in enumerate(frames):
        first = next((o for o in frames[:i]
                      if _frame_content(o) == _frame_content(g)
                      and _boxes_overlap(o.get("box_2d"), g.get("box_2d"))), None)
        if first:
            flags.append(_flag("GDT_DUPLICATE_FRAME",
                               f"GD&T frame '{_label(g)}' ({g['id']}) looks like the same frame "
                               f"as {first['id']} listed twice: same content, overlapping "
                               "boxes. Check the drawing.", g["id"]))
    return flags


# ── Priorities ───────────────────────────────────────────────────────────────
# ── v5: counterbores, counts, unlinked finishes (warnings, P2) ───────────────
_CBORE_SIGN = re.compile(r"⌴|\bC'?BORE\b|\bCOUNTER[\s-]?BORE", re.IGNORECASE)
_SPOTFACE = re.compile(r"\bS'?FACE\b|\bSPOT[\s-]?FACE|\bSF\b", re.IGNORECASE)
# "2X ...", "3 X ...", "4X Ø6.6": a count at the start of a callout; "3 PLACES", "4 PL"
_COUNT_AT_START = re.compile(r"^\s*(\d+)\s*[xX×](?=\s|$|[Ø⌀∅⌴⌵])")
_COUNT_PLACES = re.compile(r"\b(\d+)\s*(?:PLACES|PLCS|PL)\b", re.IGNORECASE)


# A general tolerance table's row (".XX = ±.03", "X.X ±0.1", "ANGLE ±0.5°"), possibly several in
# one text, possibly after its unit ("IN."). Never a tolerance written on a dimension.
_TABLE_ROW = (r"(?:0?\.X+|X+\.X+|ANGLES?|ANGULAR)\s*[:=]?\s*±\s*(?:\d+(?:\.\d+)?|\.\d+)\s*°?"
              r"(?:\s*\d+\s*['′])?")
_GENERAL_TABLE = re.compile(rf"\s*(?:(?:IN(?:CH(?:ES)?)?|MM)\.?\s*:?\s*)?{_TABLE_ROW}"
                            rf"(?:[\s,;]+{_TABLE_ROW})*\s*", re.IGNORECASE)


def is_general_tolerance(t: dict) -> bool:
    """tol_type general, or (v5) a row of a general tolerance table that Gemini typed
    plus_minus / limits: linked to no dimension or feature, and its whole text is table rows."""
    if t.get("tol_type") == "general":
        return True
    if t.get("tol_type") not in ("plus_minus", "limits") or t.get("dimension_ref") \
            or t.get("feature_ref"):
        return False
    return bool(_GENERAL_TABLE.fullmatch(t.get("raw_text") or ""))


def written_count(raw_text: str) -> int | None:
    """The count a callout writes ("2X", "3 X", "3 PLACES"), or None."""
    m = _COUNT_AT_START.search(raw_text or "") or _COUNT_PLACES.search(raw_text or "")
    return int(m.group(1)) if m else None


def counterbore_flags(features: list[dict], dimensions: list[dict], excluded: set[str]) -> list[dict]:
    """Checks 20-22. A callout with a counterbore sign (⌴, CBORE, C'BORE, COUNTERBORE; not a
    spotface) typed as something else; a counterbore without its two diameters and a depth,
    or whose sizes don't say which part they size (hole_part); a count the callout writes
    that differs from the feature's count."""
    flags = []
    for f in features:
        if f.get("id") in excluded:
            continue
        text, label = f.get("raw_text") or "", _label(f)
        n = written_count(text)
        if n is not None and f.get("count") != n:
            flags.append(_flag("COUNT_MISMATCH", f"Feature '{label}' writes {n}X but its count is "
                               f"{f.get('count')}: check the count.", f.get("id"), "P2"))
        if _CBORE_SIGN.search(text) and not _SPOTFACE.search(text) \
                and f.get("feature_type") != "counterbore":
            flags.append(_flag("COUNTERBORE_TYPE_SUSPECT",
                               f"Feature '{label}' shows a counterbore but is typed "
                               f"{f.get('feature_type')}: if it is a counterbored hole, type it "
                               "counterbore.", f.get("id"), "P2"))
        if f.get("feature_type") != "counterbore":
            continue
        mine = [d for d in dimensions if d.get("feature_ref") == f.get("id")]
        sizes = [d for d in mine if d.get("dim_type") in ("diameter", "depth")]
        problems = []
        if sum(d.get("dim_type") == "diameter" for d in mine) < 2:
            problems.append("its counterbore and hole diameters are not both linked")
        if not any(d.get("dim_type") == "depth" for d in mine):
            problems.append("no depth is linked")
        if any(not d.get("hole_part") for d in sizes):
            problems.append("a linked diameter or depth does not say whether it sizes the "
                            "counterbore or the hole")
        for typ in ("diameter", "depth"):
            for part in ("counterbore", "hole"):
                if sum(d.get("dim_type") == typ and d.get("hole_part") == part for d in mine) > 1:
                    problems.append(f"two {typ}s are marked as the {part}'s")
        # a counterbore is wider and shallower than its hole (both depths from the surface)
        size = {(d.get("dim_type"), d.get("hole_part")): _in_mm(d) for d in mine}
        cd, hd = size.get(("diameter", "counterbore")), size.get(("diameter", "hole"))
        cdp, hdp = size.get(("depth", "counterbore")), size.get(("depth", "hole"))
        if cd is not None and hd is not None and cd <= hd:
            problems.append("the counterbore's diameter is not larger than the hole's: the two "
                            "diameters may be swapped")
        if cdp is not None and hdp is not None and cdp >= hdp:
            problems.append("the counterbore is not shallower than the hole: the two depths "
                            "may be swapped")
        if problems:
            flags.append(_flag("COUNTERBORE_INCOMPLETE",
                               f"Counterbore '{label}': " + "; ".join(problems) + ".",
                               f.get("id"), "P2"))
    return flags


def _in_mm(d: dict) -> float | None:
    v = _number(d.get("value"))
    if v is None:
        return None
    return v * float(MM_PER_INCH) if d.get("unit") == "inch" else v


def unlinked_finish_flags(finishes: list[dict]) -> list[dict]:
    """Check 23: a finish symbol on a surface not linked to a feature. A warning: it may be on
    a surface that is no feature (an end face), or the link was unclear."""
    return [
        _flag("SURFACE_FINISH_UNLINKED",
              f"Surface finish '{_label(s)}' is on a surface but not linked to a feature: link it "
              "if it belongs to one, or leave it unlinked (e.g. a face that is not a feature).",
              s.get("id"), "P2")
        for s in finishes if s.get("scope") == "surface" and not s.get("feature_ref")
    ]


# ── What a dimension spans (v6) ─────────────────────────────────────────────
# span_from / span_to name the two points a dimension along a turned part's axis runs
# between, as drawn: left_end, right_end, <feature id>:left, <feature id>:right; one point
# with several names is written joined by '=' ("f2:right=f3:left": where f2 ends, f3 starts).
# span_from is the end nearer the left. The reviewer types them in verification
# (VerifiedDimensionItem); Module 2.5 places turned features from them.
_SPAN_POINT = re.compile(r"^(?:(left_end|right_end)|([A-Za-z0-9_.-]+):(left|right))$", re.IGNORECASE)


def parse_span_end(text: Any) -> list[str] | None:
    """The point names of one span end, normalised ("left_end", "f3:left"), or None when
    the text is not in the form above."""
    if not isinstance(text, str) or not text.strip():
        return None
    names = []
    for part in text.split("="):
        m = _SPAN_POINT.match(part.strip())
        if not m:
            return None
        names.append(m.group(1).lower() if m.group(1) else f"{m.group(2)}:{m.group(3).lower()}")
    return list(dict.fromkeys(names))


def span_order_problem(start: list[str], stop: list[str]) -> str | None:
    """Why a parsed span cannot be right, or None: one point named as two different ends
    (left_end=right_end, f3:left=f3:right), both ends the same point, or the ends reversed
    (span_from must be the end nearer the left)."""
    for names in (start, stop):
        ends = set(names)
        if {"left_end", "right_end"} <= ends or any(
            n.endswith(":left") and n[:-5] + ":right" in ends for n in ends
        ):
            return f"'{'='.join(names)}' names both ends of the part or of one feature as one point"
    if set(start) & set(stop):
        return "both ends are the same point"
    if "right_end" in start or "left_end" in stop or any(
        n.endswith(":right") and n[:-6] + ":left" in stop for n in start
    ):
        return "the ends are reversed: span_from is the end nearer the left"
    return None


def span_flags(dimensions: list[dict], feature_ids: set[str]) -> list[dict]:
    """Checks 24-25 (warnings): a span end that is not in the form above, names a feature
    that does not exist, or has no other end (SPAN_REF_UNKNOWN); a span whose ends cannot be
    right (SPAN_ORDER). Module 2.5 does not use such a span."""
    flags = []
    for d in dimensions:
        given = [d.get("span_from"), d.get("span_to")]
        if not any(given):
            continue
        label = f"Dimension {d['id']} ('{d.get('raw_text', '')}')"
        if not all(given):
            flags.append(_flag("SPAN_REF_UNKNOWN", f"{label} gives only one end of what it spans: "
                               "give both span_from and span_to, or neither.", d["id"], "P2"))
            continue
        ends = [parse_span_end(g) for g in given]
        bad = [g for g, e in zip(given, ends, strict=True) if e is None]
        if bad:
            flags.append(_flag("SPAN_REF_UNKNOWN", f"{label}: span end '{bad[0]}' is not left_end, "
                               "right_end, <feature id>:left or <feature id>:right (several "
                               "joined by '=').", d["id"], "P2"))
            continue
        unknown = [n.split(":")[0] for e in ends for n in e
                   if ":" in n and n.split(":")[0] not in feature_ids]
        if unknown:
            flags.append(_flag("SPAN_REF_UNKNOWN", f"{label} spans to feature '{unknown[0]}', which "
                               "does not exist.", d["id"], "P2"))
            continue
        problem = span_order_problem(ends[0], ends[1])
        if problem:
            flags.append(_flag("SPAN_ORDER", f"{label}: what it spans cannot be right - {problem}.",
                               d["id"], "P2"))
    return flags


def assign_priorities(data: dict, excluded: set[str]) -> dict[str, str]:
    p: dict[str, str] = {}
    for item in data.get("features", []):
        p[item["id"]] = "P1"
    for item in data.get("dimensions", []):
        if item["id"] in excluded:
            continue
        p[item["id"]] = "P2" if item.get("dim_type") in P2_DIM_TYPES else "P1"
    for key in ("tolerances", "threads", "gdt", "material"):
        for item in data.get(key, []):
            p[item["id"]] = "P1"
    for item in data.get("notes", []):
        p[item["id"]] = "P1" if item.get("note_type") in ("manufacturing", "coating") else "P3"
    for item in data.get("surface_finish", []):
        p[item["id"]] = "P2"  # scope=surface (Group 1) and scope=general (Group 2) are both P2
    return p


# ── The 19 checks ────────────────────────────────────────────────────────────
def run_checks(data: dict[str, Any]) -> dict:
    flags: list[dict] = []

    material = data.get("material", [])
    dimensions = data.get("dimensions", [])
    tolerances = data.get("tolerances", [])
    gdt = data.get("gdt", [])
    threads = data.get("threads", [])
    metadata = data.get("metadata", [])
    p1_check = data.get("p1_check", {})

    # 10. DIMENSION_IN_TITLE_BLOCK (first: excluded dimensions don't count below)
    excluded = [d["id"] for d in dimensions if d.get("source") == "title_block"]
    for d in dimensions:
        if d["id"] in excluded:
            flags.append(_flag("DIMENSION_IN_TITLE_BLOCK",
                               f"'{_label(d)}' was read from the title block and is excluded "
                               "from dimensions.", d["id"]))
    excluded_set = set(excluded)
    active_dims = [d for d in dimensions if d["id"] not in excluded_set]

    # 1. MATERIAL_MISSING / 2. MATERIAL_GRADE_MISSING
    base = [m for m in material if m.get("item_kind") == "base_material"]
    if not base:
        flags.append(_flag("MATERIAL_MISSING", "No base material found on the drawing."))
    for m in base:
        grade = m.get("grade")
        if not grade:
            flags.append(_flag("MATERIAL_GRADE_MISSING",
                               f"Material '{_label(m)}' has no grade.", m["id"]))
        elif _is_family_only(grade):
            flags.append(_flag("MATERIAL_GRADE_MISSING",
                               f"Material '{_label(m)}' names only a family ('{grade}'), "
                               "not a grade.", m["id"]))

    # 3. DIMENSIONS_MISSING
    if not active_dims:
        flags.append(_flag("DIMENSIONS_MISSING", "No dimensions found on the drawing."))

    # 14. TOLERANCE_UNLINKED (v2): the dimension's own text shows a tolerance, but no
    # tolerance item points to it. Fires even when a general tolerance exists, because
    # the general tolerance would otherwise silently replace a tighter one.
    toleranced = {t.get("dimension_ref") for t in tolerances if t.get("dimension_ref")}
    unlinked: set[str] = set()
    for d in active_dims:
        if d["id"] not in toleranced and has_tolerance_text(d.get("raw_text", "")):
            unlinked.add(d["id"])
            flags.append(_flag("TOLERANCE_UNLINKED",
                               f"Dimension '{_label(d)}' shows a tolerance in its text, but no "
                               "tolerance item is linked to it.", d["id"]))

    # 4. TOLERANCE_MISSING (skipped for dimensions already flagged TOLERANCE_UNLINKED)
    has_general = any(is_general_tolerance(t) for t in tolerances)
    if not has_general:
        for d in active_dims:
            if (d.get("is_basic") or d.get("is_reference") or d["id"] in toleranced
                    or d["id"] in unlinked):
                continue
            flags.append(_flag("TOLERANCE_MISSING",
                               f"Dimension '{_label(d)}' has no tolerance and no general "
                               "tolerance is given.", d["id"]))

    # 5. HEAT_TREATMENT_UNCONFIRMED
    has_ht = any(m.get("item_kind") == "heat_treatment" for m in material)
    if not has_ht:
        for m in base:
            if m.get("family") in HARDENABLE_FAMILIES:
                flags.append(_flag("HEAT_TREATMENT_UNCONFIRMED",
                                   f"Material '{_label(m)}' can be hardened but no heat "
                                   "treatment is given. Is this part heat treated?", m["id"]))

    # 6. DATUM_REFERENCE_MISSING / 7. GDT_UNREADABLE
    datum_labels = {
        letter
        for g in gdt if g.get("kind") == "datum" and g.get("datum_label")
        for letter in _datum_letters(g["datum_label"])
    }
    for g in gdt:
        if g.get("kind") != "frame":
            continue
        missing = sorted({
            letter for entry in g.get("datums") or [] for letter in _datum_letters(entry)
            if letter not in datum_labels
        })
        if missing:
            flags.append(_flag("DATUM_REFERENCE_MISSING",
                               f"GD&T frame '{_label(g)}' refers to datum(s) "
                               f"{', '.join(missing)} that are not marked on the drawing.",
                               g["id"]))
        # 15. GDT_FORM_WITH_DATUM: a drawing error, or a misread symbol (e.g. parallelism
        # read as flatness). Either way a person must look.
        form_flag = form_with_datum_flag(g, g.get("symbol"))
        if form_flag:
            flags.append(form_flag)
        if g.get("symbol") in (None, "unknown") or g.get("value") is None:
            flags.append(_flag("GDT_UNREADABLE",
                               f"GD&T frame '{_label(g)}' has an unreadable symbol or value.",
                               g["id"]))

    # 8. THREAD_PITCH_ASSUMED / 9. THREAD_PARSE_MISMATCH
    for th in threads:
        if th.get("standard") == "metric" and th.get("pitch") is None:
            flags.append(_flag("THREAD_PITCH_ASSUMED",
                               f"Thread '{_label(th)}' has no pitch: coarse pitch assumed, "
                               "please confirm.", th["id"]))
        parsed = parse_thread_nominal(th.get("raw_text", ""), th.get("standard"))
        if parsed is not None and abs(parsed - float(th.get("nominal_diameter", 0))) > 1e-6:
            flags.append(_flag("THREAD_PARSE_MISMATCH",
                               f"Thread '{_label(th)}': extracted size "
                               f"{th.get('nominal_diameter')} but the text says {parsed:g}. "
                               f"Using {parsed:g}.", th["id"]))

    # 11. BROKEN_REFERENCE
    feature_ids = {f["id"] for f in data.get("features", [])}
    dimension_ids = {d["id"] for d in dimensions}
    for key in ("dimensions", "gdt", "threads", "surface_finish"):
        for item in data.get(key, []):
            ref = item.get("feature_ref")
            if ref and ref not in feature_ids:
                flags.append(_flag("BROKEN_REFERENCE",
                                   f"{item['id']} points to feature '{ref}', which does not "
                                   "exist.", item["id"]))
    for t in tolerances:
        ref = t.get("dimension_ref")
        if ref and ref not in dimension_ids:
            flags.append(_flag("BROKEN_REFERENCE",
                               f"{t['id']} points to dimension '{ref}', which does not exist.",
                               t["id"]))

    # 12. CATEGORY_UNREADABLE
    for category in P1_CHECK_CATEGORIES:
        if p1_check.get(category) == "unreadable":
            flags.append(_flag("CATEGORY_UNREADABLE",
                               f"{category} is on the drawing but could not be read."))

    # 13. UNITS_ASSUMED_MM
    if not any(m.get("key") == "units" for m in metadata):
        flags.append(_flag("UNITS_ASSUMED_MM", "No units stated on the drawing: assuming mm (ISO)."))

    # 16. TEXT_CORRUPTED
    flags.extend(corrupted_text_flags(data))

    # 17. GDT_DUPLICATE_FRAME
    flags.extend(duplicate_frame_flags(gdt))

    # 20-22. COUNTERBORE_TYPE_SUSPECT / COUNTERBORE_INCOMPLETE / COUNT_MISMATCH,
    # 23. SURFACE_FINISH_UNLINKED (v5, warnings)
    flags.extend(counterbore_flags(data.get("features", []), data.get("dimensions", []),
                                   excluded_set))
    flags.extend(unlinked_finish_flags(data.get("surface_finish", [])))

    # 24-25. SPAN_REF_UNKNOWN / SPAN_ORDER (v6, warnings)
    flags.extend(span_flags(dimensions, feature_ids))

    # 18. VALUE_NOT_IN_TEXT / 19. VALUE_OUTSIDE_TOLERANCE (v4)
    priorities = assign_priorities(data, excluded_set)
    flags.extend(value_not_in_text_flags(data, excluded_set, priorities))
    flags.extend(value_outside_tolerance_flags(data, excluded_set, priorities))

    return {
        "rules_version": RULES_VERSION,
        "priorities": priorities,
        "flags": flags,
        "excluded_items": excluded,
    }
