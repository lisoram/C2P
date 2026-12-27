"""
Module 4, Phase F1: the constraints chat's answers, worked out by code (no AI model).

Agreed 25 Dec 2026 (decisions 1-8, with the two additions):
- answerable: why a step is planned as it is (the method and its conditions, the tool's
  place in the search, the review reasons); avoid outsourcing (owned tools only: ready first,
  then waiting, over every tool type the operation allows, with Phase B's size and material
  checks; nothing owned fits: outsource or request the tool); avoid waiting (ready only);
  prefer an attribute (generic, vendor, carbide, coated, first choice); fewer distinct tools
  (counts); why a method is used (grinding, honing): its conditions and the tooling data's
  process capability;
- refused: cost, price and tool life; machining time and "faster"; speeds and feeds; machine
  choice; tools not in the catalogue; changing the part model; approving. "Make it faster"
  gives counts and says they are not times; "cheaper tools" offers tools the shop already
  owns, never calling them cheaper;
- a method change (e.g. no grinding) is explained only;
- a proposal holds only change_tool edits to tools the search finds for the step, never
  makes a step's availability worse, and is shown as a table built by code.
Pure functions; the service (chat_service.py) reads the plan and the database.
"""

import hashlib
import itertools
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from app.schemas.process_plan import (
    ChangeToolEdit,
    EditLogEntry,
    PlanDocument,
    PlanStep,
    ToolChoice,
    ToolOption,
)
from app.schemas.process_plan_chat import ProposalRow, StepNote
from app.services.process_plan.editing import is_size_not_checked, waiting_text
from app.services.process_plan.operations import MANUAL_REVIEW
from app.services.process_plan.rulebook import CHECKS, Facts, Rule, RuleBook, choose_rule
from app.services.process_plan.tooling import STATUS_ORDER, cut_kind, worse
from app.services.process_plan.wording import lower

STATUS_WORDS = {
    "ready": "ready (owned, one free now)",
    "waiting": "waiting (owned, none free now)",
    "outsource": "not owned (outsource)",
    "needs_review": "needs review (no usable tool)",
}
ORIGIN_WORDS = {"generic_standard": "a generic standard tool", "vendor": "a vendor catalogue tool"}
RATING_WORDS = {
    "first_choice": "first choice",
    "good_choice": "good choice",
    "unrated": "not rated",
    "not_recommended": "not recommended",
}
LABELS = {
    "explain_step": "Explain this step",
    "explain_method": "Explain this method",
    "avoid_outsourcing": "Avoid outsourcing",
    "avoid_waiting": "Avoid tools that are not free",
    "prefer": "Prefer",
    "fewer_tools": "Use fewer different tools",
    "faster": "Make it faster",
    "cheaper": "Use cheaper tools",
    "not_answerable": "Question the chat cannot answer",
    "use_tool": "Use this tool",
}
PREFERENCE_WORDS = {
    "generic": "generic standard tools",
    "vendor": "vendor catalogue tools",
    "carbide": "carbide tools",
    "coated": "coated tools",
    "first_choice": "tools rated first choice for the material",
}
PREFERENCE_NOUNS = {
    "generic": "generic standard tool",
    "vendor": "vendor catalogue tool",
    "carbide": "carbide tool",
    "coated": "coated tool",
    "first_choice": "tool rated first choice",
}
CARBIDE = frozenset({"HM", "HM-UNCOATED"})  # tool_substrates: cemented carbide, coated or not

NO_TIME = (
    "There is no machining-time data, so the chat cannot say how long the part takes or "
    "whether a change makes it faster."
)
NO_COST = "There is no cost or price data for tools, so the chat cannot say which tool is cheaper."
REFUSALS = {
    "cost": NO_COST,
    "tool_life": "There is no tool-life data, so the chat cannot say how long a tool lasts.",
    "machining_time": NO_TIME,
    "speed_feed": (
        "The plan does not set spindle speeds or feeds, and the chat does not give them. Take "
        "them from the tool maker's data for the tool and material."
    ),
    "machine": (
        "The plan does not choose machines: a setup only says turning or milling. The chat "
        "cannot pick a machine."
    ),
    "tool_not_in_db": (
        "The chat only suggests tools that are in the tool catalogue. For a tool that is not "
        "there, send a tool request."
    ),
    "part_model": (
        "The chat cannot change the part model. Change it in the part model step; the plan is "
        "then made again from the confirmed part model."
    ),
    "approval": ("The chat cannot approve a plan. Check the review items and approve it yourself."),
}


