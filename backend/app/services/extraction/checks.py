"""
Code checks on a Gemini extraction (rules_version "3").

Gemini only reads and sorts; this module decides priority and what is missing.
Source of truth: docs/modules/EXTRACTION_DESIGN.md (priority table + 17 checks).
These checks are pure code: nothing here calls Gemini. The optional GD&T re-check
(recheck.py, off by default) adds its own flags to the result in service.py.

Input: the stored raw_json dict (ExtractionResult.to_storage()).
Output (stored in extractions.checks_json):
    {"rules_version": "3", "priorities": {id: "P1"|"P2"|"P3"},
     "flags": [{code, priority, item_id, message}], "excluded_items": [id, ...]}
Pure functions, no I/O: same input -> same output.

v2 (30 Nov 2026): + TOLERANCE_UNLINKED; a grade that is only a family word
("STEEL") counts as MATERIAL_GRADE_MISSING.
v3 (1-2 Dec 2026): + GDT_FORM_WITH_DATUM (15), TEXT_CORRUPTED (16),
GDT_DUPLICATE_FRAME (17); results may also carry the GDT_* re-check
flags and the checks_json["gdt_recheck"] block (added in service.py, see recheck.py).
"""

import re
from fractions import Fraction
from typing import Any

RULES_VERSION = "3"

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


# ── The 17 checks ────────────────────────────────────────────────────────────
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
    has_general = any(t.get("tol_type") == "general" for t in tolerances)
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

    return {
        "rules_version": RULES_VERSION,
        "priorities": assign_priorities(data, excluded_set),
        "flags": flags,
        "excluded_items": excluded,
    }
