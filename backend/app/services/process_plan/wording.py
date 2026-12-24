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
- (24 Dec 2026) A fact that kept methods out says what is planned without it and what would
  change once it is known, from the tooling data only (`if_known`): the steps of the method
  used that the methods kept out would change, and for each of those methods its condition
  on the fact and the change to the steps. A method with the same steps as the one used is
  not named. A method used though the fact is not known says what it assumes. One case: one
  sentence. More: a line for the plan, then one line per case ("Deeper than 33 mm: ..."),
  depths in mm when the diameter is known; cases on one measure lowest first, each capped
  where a method before it takes over ("up to 79.2 mm"); other cases in the method order,
  "Otherwise, ..." unless they cannot overlap. Plans saved before keep the lists of methods.
"""

import re
from collections.abc import Iterable, Sequence
from difflib import SequenceMatcher
from typing import Self

from app.schemas.part_model import OPTIONAL_PARAMS, REQUIRED_PARAMS
from app.schemas.process_plan import NoteHint, PlannedOperation, PlanStep, ReviewFinding
from app.services.process_plan.labels import SHORT_NAMES
from app.services.process_plan.rulebook import Rule, RuleBook, RuleStep, Skipped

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


# Notes about which tool to choose: not shown once a tool is chosen for the step (24 Dec 2026).
# The saved note is the plain one, or the tooling data's for a plan saved before the wording.
_CHOOSE = "HSS or carbide; choose by material suitability and stock"
TOOL_CHOICE_NOTES = frozenset({_CHOOSE, NOTES[_CHOOSE][0]})
# a catalogue name's hole-type remark, left out of the short name ("(blind holes)")
HOLE_REMARK = r"\s*\((?:blind|through) holes?\)"


def shown_note(step: PlanStep) -> str | None:
    """The step's note as shown (screen and PDF; the saved note is kept as it is)."""
    if step.tool is not None and step.note in TOOL_CHOICE_NOTES:
        return None
    return step.note


def short_tool_name(name: str) -> str:
    """A tool's catalogue name (tools.name) without its hole-type remark."""
    return re.sub(HOLE_REMARK, "", name).strip()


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


def fact_parts(fact: str, feature_type: str, thread_written: str | None = None) -> tuple[str, str]:
    """(what is not known, what to do) for a missing fact of one feature."""
    n = noun(feature_type)
    if fact == "thread size":
        if thread_written:
            return (
                (
                    f"Thread {thread_written} is not in the metric thread table and was not read as "
                    "an inch thread, so its size is not known"
                ),
                "Choose the sizes and tools by hand.",
            )
        return "The thread size is not known", "Check the drawing."
    if fact == "diameter":
        return f"{cap(n)} {_size_word(feature_type)} is not known", "Check the drawing."
    if fact in ("depth", "width"):
        return f"{cap(n)} {fact} is not known", "Check the drawing."
    if fact == "through or blind":
        return f"Whether the {n} is through or blind is not known", "Check the drawing."
    if fact in ("material group", "material hardness"):
        return f"The {fact} is not known", "Check the material."
    return f"The {fact} is not known", "Check the drawing."


def fact_text(fact: str, feature_type: str, thread_written: str | None = None) -> str:
    """The sentence for a missing fact of one feature, the same wherever it is found."""
    head, tail = fact_parts(fact, feature_type, thread_written)
    return f"{head}. {tail}"


# ── what is planned without a fact, and what would change once it is known ───
# Tool types whose name (tool_types.name) does not read inside a sentence ("Machine tap,
# spiral flute"): the same words in sentence order. Any other: its name as it is.
TOOL_TYPE_WORDS: dict[str, str] = {
    "TAP_SPIRAL_FLUTE": "spiral-flute tap",
    "TAP_SPIRAL_POINT": "spiral-point tap",  # "(gun nose)": the same tap
    "TAP_STRAIGHT_FLUTE": "straight-flute tap",
    "END_MILL_SQUARE": "square end mill",
    "END_MILL_BALL": "ball-nose end mill",
    "TURN_INSERT_CBN": "CBN-tipped turning insert",
    "TURN_INSERT_NEG": "negative turning insert (double-sided)",
    "TURN_INSERT_POS": "positive turning insert (screw-clamped)",
}