def _g(x: float) -> str:
    return f"{round(x, 3):g}"


def steps_text(n: int) -> str:
    """'1 step uses' / '3 steps use'."""
    return "1 step uses" if n == 1 else f"{n} steps use"


def of_them(n: int, total: int) -> str:
    return "it" if n == total == 1 else f"all {total} of them" if n == total else f"{n} of them"


# ── statuses and counts ──────────────────────────────────────────────────────
def step_status_now(step: PlanStep, now: Mapping[str, str]) -> str | None:
    """The step's status in the shop now: its tool's and partner's, as the plan reads it
    (plans._out); outsourced by default: outsource; no tool: the saved status."""
    if step.outsourced_by_default:
        return "outsource"
    if step.tool is None:
        return step.status
    status = now.get(step.tool.tool_code, "outsource")
    if step.partner is not None:
        status = worse(status, now.get(step.partner.tool_code, "outsource"))
    return status


def changeable(step: PlanStep) -> bool:
    """A step whose tool the chat may change: an in-house step with a tool."""
    return (
        step.tool is not None and not step.outsourced_by_default and step.operation != MANUAL_REVIEW
    )


def tool_codes(steps: Iterable[PlanStep]) -> set[str]:
    """Every catalogue item the steps use: tools and their partners."""
    return {
        c
        for s in steps
        for c in (s.tool and s.tool.tool_code, s.partner and s.partner.tool_code)
        if c
    }


def counts(doc: PlanDocument) -> list[str]:
    """Counts the plan gives (for "faster"): setups, steps, distinct tools. Not times."""
    in_house = [u for u in doc.setups if u.kind != "external"]
    outsourced = [s for s in doc.steps if s.outsourced_by_default]
    return [
        (
            f"Setups: {len(doc.setups)} ({len(in_house)} in the shop, "
            f"{len(doc.setups) - len(in_house)} outsourced)."
        ),
        f"Steps: {len(doc.steps)} ({len(outsourced)} outsourced by their method).",
        f"Different tools (with holders and inserts): {len(tool_codes(doc.steps))}.",
    ]


# ── the method and its conditions ────────────────────────────────────────────
def condition_text(key: str, value) -> str:
    v = value
    words = {
        "dia_min": lambda: f"diameter at least {_g(v)} mm",
        "dia_max": lambda: f"diameter at most {_g(v)} mm",
        "depth_ratio_min": lambda: f"depth at least {_g(v)} × diameter",
        "depth_ratio_max": lambda: f"depth at most {_g(v)} × diameter",
        "it_min": lambda: f"tolerance IT{v} or wider",
        "it_max": lambda: f"tolerance IT{v} or tighter",
        "ra_min": lambda: f"Ra {_g(v)} µm or rougher",
        "ra_max": lambda: f"Ra {_g(v)} µm or finer",
        "flatness_min": lambda: f"flatness {_g(v)} mm or wider",
        "flatness_max": lambda: f"flatness {_g(v)} mm or tighter",
        "through": lambda: "a through hole" if v else "a blind hole",
        "thread_series": lambda: f"thread series {v}",
        "pitch_min": lambda: f"thread pitch at least {_g(v)} mm",
        "pitch_max": lambda: f"thread pitch at most {_g(v)} mm",
        "iso_groups": lambda: "material group " + " or ".join(v),
        "iso_groups_not": lambda: "material group not " + " or ".join(v),
        "hardness_hrc_min": lambda: f"hardness at least {v} HRC",
        "width_min": lambda: f"width at least {_g(v)} mm",
        "width_max": lambda: f"width at most {_g(v)} mm",
    }
    make = words.get(key)
    return make() if make else f"{key} {v}"


