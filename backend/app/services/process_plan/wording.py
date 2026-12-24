"""
Module 4: review texts and step notes in plain words (agreed 23 Dec 2026, W1 a, W2 a, W3 a).

- No rule codes, operation or tool-type codes, or table names in what a person reads; the codes
  stay in the plan data as fields.
- One review item per missing fact per feature: every rule the fact kept out (or let in), and
  every step it left without a size or a tool, are named in that one item. Nothing is dropped.
- The rule step notes of the tooling data (Module 3, unchanged) are shown through NOTES. Two
  notes are completed from the plan as it is (`hint`): the spot drill's ("skip when a solid
  carbide drill is used") and the countersink's ("can be done by spot drill").
- A drawing source ("tolerances[1]") is shown as "drawing tolerance 2" (counting from 1).
"""

import re
from collections.abc import Iterable, Sequence
from typing import Self

from app.schemas.part_model import OPTIONAL_PARAMS, REQUIRED_PARAMS
from app.schemas.process_plan import NoteHint, PlannedOperation, PlanStep, ReviewFinding
from app.services.process_plan.labels import SHORT_NAMES

# Module 3 rule_operations.note -> (plain note, hint). None: the hint says it all.
NOTES: dict[str, tuple[str | None, NoteHint | None]] = {
    "90° chamfer to thread major diameter; can be done by spot drill": (
        "90° chamfer to the thread's major diameter.",
        "countersink",
    ),
    "Alternative: end mill <= cbore dia, helical": (
        "Or use an end mill no larger than the counterbore diameter, on a helical path.",
        None,
    ),
    "Cutter dia ~1.3-1.6 x face width": (
        "Cutter diameter about 1.3 to 1.6 times the face width.",
        None,
    ),
    "D = slot width": ("Cutter diameter equals the slot width.", None),
    "Drill depth >= thread depth + 3 x pitch (+ drill point)": (
        "Drill at least the thread depth plus 3 pitches, plus the drill point.",
        None,
    ),
    "Finish pass 0.3-0.5 mm, wiper insert if available": (
        "Finish pass of 0.3 to 0.5 mm. Use a wiper insert if there is one.",
        None,
    ),
    "Flag for outsourcing / review": ("Outsource this step or have it reviewed.", None),
    "HSS or carbide; choose by material suitability and stock": (
        "HSS or carbide: choose by what suits the material and what is in stock.",
        None,
    ),
    "Leave 0.02-0.05 mm for honing": ("Leave 0.02 to 0.05 mm for honing.", None),
    "Leave 0.2-0.3 mm on dia for grinding": (
        "Leave 0.2 to 0.3 mm on the diameter for grinding.",
        None,
    ),
    "Long-reach reamer may be needed": ("A long-reach reamer may be needed.", None),
    "Or BORE_ROUGH with twin-cutter head": (
        "Or rough boring (milling) with a twin-cutter head.",
        None,
    ),
    "Or HELICAL_INTERPOLATE to minor dia": (
        "Or helical / circular interpolation to the minor diameter.",
        None,
    ),
    "Outsourced": ("Outsourced.", None),
    "Pilot 1.5-2xD deep": ("Pilot hole 1.5 to 2 times the hole diameter deep.", None),
    "Pilot hole 1.5-2xD deep, same diameter": (
        "Pilot hole of the same diameter, 1.5 to 2 times the hole diameter deep.",
        None,
    ),
    "Rough": ("Roughing pass.", None),
    "Rough-machine before heat treatment": ("Rough-machine before heat treatment.", None),
    "Skip above Ø40, interpolate from solid": (
        "Skip above Ø40: interpolate from solid instead.",
        None,
    ),
    "Skip if roughing already meets IT/Ra": (
        "Skip if roughing already meets the tolerance grade and surface finish.",
        None,
    ),
    "Skip if the stock is a tube": ("Skip if the stock is a tube.", None),
    "Skip when a solid carbide drill is used": (None, "spot_drill"),
    "Small nose radius / wiper, ap 0.2-0.5": (
        "Small nose radius or wiper insert; depth of cut 0.2 to 0.5 mm.",
        None,
    ),
    "Thread relief / undercut": ("Thread relief (undercut).", None),
    "Turn to major dia minus 0.1-0.2 mm": (
        "Turn to the major diameter minus 0.1 to 0.2 mm.",
        None,
    ),
    "Use HELICAL_INTERPOLATE above Ø40": (
        "Above Ø40, use helical / circular interpolation.",
        None,
    ),
    "V (35°) or D (55°) shape for undercuts": (
        "Use a V (35°) or D (55°) insert shape for undercuts.",
        None,
    ),
}