def tool_words(book: RuleBook, tool_type: str) -> str:
    return with_article(TOOL_TYPE_WORDS.get(tool_type) or book.type_name(tool_type))


def _op(book: RuleBook, step: RuleStep) -> str:
    op = book.operation_types[step.operation]
    return lower(op.name) + (" (normally outsourced)" if op.outsourced_by_default else "")


def _step(book: RuleBook, step: RuleStep) -> str:
    """A step another rule adds or uses instead: its operation and its tool type."""
    if step.preferred_tool_type is None:
        return _op(book, step)
    return f"{_op(book, step)} with {tool_words(book, step.preferred_tool_type)}"


def _g(x: float) -> str:
    return f"{x:g}"


def _over(v: float) -> str | None:
    """'12' for 12.01: the data's way of writing 'more than 12'."""
    return _g(round(v - 0.01, 2)) if round(v * 100) % 100 == 1 else None


def _under(v: float) -> str | None:
    """'13' for 12.99: the data's way of writing 'less than 13'."""
    return _g(round(v + 0.01, 2)) if round(v * 100) % 100 == 99 else None


def _groups(book: RuleBook, groups: Sequence[str]) -> str:
    named = [
        f"{g} ({lower(book.iso_group_names[g])})" if g in book.iso_group_names else g
        for g in groups
    ]
    return ("group " if len(named) == 1 else "groups ") + " or ".join(named)


def condition_text(book: RuleBook, key: str, v, n: str, d: float | None = None) -> str:
    """One condition of a rule in plain words; n: the feature's noun ("tapped hole"); d: its
    diameter, for depths in mm."""
    if key == "through":
        return f"the {n} is {'through' if v else 'blind'}"
    if key == "depth_ratio_min":
        over = _over(v)
        if d:
            return (
                f"the {n} is deeper than {_depth(float(over), d)}"
                if over
                else f"the {n} is at least {_depth(v, d)} deep"
            )
        return (
            f"the {n} is deeper than {over} × its diameter"
            if over
            else f"the {n} is at least {_g(v)} × its diameter deep"
        )
    if key == "depth_ratio_max":
        if d:
            return f"the {n} is at most {_depth(v, d)} deep"
        return f"the {n} is at most {_g(v)} × its diameter deep"
    if key == "dia_min":
        over = _over(v)
        return f"its diameter is over Ø{over}" if over else f"its diameter is Ø{_g(v)} or more"
    if key == "dia_max":
        under = _under(v)
        return f"its diameter is under Ø{under}" if under else f"its diameter is Ø{_g(v)} or less"
    if key == "iso_groups":
        return f"the material is in {_groups(book, v)}"
    if key == "iso_groups_not":
        return f"the material is not in {_groups(book, v)}"
    if key == "hardness_hrc_min":
        return f"the material is {_g(v)} HRC or harder"
    if key == "width_min":
        return f"its width is {_g(v)} mm or more"
    if key == "width_max":
        return f"its width is {_g(v)} mm or less"
    if key == "thread_series":
        return f"the thread is in the {v} series"
    if key == "pitch_min":
        return f"its pitch is {_g(v)} mm or more"
    if key == "pitch_max":
        return f"its pitch is {_g(v)} mm or less"
    return f"{key} is {v}"


def _conditions(book: RuleBook, conditions: dict, n: str, d: float | None = None) -> str:
    conditions = dict(conditions)
    words = []
    if "dia_min" in conditions and "dia_max" in conditions:  # a range: one phrase
        low = condition_text(book, "dia_min", conditions.pop("dia_min"), n)
        high = condition_text(book, "dia_max", conditions.pop("dia_max"), n)
        words.append(f"{low} and {high.removeprefix('its diameter is ')}")
    words += [condition_text(book, k, v, n, d) for k, v in sorted(conditions.items())]
    return " and ".join(words)