def fact_value(key: str, f: Facts) -> str:
    """What the feature has for a condition."""
    if key in ("dia_min", "dia_max"):
        return f"Ø{_g(f.D)} mm" if f.D is not None else f"{f.D_name} not known"
    if key.startswith("depth_ratio"):
        return (
            f"depth {_g(f.depth_ratio)} × diameter"
            if f.depth_ratio is not None
            else ("depth not known")
        )
    if key.startswith("it_"):
        return f"IT{f.it_grade}"
    if key.startswith("ra_"):
        return f"Ra {_g(f.ra)} µm" if f.ra is not None else "no Ra requirement"
    if key.startswith("flatness"):
        return f"flatness {_g(f.flatness)} mm" if f.flatness is not None else "no flatness"
    if key == "through":
        return {True: "through", False: "blind", None: "through or blind not known"}[f.through]
    if key == "thread_series":
        return f"series {f.series}" if f.series else "thread size not known"
    if key.startswith("pitch"):
        return f"pitch {_g(f.pitch)} mm" if f.pitch is not None else "thread size not known"
    if key.startswith("iso_groups"):
        return f"group {f.iso_group}" if f.iso_group else "material group not known"
    if key == "hardness_hrc_min":
        return f"{f.hardness_hrc} HRC" if f.hardness_hrc is not None else "hardness not known"
    if key.startswith("width"):
        return f"width {_g(f.width)} mm" if f.width is not None else "width not known"
    return "not known"


def _conditions(rule: Rule, f: Facts) -> list[tuple[str, bool]]:
    return [
        (f"{condition_text(k, v)} (this feature: {fact_value(k, f)})", CHECKS[k](v, f)[0])
        for k, v in sorted(rule.conditions.items())
        if k in CHECKS
    ]


UNKNOWN_WORDS = {"through or blind": "whether the hole is through or blind"}


def _unknown_text(names: list[str]) -> str:
    said = [UNKNOWN_WORDS.get(n, f"the {n}") for n in names]
    joined = said[0] if len(said) == 1 else ", ".join(said[:-1]) + " and " + said[-1]
    return f"{joined} {'is' if len(said) == 1 else 'are'} not known"


def general_text(earlier: list[Rule], f: Facts) -> str:
    """Why the general method (no conditions of its own) is used: each method before it does
    not apply, because a condition is not met, or cannot be checked because a value is not
    known (named). F3 review, 25 Dec 2026: the wording model made "it has no conditions"
    into a reason, so the sentence now says the reason itself."""
    head = "It is the general method for this kind of feature"
    if not earlier:
        return f"{head}: no other method in the tooling data comes before it."
    not_met, unknown = False, []
    for r in earlier:
        failed = [(k, v) for k, v in sorted(r.conditions.items())
                  if k in CHECKS and not CHECKS[k](v, f)[0]]  # fmt: skip
        if not failed:
            return f"{head}."  # a method before it applies now (said below the method)
        for k, v in failed:
            missing = CHECKS[k](v, f)[1]
            if missing:
                unknown += [m for m in missing if m not in unknown]
            else:
                not_met = True
    if not unknown:
        return f"{head}: it is used because the conditions of the methods below are not met."
    cannot = f"cannot be checked because {_unknown_text(unknown)}"
    if not not_met:
        return f"{head}: it is used because the conditions of the methods below {cannot}."
    return (
        f"{head}: it is used because the conditions of the methods below are not met, or {cannot}."
    )