LIGHT_CUTS_NOTE = "A finishing insert (chipbreaker F) is used for roughing: take light cuts."

# effects of a missing fact on a step (the lead of "...: spot drilling and drilling.")
NO_SIZE = "No size, so no tool, for"
NO_TOOL = "No tool for"
NOT_CHECKED = "Tools not checked against the material for"

# tool types the tooling data names "Solid carbide ..." (tool_types.name)
SOLID_CARBIDE_DRILLS = frozenset({"DRILL_SOLID_CARBIDE", "DRILL_DEEP_HOLE", "DRILL_STEP_CHAMFER"})


class Missing(str):
    """A problem text that is a missing fact (merged into the feature's item for that fact)."""

    fact: str

    def __new__(cls, text: str, fact: str) -> Self:
        obj = super().__new__(cls, text)
        obj.fact = fact
        return obj


_SECTIONS = {"tolerances": "drawing tolerance", "surface_finish": "drawing finish"}
_REF = re.compile(r"^(?P<section>[a-z_]+)\[(?P<i>\d+)\]$")


def plain_note(note: str | None) -> tuple[str | None, NoteHint | None]:
    """A Module 3 step note in plain words; a note not in NOTES is shown as written."""
    if not note:
        return None, None
    return NOTES.get(note, (note, None))


def ref_text(ref: str | None) -> str | None:
    """'tolerances[1]' -> 'drawing tolerance 2'."""
    if not ref:
        return None
    m = _REF.match(ref)
    if not m:
        return ref
    name = _SECTIONS.get(m["section"], f"drawing {m['section'].replace('_', ' ')}")
    return f"{name} {int(m['i']) + 1}"


def in_brackets(ref: str | None) -> str:
    shown = ref_text(ref)
    return f" ({shown})" if shown else ""


def cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def lower(name: str) -> str:
    """An operation or tool-type name inside a sentence: 'Spot drilling' -> 'spot drilling';
    'OD rough turning' stays (an abbreviation)."""
    return name[:1].lower() + name[1:] if name[1:2].islower() else name


def with_article(name: str) -> str:
    """'Solid roughing end mill (chipbreaker)' -> 'a solid roughing end mill (chipbreaker)';
    a code (a plan saved before the wording) is shown as it is."""
    if "_" in name or name.isupper():
        return name
    word = lower(name)
    first = word.split(" ")[0]
    # "an" before a vowel, and before an abbreviation said with a vowel sound ("an NC ...")
    vowel = first[:1] in "aeiou" or (first.isupper() and first[:1] in "AEFHILMNORSX")
    return f"{'an' if vowel else 'a'} {word}"


def joined(names: Iterable[str]) -> str:
    items = list(dict.fromkeys(names))
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def noun(feature_type: str) -> str:
    return SHORT_NAMES.get(feature_type, "feature")


def _size_word(feature_type: str) -> str:
    params = REQUIRED_PARAMS.get(feature_type, ()) + OPTIONAL_PARAMS.get(feature_type, ())
    return "diameter" if "diameter" in params or "width" not in params else "width"


def fact_text(fact: str, feature_type: str, thread_written: str | None = None) -> str:
    """The sentence for a missing fact of one feature, the same wherever it is found."""
    n = noun(feature_type)
    if fact == "thread size":
        if thread_written:
            return (
                f"Thread {thread_written} is not in the metric thread table, so its size is not "
                "known. Choose the sizes and tools by hand."
            )
        return "The thread size is not known. Check the drawing."
    if fact == "diameter":
        return f"{cap(n)} {_size_word(feature_type)} is not known. Check the drawing."
    if fact in ("depth", "width"):
        return f"{cap(n)} {fact} is not known. Check the drawing."
    if fact == "through or blind":
        return f"Whether the {n} is through or blind is not known. Check the drawing."
    if fact in ("material group", "material hardness"):
        return f"The {fact} is not known. Check the material."
    if fact == "countersink diameter":
        return "The countersink diameter is not known. Check the drawing."
    return f"The {fact} is not known. Check the drawing."