def _any_of(book: RuleBook, conds: list[dict], n: str, d: float | None = None) -> str:
    """Rules with the same change: their conditions joined with "or" (material groups as
    one list)."""
    if len(conds) > 1 and all(list(c) == ["iso_groups"] for c in conds):
        groups = [g for c in conds for g in c["iso_groups"]]
        return condition_text(book, "iso_groups", list(dict.fromkeys(groups)), n)
    return " or ".join(_conditions(book, c, n, d) for c in conds)


def _changes(book: RuleBook, used: Sequence[RuleStep], other: Sequence[RuleStep]):
    """How another rule's steps differ from the used rule's: (clauses, planned), where a
    clause is (kind, its words, the used rule's words) and planned maps a used step's index
    to its words (an operation's words win over a tool type's). The used rule's steps are
    named by operation; the other rule's with their tool types."""
    clauses: list[tuple[str, str, str]] = []
    planned: dict[int, tuple[int, str]] = {}  # index -> (0 tool type / 1 operation, words)

    def plan(i: int, rank: int, words: str) -> None:
        if i not in planned or planned[i][0] < rank:
            planned[i] = (rank, words)

    ops = SequenceMatcher(
        a=[s.operation for s in used], b=[s.operation for s in other], autojunk=False
    )
    for tag, i1, i2, j1, j2 in ops.get_opcodes():
        if tag == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2), strict=True):
                u, o = used[i], other[j]
                if u.preferred_tool_type == o.preferred_tool_type:
                    continue
                if o.preferred_tool_type is None:
                    clauses.append(("any", _op(book, o), _op(book, u)))
                    plan(i, 1, _op(book, u))
                elif u.preferred_tool_type is None:
                    clauses.append(("for", tool_words(book, o.preferred_tool_type), _op(book, u)))
                    plan(i, 1, _op(book, u))
                else:
                    u_words = tool_words(book, u.preferred_tool_type)
                    clauses.append(("use", tool_words(book, o.preferred_tool_type), u_words))
                    plan(i, 0, u_words)
            continue
        u_words = joined(_op(book, used[i]) for i in range(i1, i2))
        o_words = joined(_step(book, other[j]) for j in range(j1, j2))
        for i in range(i1, i2):
            plan(i, 1, _op(book, used[i]))
        if tag == "replace":
            clauses.append(("use", o_words, u_words))
        elif tag == "insert":
            clauses.append(("add", o_words, ""))
        else:
            clauses.append(("leave", "", u_words))
    return clauses, {i: words for i, (_, words) in planned.items()}


def _clause(kind: str, words: str, used: str, short: bool) -> str:
    if kind == "use":
        return f"use {words} instead" if short else f"use {words} instead of {used}"
    if kind == "for":
        return f"use {words} for {used}"
    if kind == "any":
        return f"use any tool type for {words}"
    if kind == "add":
        return f"add {words}"
    return f"leave out {used}"


# A case of an item with more than one: its conditions in a few words ("Deeper than 33 mm").
_FAMILY = {
    "depth_ratio_min": "depth", "depth_ratio_max": "depth", "dia_min": "dia", "dia_max": "dia",
    "width_min": "width", "width_max": "width", "pitch_min": "pitch", "pitch_max": "pitch",
    "hardness_hrc_min": "hardness",
}  # fmt: skip
_DISJOINT = frozenset({"through", "iso_groups"})  # cases on these never overlap


def _depth(r: float, d: float | None) -> str:
    """A depth of r x D: in mm when the diameter is known."""
    return f"{_g(round(r * d, 2))} mm" if d else f"{_g(r)} × the diameter"