def method_facts(book: RuleBook, feature_type: str, rule_id: str | None, f: Facts) -> list[str]:
    """Why the feature's method is the one used: its conditions with the feature's values,
    and why each method before it (by priority) was not used."""
    rules = book.rules_for(feature_type)
    used = next((r for r in rules if r.rule_id == rule_id), None)
    if used is None:
        return ["No method in the tooling data matched this feature, so a person decides."]
    out = [f"Method: {used.description}."]
    held = _conditions(used, f)
    earlier = list(itertools.takewhile(lambda r: r is not used, rules))
    if held:
        out.append("It applies because: " + "; ".join(t for t, _ in held) + ".")
    else:
        out.append(general_text(earlier, f))
    for r in earlier:
        failed = [t for t, ok in _conditions(r, f) if not ok]
        if failed:
            out.append(f"Not used: “{r.description}”: it needs " + "; ".join(failed) + ".")
    now = choose_rule(rules, f).rule
    if now is not None and now is not used:
        out.append(
            f"With the tooling data as it is now the method would be “{now.description}”; the "
            "plan was made with the one above."
        )
    return out


@dataclass(frozen=True)
class Capability:
    operation: str
    it_best: int
    it_typical: int
    ra_best_um: float | None
    ra_typical_um: float | None


def capability_text(name: str, c: Capability) -> str:
    ra = (
        f"; Ra best {_g(c.ra_best_um)} µm, typical {_g(c.ra_typical_um)} µm"
        if c.ra_best_um is not None and c.ra_typical_um is not None
        else ""
    )
    return f"{name}: best IT{c.it_best}, typical IT{c.it_typical}{ra}."


# ── tools ────────────────────────────────────────────────────────────────────
def tool_facts(step: PlanStep, iso_group: str | None, status_now: str | None) -> list[str]:
    if step.tool is None:
        return [f"No tool is chosen for this step. {step.review_reason or ''}".strip()]
    t = step.tool
    group = f" for material group {iso_group}" if iso_group else ""
    out = [
        (
            f"Tool: {t.tool_code}, {t.name} ({lower(t.type_name or t.tool_type)}), "
            f"{ORIGIN_WORDS.get(t.origin, t.origin)}, rated "
            f"{RATING_WORDS.get(t.suitability, t.suitability)}{group}."
        )
    ]
    if t.substitute_for:
        out.append(
            f"It is used in place of {lower(t.substitute_name or t.substitute_for)}: the shop "
            "owns none of that type that fits."
        )
    if step.partner is not None:
        out.append(f"With {step.partner.tool_code}, {step.partner.name}.")
    if step.outsourced_by_default:
        out.append(f"{step.operation_name} is outsourced by its method, whatever tool is used.")
    elif status_now is not None:
        both = f", with {step.partner.tool_code}" if step.partner is not None else ""
        out.append(f"Status in the shop now{both}: {STATUS_WORDS[status_now]}.")
        if step.status is not None and step.status != status_now:
            out.append(f"When the plan was saved it was {STATUS_WORDS[step.status]}.")
    if step.edited:
        out.append("The tool was chosen by hand.")
    return out


def place_in_search(step: PlanStep, options: list[ToolOption], limit: int) -> str | None:
    if step.tool is None:
        return None
    codes = [(o.tool.tool_code, o.partner.tool_code if o.partner else None) for o in options]
    mine = (step.tool.tool_code, step.partner.tool_code if step.partner else None)
    if not codes:
        return "The plan's search finds no tool for this step now."
    first = options[0].tool.tool_code
    if mine in codes:
        k = codes.index(mine) + 1
        rest = "" if k == 1 else f"; the first now is {first}"
        return f"Of the tools the search finds for this step now, it is number {k}{rest}."
    more = " (the first " + str(limit) + ")" if len(codes) == limit else ""
    return (
        f"It is not among the tools the search finds for this step now{more}; the first now is "
        f"{first}."
    )


@dataclass(frozen=True)
class ToolAttrs:
    """A catalogue tool's attributes the chat reads (tools.substrate_code, coating, hand,
    tool_type, re_mm, chipbreaker_class)."""

    substrate: str | None = None
    coating: str | None = None
    hand: str | None = None  # holders: R / L / N
    tool_type: str | None = None
    re_mm: float | None = None  # nose radius (inserts)
    chipbreaker: str | None = None  # R / M / F (turning inserts)


NO_ATTRS = ToolAttrs()