def findings_of(fo) -> list[ReviewFinding]:
    """A feature's findings; a result built without them keeps its review reasons as texts."""
    if fo.findings is not None:
        return list(fo.findings)
    return [ReviewFinding(text=r) for r in fo.review_reasons]


def _quoted(descriptions: list[str]) -> str:
    return "; ".join(f"“{d}”" for d in descriptions)


def compose(
    findings: Sequence[ReviewFinding] | None,
    steps: Iterable[PlannedOperation | PlanStep],
) -> list[str]:
    """A feature's review texts: its own findings and its steps' (rule order), one text per
    fact (or per distinct text), naming every rule and step it touches."""
    groups: dict[str, dict] = {}

    def group(f: ReviewFinding) -> dict:
        key = f"fact:{f.fact}" if f.fact else f"text:{f.text}"
        return groups.setdefault(
            key, {"fact": f.fact, "text": f.text, "not_used": [], "used": [], "effects": {}}
        )

    for f in findings or []:
        g = group(f)
        g["not_used"] += [d for d in f.not_used if d not in g["not_used"]]
        g["used"] += [d for d in f.used if d not in g["used"]]
    for s in sorted(steps, key=lambda s: s.order_in_feature):
        for f in s.findings or []:
            g = group(f)
            g["effects"].setdefault(f.effect, []).append(lower(s.operation_name))
    out: list[str] = []
    for g in groups.values():
        text = g["text"]
        if not g["fact"] and None in g["effects"]:
            text = f"{cap(joined(g['effects'].pop(None)))}: {lower(text)}"
        parts = [text]
        if g["not_used"]:
            many = "Methods" if len(g["not_used"]) > 1 else "Method"
            parts.append(f"{many} not used because of this: {_quoted(g['not_used'])}.")
        if g["used"]:
            many = "Methods" if len(g["used"]) > 1 else "Method"
            parts.append(f"{many} used anyway: {_quoted(g['used'])}.")
        for effect, names in g["effects"].items():
            parts.append(f"{effect or 'For'}: {joined(names)}.")
        out.append(" ".join(parts))
    return out


# ── notes completed from the plan as it is ───────────────────────────────────
_SKIP_IF = (
    "Skip this spot drilling only if a solid carbide drill is used and it is not needed to "
    "chamfer the hole edge."
)


def spot_drill_hint(drill: PlanStep | None, deleted: bool) -> str:
    """The spot drill's note from this plan's drill for the same hole (the next drilling step
    of its rule)."""
    if drill is None:
        return f"This plan has no drilling step for this hole. {_SKIP_IF}"
    if deleted:
        return f"This hole's drilling step is deleted from the plan. {_SKIP_IF}"
    if drill.tool is None:
        return f"This hole's drill (step {drill.step_no}) has no tool yet. {_SKIP_IF}"
    code = drill.tool.tool_code
    if drill.tool.tool_type in SOLID_CARBIDE_DRILLS:
        return (
            f"This hole's drill (step {drill.step_no}, {code}) is solid carbide, so this spot "
            "drilling can be skipped, but only if it is not needed to chamfer the hole edge."
        )
    kind = lower(drill.tool.type_name or drill.tool.name)
    return (
        f"This hole's drill (step {drill.step_no}, {code}) is not solid carbide ({kind}), so do "
        "not skip this spot drilling."
    )


def countersink_hint(spot: PlanStep | None, deleted: bool) -> str:
    """The countersink's note from this plan's spot drilling step for the same hole."""
    if spot is None:
        return (
            "A spot drill could also do this chamfer, but this plan has no spot drilling step "
            "for this hole."
        )
    if deleted:
        return (
            "The spot drilling step for this hole is deleted from the plan, so the spot drill "
            "cannot do this chamfer."
        )
    return (
        f"The spot drill (step {spot.step_no}) can do this chamfer instead, but then step "
        f"{spot.step_no} must be kept."
    )