def _bound(key: str, v: float, d: float | None) -> str:
    """A lower bound written as the cap of the case below it ("79.2 mm", "Ø25")."""
    v = float(_over(v) or v)
    if key.startswith("depth_ratio"):
        return _depth(v, d)
    if key.startswith("dia"):
        return f"Ø{_g(v)}"
    if key.startswith("hardness"):
        return f"{_g(v)} HRC"
    return f"{_g(v)} mm"


def _label_part(book: RuleBook, key: str, v, n: str, d: float | None) -> str:
    if key == "through":
        return f"{'Through' if v else 'Blind'} {n}"
    if key == "depth_ratio_min":
        over = _over(v)
        return f"Deeper than {_depth(float(over), d)}" if over else f"{_depth(v, d)} deep or more"
    if key == "depth_ratio_max":
        return f"Up to {_depth(v, d)} deep"
    if key == "dia_min":
        over = _over(v)
        return f"Over Ø{over}" if over else f"Ø{_g(v)} or more"
    if key == "dia_max":
        under = _under(v)
        return f"Under Ø{under}" if under else f"Up to Ø{_g(v)}"
    if key == "iso_groups":
        return f"Material in {_groups(book, v)}"
    if key == "iso_groups_not":
        return f"Material not in {_groups(book, v)}"
    if key == "hardness_hrc_min":
        return f"{_g(v)} HRC or harder"
    if key in ("width_min", "pitch_min"):
        return f"{cap(key.removesuffix('_min'))} {_g(v)} mm or more"
    if key in ("width_max", "pitch_max"):
        return f"{cap(key.removesuffix('_max'))} up to {_g(v)} mm"
    if key == "thread_series":
        return f"{v} thread"
    return f"{key} {v}"


def _label(book: RuleBook, conditions: dict, n: str, d: float | None) -> str:
    parts = [_label_part(book, k, v, n, d) for k, v in sorted(conditions.items())]
    if "dia_min" in conditions and "dia_max" in conditions:  # a range: low bound first
        low = _label_part(book, "dia_min", conditions["dia_min"], n, d)
        high = _label_part(book, "dia_max", conditions["dia_max"], n, d)
        rest = [_label_part(book, k, v, n, d) for k, v in sorted(conditions.items())
                if k not in ("dia_min", "dia_max")]  # fmt: skip
        parts = [low, high, *rest]
    return parts[0] + "".join(f", {lower(p)}" for p in parts[1:])


def _case_label(book: RuleBook, conds: list[dict], n: str, d: float | None) -> str:
    if len(conds) > 1 and all(list(c) == ["iso_groups"] for c in conds):
        groups = [g for c in conds for g in c["iso_groups"]]
        return _label_part(book, "iso_groups", list(dict.fromkeys(groups)), n, d)
    return " or ".join(_label(book, c, n, d) if i == 0 else lower(_label(book, c, n, d))
                       for i, c in enumerate(conds))  # fmt: skip


def _low(conditions: dict) -> float:
    return next((v for k, v in conditions.items() if k.endswith("_min")), 0.0)


def _case_lines(book: RuleBook, cases: list, n: str, d: float | None) -> list[str]:
    """One line per case. On one measure (depth, diameter...): lowest first, each capped
    where a case before it in the method order takes over. Otherwise: the method order,
    with "Otherwise" unless the cases cannot overlap (through / blind, material groups)."""
    keys = [k for conds, _, _ in cases for c in conds for k in c]
    families = {_FAMILY.get(k) for k in keys}
    one_measure = len(families) == 1 and None not in families
    one_measure = one_measure and all(len(conds) == 1 for conds, _, _ in cases)
    if one_measure:
        cases = sorted(cases, key=lambda c: _low(c[0][0]))
    lines = []
    for k, (conds, changes, rank) in enumerate(cases):
        label = _case_label(book, conds, n, d)
        if one_measure and k + 1 < len(cases):
            nxt_conds, _, nxt_rank = cases[k + 1]
            nxt = next(((key, v) for key, v in nxt_conds[0].items() if key.endswith("_min")), None)
            has_max = any(key.endswith("_max") for key in conds[0])
            if nxt and nxt_rank < rank and not has_max:
                label += f", up to {_bound(nxt[0], nxt[1], d)}"
        if not one_measure and k > 0 and not set(keys) <= _DISJOINT:
            label = f"Otherwise, {lower(label)}"
        lines.append(f"{label}: {changes}.")
    return lines