def has_preference(pref: str, tool: ToolChoice, attrs: Mapping[str, ToolAttrs]) -> bool:
    """Does the tool have the preferred attribute, as the catalogue lists it? Coated: a
    coating is listed that does not say uncoated."""
    a = attrs.get(tool.tool_code, NO_ATTRS)
    return {
        "generic": tool.origin == "generic_standard",
        "vendor": tool.origin == "vendor",
        "first_choice": tool.suitability == "first_choice",
        "carbide": a.substrate in CARBIDE,
        "coated": bool(a.coating) and not a.coating.lower().startswith("uncoated"),
    }[pref]


def attribute_text(pref: str, tool: ToolChoice, attrs: Mapping[str, ToolAttrs]) -> str:
    a = attrs.get(tool.tool_code, NO_ATTRS)
    if pref in ("generic", "vendor"):
        return ORIGIN_WORDS.get(tool.origin, tool.origin)
    if pref == "first_choice":
        return f"rated {RATING_WORDS.get(tool.suitability, tool.suitability)}"
    if pref == "carbide":
        return f"substrate {a.substrate}" if a.substrate else "no substrate listed"
    return f"coating {a.coating}" if a.coating else "no coating listed"


def hand_of(codes: Iterable[str | None], attrs: Mapping[str, ToolAttrs]) -> str | None:
    """The hand of the holder among a tool and its partner (only holders have one)."""
    return next((h for c in codes if c and (h := attrs.get(c, NO_ATTRS).hand)), None)


def same_hand(step: PlanStep, option: ToolOption, attrs: Mapping[str, ToolAttrs]) -> bool:
    """The option keeps the step's holder hand (agreed 25 Dec 2026). A step whose tools have
    no hand: any option."""
    now = hand_of(
        (step.tool and step.tool.tool_code, step.partner and step.partner.tool_code), attrs
    )
    if now is None:
        return True
    new = hand_of((option.tool.tool_code, option.partner and option.partner.tool_code), attrs)
    return new == now


HAND_WORDS = {"R": "right-hand", "L": "left-hand", "N": "neutral"}


def hand_text(step: PlanStep, option: ToolOption, attrs: Mapping[str, ToolAttrs]) -> str:
    now = hand_of(
        (step.tool and step.tool.tool_code, step.partner and step.partner.tool_code), attrs
    )
    new = hand_of((option.tool.tool_code, option.partner and option.partner.tool_code), attrs)
    return (
        f"its holder is {HAND_WORDS.get(new, 'of no listed hand') if new else 'of no listed hand'}"
        f", the step's is {HAND_WORDS.get(now, now)}"
    )


# A finishing step's turning insert (agreed 25 Dec 2026): the check cannot compare a turning
# insert with the step's size, so it warns "size not checked". A proposal lets that one warning
# through only for a finishing insert (chipbreaker F) with the nose radius of the step's insert
# now; both must be in the data. The warning stays in the proposal's table.
TURNING_INSERTS = frozenset({"TURN_INSERT_NEG", "TURN_INSERT_POS", "TURN_INSERT_CBN"})
FINISH_CHIPBREAKER = "F"
RE_TOLERANCE_MM = 0.001


def turning_insert(codes: Iterable[str | None], attrs: Mapping[str, ToolAttrs]) -> str | None:
    """The turning insert among a tool and its partner."""
    return next(
        (c for c in codes if c and attrs.get(c, NO_ATTRS).tool_type in TURNING_INSERTS), None
    )


@dataclass(frozen=True)
class SizeAllowance:
    """Whether a candidate's "size not checked" may pass on this step, and why (not)."""

    code: str | None  # the insert whose warning passes; None: it does not
    tool_type: str | None
    why: str


def finish_size_allowance(
    operation: str,
    now: Iterable[str | None],
    new: Iterable[str | None],
    attrs: Mapping[str, ToolAttrs],
) -> SizeAllowance:
    """May the "size not checked" warning of the new tools' turning insert pass on a finishing
    step whose tools now are `now`? Only for a turning insert with chipbreaker F and the nose
    radius of the step's turning insert now, both known."""

    def no(why: str) -> SizeAllowance:
        return SizeAllowance(None, None, why)

    if cut_kind(operation) != "finish":
        return no("it is let through only on a finishing step")
    rule = (
        "it is let through only for a finishing turning insert (chipbreaker F) with the nose "
        "radius of the step's insert now"
    )
    code = turning_insert(new, attrs)
    if code is None:
        return no(f"{rule}, and this is not a turning insert")
    current = turning_insert(now, attrs)
    if current is None:
        return no(f"{rule}, and the step has no turning insert now")
    a, b = attrs[code], attrs[current]
    if b.re_mm is None:
        return no(f"{rule}, and {current} has no nose radius in the data")
    if a.re_mm is None:
        return no(f"{rule}, and {code} has no nose radius in the data")
    if a.chipbreaker is None:
        return no(f"{rule}, and {code} has no chipbreaker in the data")
    if a.chipbreaker != FINISH_CHIPBREAKER:
        return no(f"{rule}; {code} has chipbreaker {a.chipbreaker}")
    if abs(a.re_mm - b.re_mm) > RE_TOLERANCE_MM:
        return no(f"{rule}; {code} has nose radius {_g(a.re_mm)} mm, {current} {_g(b.re_mm)} mm")
    return SizeAllowance(
        code,
        a.tool_type,
        f"its size is not checked, as for any turning insert on a finishing step; it is a "
        f"finishing insert (chipbreaker F) with the nose radius of {current} "
        f"({_g(b.re_mm)} mm)",
    )


def blocking(
    warnings: Iterable[str],
    codes: Iterable[str | None],
    shop: str,
    size_ok: tuple[str, str] | None = None,
) -> list[str]:
    """The warnings that stop a tool from being proposed: all of them, except that a tool
    (or its partner) is owned but busy (agreed 25 Dec 2026), and, with size_ok = (insert
    code, its tool type's name), that insert's "size not checked" (finish_size_allowance)."""
    allowed = {waiting_text(c, shop) for c in codes if c}
    return [
        w
        for w in warnings
        if w not in allowed and not (size_ok and is_size_not_checked(w, size_ok[1], size_ok[0]))
    ]


# ── choosing a tool ──────────────────────────────────────────────────────────
def first_with(
    options: list[ToolOption],
    statuses: tuple[str, ...],
    keep: Callable[[ToolOption], bool] = lambda o: True,
) -> ToolOption | None:
    """The first option (the search's order) of the first status in `statuses` that has one."""
    for status in statuses:
        found = next((o for o in options if o.status == status and keep(o)), None)
        if found is not None:
            return found
    return None


def no_worse(status: str | None) -> tuple[str, ...]:
    """The statuses that do not make a step's availability worse than `status`."""
    rank = STATUS_ORDER.get(status or "outsource", 2)
    return tuple(s for s, r in sorted(STATUS_ORDER.items(), key=lambda x: x[1]) if r <= rank)


def edit_for(step: PlanStep, option: ToolOption) -> ChangeToolEdit | None:
    """The change_tool edit that puts the option on the step; None: it is already there."""
    partner = option.partner.tool_code if option.partner else None
    current = (
        step.tool.tool_code if step.tool else None,
        step.partner.tool_code if step.partner else None,
    )
    if (option.tool.tool_code, partner) == current:
        return None
    return ChangeToolEdit(
        op="change_tool", step=step.step_key, tool_code=option.tool.tool_code, partner_code=partner
    )


@dataclass(frozen=True)
class Assigned:
    tool: str
    partner: str | None
    status: str