def if_known(
    book: RuleBook,
    used: Rule | None,
    skipped: Sequence[Skipped],
    feature_type: str,
    head: str,
    tail: str,
    d: float | None = None,
) -> str | None:
    """The review text for a missing fact: head (what is not known), what is planned without
    it, what would change once it is known (from the rules' steps), and tail (what to do).
    One case: one sentence before tail. More: a line for the plan, then a line per case.
    d: the feature's diameter (depths in mm). None: no rule is used (the methods are listed)."""
    if used is None:
        return None
    n = noun(feature_type)
    used_steps = book.steps_for(used.rule_id)
    planned: dict[int, str] = {}
    cases: list[tuple[list[dict], list[tuple[str, str, str]], int]] = []
    seen: list[dict] = []
    for rank, s in enumerate(skipped):
        # held: the rule used; the same conditions as a rule before it: never reached
        if s.held or s.conditions in seen:
            continue
        seen.append(s.conditions)
        clauses, words = _changes(book, used_steps, book.steps_for(s.rule.rule_id))
        if not clauses:
            continue
        same = next((c for c in cases if c[1] == clauses), None)
        if same:  # the same change: one case, its conditions joined with "or"
            same[0].append(s.conditions)
        else:
            cases.append(([s.conditions], clauses, rank))
        for i, w in words.items():
            if i not in planned or len(w) > len(planned[i]):
                planned[i] = w
    assumed = [
        _conditions(book, s.conditions, n, d)
        for s in skipped
        if s.held and s.rule.rule_id == used.rule_id
    ]
    so = " and " if " so " in head else ", so "
    first = head
    if planned:
        names = [planned[i] for i in sorted(planned)]
        first += f"{so}{joined(names)} {'is' if len(names) == 1 else 'are'} planned"
        if assumed:
            first += f", assuming {joined(assumed)}"
    elif assumed:
        first += f"{so}the plan assumes {joined(assumed)}"
    first += "."
    planned_words = joined(planned[i] for i in sorted(planned))

    def changes(clauses) -> str:
        short = len(clauses) == 1 and clauses[0][2] == planned_words
        return joined(_clause(kind, w, u, short) for kind, w, u in clauses)

    if len(cases) > 1:
        lines = _case_lines(book, [(c, changes(cl), r) for c, cl, r in cases], n, d)
        return "\n".join([f"{first} {tail}", *lines])
    if cases:
        conds, clauses, _ = cases[0]
        return f"{first} If {_any_of(book, conds, n, d)}, {changes(clauses)}. {tail}"
    if not assumed:
        return f"{first} Knowing it would not change the method's steps. {tail}"
    return f"{first} {tail}"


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
        g["known"] = g.get("known") or f.if_known is not None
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
        if g.get("known"):  # the text says what is planned and what would change
            g["not_used"] = g["used"] = []
        if g["not_used"]:
            many = "Methods" if len(g["not_used"]) > 1 else "Method"
            parts.append(f"{many} not used because of this: {_quoted(g['not_used'])}.")
        if g["used"]:
            many = "Methods" if len(g["used"]) > 1 else "Method"
            parts.append(f"{many} used anyway: {_quoted(g['used'])}.")
        for effect, names in g["effects"].items():
            parts.append(f"{effect or 'For'}: {joined(names)}.")
        first, *lines = parts[0].split("\n")  # an item with cases: one line each, kept last
        out.append("\n".join([" ".join([first, *parts[1:]]), *lines]))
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