def fewer_tools(
    fixed: Iterable[Assigned],
    current: Mapping[str, Assigned],
    options: Mapping[str, list[ToolOption]],
) -> dict[str, ToolOption]:
    """Steps whose tool can be one another step already uses, so that a tool is no longer
    needed: for each tool (used by the fewest steps first), every step using it takes the
    option already used most by other steps (the search's order on a tie), never with a
    worse status; kept only when the plan then needs fewer different tools. fixed: the steps
    the chat does not change; current: step key -> its tool now."""
    fixed = list(fixed)
    assign: dict[str, Assigned] = dict(current)
    chosen: dict[str, ToolOption] = {}

    def distinct(a: Mapping[str, Assigned]) -> int:
        return len({c for x in [*fixed, *a.values()] for c in (x.tool, x.partner) if c})

    # Each round that changes anything makes the count of different tools smaller, so there
    # are at most as many rounds as tools; the limit only guards against a mistake here (a
    # time limit cannot stop a loop that never awaits).
    rounds = distinct(assign) + 1
    changed = True
    while changed:
        rounds -= 1
        if rounds < 0:
            raise RuntimeError("fewer_tools did not settle")  # never expected
        changed = False
        uses: dict[str, int] = {}
        for x in [*fixed, *assign.values()]:
            uses[x.tool] = uses.get(x.tool, 0) + 1
        for tool in sorted({x.tool for x in assign.values()}, key=lambda t: (uses[t], t)):
            keys = [k for k, x in assign.items() if x.tool == tool]
            others = {x.tool for k, x in assign.items() if x.tool != tool} | {x.tool for x in fixed}
            trial, picks = dict(assign), {}
            for k in keys:
                fits = [
                    o
                    for o in options.get(k, [])
                    if o.tool.tool_code in others
                    and o.tool.tool_code != tool
                    and o.status in no_worse(current[k].status)
                ]
                if not fits:
                    break
                best = max(fits, key=lambda o: (uses.get(o.tool.tool_code, 0), -fits.index(o)))
                picks[k] = best
                trial[k] = Assigned(
                    best.tool.tool_code,
                    best.partner.tool_code if best.partner else None,
                    best.status,
                )
            else:
                if distinct(trial) < distinct(assign):
                    assign = trial
                    chosen.update(picks)
                    changed = True
                    break
    return {
        k: o
        for k, o in chosen.items()
        if (assign[k].tool, assign[k].partner) != (current[k].tool, current[k].partner)
    }


# ── the proposal table ───────────────────────────────────────────────────────
def proposal_rows(
    before: PlanDocument,
    after: PlanDocument,
    edits: list[ChangeToolEdit],
    log: list[EditLogEntry],
    status_now: Mapping[str, str | None],
    labels: Mapping[str, str],
) -> list[ProposalRow]:
    """One row per edit, from the dry run: the step as it is now and as the edit leaves it,
    and the warnings the edit raised (the same the accepted edit records)."""
    rows = []
    old = {s.step_key: s for s in before.steps}
    new = {s.step_key: s for s in after.steps}
    for edit, entry in zip(edits, log, strict=True):
        o, n = old[edit.step], new[edit.step]
        rows.append(
            ProposalRow(
                step_no=n.step_no,
                step_key=n.step_key,
                operation_name=n.operation_name,
                feature_label=labels.get(n.feature_ids[0]),
                old_tool=o.tool.tool_code if o.tool else None,
                old_tool_name=o.tool.name if o.tool else None,
                old_partner=o.partner.tool_code if o.partner else None,
                old_status=status_now.get(o.step_key),
                new_tool=n.tool.tool_code,
                new_tool_name=n.tool.name,
                new_partner=n.partner.tool_code if n.partner else None,
                new_status=n.status,
                warnings=list(entry.warnings_raised),
            )
        )
    return rows


def proposal_id(drawing_id, version: int, revision: int, ask: dict, rows: list[ProposalRow]) -> str:
    """Stable for the same plan revision, question and rows; any change gives another id."""
    body = json.dumps(
        {
            "drawing": str(drawing_id),
            "version": version,
            "revision": revision,
            "ask": ask,
            "rows": [r.model_dump(mode="json") for r in rows],
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(body.encode()).hexdigest()[:32]


def note(step: PlanStep, text: str) -> StepNote:
    return StepNote(step_no=step.step_no, step_key=step.step_key, text=text)
