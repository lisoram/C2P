"""
Module 4, Phase B: each operation matched to a catalogue tool, with its status in the shop.

Which tools can do a step is the Module 3 reference resolver's search
(tools/tooling_db/resolve_feature.py, `Resolver.candidates` / `partner`), ported filter by
filter: tool type, size, thread, pitch, reach, ISO suitability (never `not_recommended`), and
for inserts a holder with the same `insert_interface` (holder types per operation as in the
reference). Module 3 itself is not changed; its counts are read and translated here:

    ready      the tool (and its holder / insert partner) is owned and at least one is free
    waiting    owned, none free (tool or partner)
    outsource  not owned (tool or partner), or the operation is outsourced by default
    needs_review  no usable tool: no catalogue tool, the size cannot be found, MANUAL_REVIEW

Decided with the team (Phase B):
- Which tool wins (2A), by how the size rule limits the size:
  - exact size (drill D, tap drill, reamer, tap, thread pitch, parting width): ready, then
    waiting, then outsource; then tool-type preference, generic before vendor, suitability;
  - pre-drill (REAM_PREDRILL, BORE_PREDRILL): the largest drill at or below the computed size,
    within 1 mm, before status; none within 1 mm -> needs review. BORE_PREDRILL only: an owned
    drill in that 1 mm wins over an unowned one;
  - a limit only (spot drill, countersink, end mill <=, groove width <=): status first, then
    the size closest to the limit.
- Preferred tool type not owned (its best tool is outsource, or the catalogue has none): the
  operation's other tool types (operation_tool_types) are tried; an owned one is used and
  recorded as a substitute (`tool.substitute_for`). None owned: the preferred tool stays
  (outsource); the catalogue has none of the preferred type: the best other type's tool.
- A drill size above every catalogue drill: needs review, suggesting "drill the largest size,
  then rough bore, or start from tube stock".
- Plan warning when the shop owns no machine (qty_owned > 0) whose type can do the operation
  (machine_type_operations); also when the only such machines are user-entered (specs not
  verified). Outsourced-by-default and MANUAL_REVIEW steps are not checked. No machine is chosen.

C1 (agreed 23 Dec 2026, K4a): a step's tool types are only those that fit its setup's machine
kind (tool_types.machine_kind milling / turning / both): a turning setup never gets a chamfer
mill. A preferred type that does not fit is replaced by the first type that does (which is then
treated as the preferred one). CHAMFER_EDGE inserts take an external turning holder.
B7 (24 Dec 2026): a tool chosen because the rule's type does not fit the machine is not a
substitute: no `substitute_for` ("in place of" is for a missing tool only). A lathe chamfer's
insert and holder are checked against the chamfer angle (lathe.chamfer_check); when the first
choice cannot cut every reading of it, the first candidate that can is used, else a review.

B2 (24 Dec 2026): a lathe pre-drill searches drills that reach `reach_mm` (the depth from the
face of its end) when the step has it. A boring step (rough or finish boring) prefers a bar
that reaches the bore's far end from its end (repository.bar_reach: the catalogue's maximum
overhang), then one whose reach is not known, then the rest; a review says when no bar
reaches, or the reach or the depth is not known, with the reach's source. After every step is
matched, rough boring is made required (or added) where the drill leaves more than the method
allows (lathe.py).

Not as the reference resolver (listed in the build notes):
- a partner (an insert for a holder, a holder for an insert) is checked for the material like
  the tool itself: never not_recommended, first_choice before unrated before good_choice (the
  reference picks partners by stock only, e.g. a P25 face-mill insert for grey cast iron);
- ties (same status, type preference, origin, suitability, size) are broken by preferences,
  then the lower tool code (the reference leaves them to the database's row order):
  turning inserts by chipbreaker (roughing operations R, M, F; finishing F, M, R; by the
  operation code's _ROUGH / _FINISH), lathe holders by hand (R, N, L). They come after status,
  so they never turn an owned tool into outsource - except (24 Dec 2026) that a roughing step
  takes a tough insert (chipbreaker M or R, not cermet; then a chipbreaker not known) before a
  finishing or cermet one, owned or not (after a boring bar that reaches). Left with a
  finishing or cermet insert, the step needs review ("No insert for roughing ... fits ...");
  the old "take light cuts" note is no longer added.
- (24 Dec 2026) a boring step whose depth is not known or not trusted takes the boring bar
  with the longest reach that fits the bore (reach not known last), before status but after
  the operation's tool type order (a CBN insert is not taken for its longer bar).
- (24 Dec 2026) internal steps: bars that enter the hole the step starts from (lathe.start_hole;
  the lathe drills are matched first, then rough boring is decided, then the other steps) rank
  first, before reach: then a minimum bore not known, then too big (review item, needs review).
  The hole or the minimum bore not known: a review item. No lathe end: the depth is not known
  (review item), the longest bar is taken.

Wording (agreed 23 Dec 2026): a step's review reasons are findings (`findings`), worded into
its feature's review items by wording.compose (one item per missing fact per feature); tool
types are named by their tool_types names.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Protocol

from app.schemas.part_model import Feature, PartFeatures
from app.schemas.process_plan import (
    FeatureOperations,
    OperationsResult,
    PartnerChoice,
    PlannedOperation,
    ReviewFinding,
    ToolChoice,
)
from app.services.process_plan.hardness import HARD_GROUP
from app.services.process_plan.inputs import FeatureInputs, feature_inputs
from app.services.process_plan.lathe import (
    Pass,
    StartHole,
    bore_of,
    chamfer_check,
    is_lathe_predrill,
    own_predrill,
    readings_cut,
    rough_step,
    rough_template,
    start_hole,
    stock_words,
)
from app.services.process_plan.operations import MANUAL_REVIEW
from app.services.process_plan.rulebook import MaterialGroup, MetricThread, RuleBook
from app.services.process_plan.sequencing import (
    UNKNOWN_DEPTH,
    end_label,
    step_kinds,
    step_reach,
    turning_ends,
)

# (the end a turning step is turned from, how far from its face the step must reach, why that
# depth is not used: "is not known (…)" / "cannot be trusted (…)"); sequencing.step_reach
Turn = tuple[str, float | None, str | None]
from app.services.process_plan.sizing import PRE_DRILL_RULES, StepSize, size_step
from app.services.process_plan.wording import (
    NO_SIZE,
    NO_TOOL,
    NOT_CHECKED,
    Missing,
    cap,
    compose,
    fact_text,
    findings_of,
    joined,
    lower,
)

PRE_DRILL_WINDOW_MM = 1.0
INDEXABLE_WINDOW_MM = 3.0  # reference: indexable drills within 3 mm below a D size
SPOT_FALLBACK_MAX_MM = 12.0
END_MILLS = ("END_MILL_SQUARE", "END_MILL_ROUGHING", "END_MILL_BALL", "END_MILL_CORNER_RADIUS")
# reference resolver HOLDER_FOR_OP: the holder types an insert may use, per operation
HOLDER_FOR_OP: dict[str, tuple[str, ...]] = {
    "TURN_ID_ROUGH": ("BORING_BAR",),
    "TURN_ID_FINISH": ("BORING_BAR",),
    "GROOVE_ID": ("GROOVE_HOLDER_INT",),
    "THREAD_TURN_ID": ("THREAD_TURN_BAR_INT",),
    "THREAD_TURN_OD": ("THREAD_TURN_HOLDER_EXT",),
    "GROOVE_OD": ("GROOVE_PART_HOLDER",),
    "PART_OFF": ("GROOVE_PART_HOLDER",),
    "TURN_FACE": ("TURN_HOLDER_EXT",),
    "TURN_OD_ROUGH": ("TURN_HOLDER_EXT",),
    "TURN_OD_FINISH": ("TURN_HOLDER_EXT",),
    # not in the reference (C1): feature_types says CHAMFER_EDGE is "on an outside edge"
    "CHAMFER_EDGE": ("TURN_HOLDER_EXT",),
}
ID_OPS = frozenset({"TURN_ID_ROUGH", "TURN_ID_FINISH", "GROOVE_ID", "THREAD_TURN_ID"})
BORE_OPS = frozenset({"TURN_ID_ROUGH", "TURN_ID_FINISH"})  # B2: their bar's reach is checked
# B2: tools that go into the hole; their minimum bore is checked against the hole the step
# starts from (lathe.start_hole)
INTERNAL_BARS = {"BORING_BAR": "boring bar", "GROOVE_HOLDER_INT": "internal grooving holder",
                 "THREAD_TURN_BAR_INT": "internal threading bar"}  # fmt: skip
STATUS_ORDER = {"ready": 0, "waiting": 1, "outsource": 2}
RATING_ORDER = {"first_choice": 0, "unrated": 1, "good_choice": 2}  # as the reference
TUBE_HINT = "Drill the largest size, then rough bore, or start from tube stock."
# tie-break preferences (agreed 22 Dec 2026), just before the tool code: never above status
CHIPBREAKER_ORDER = {"rough": {"R": 0, "M": 1, "F": 2}, "finish": {"F": 0, "M": 1, "R": 2}}
HAND_ORDER = {"R": 0, "N": 1, "L": 2}  # no hand value: last
LATHE_HOLDERS = frozenset(t for types in HOLDER_FOR_OP.values() for t in types)


def cut_kind(operation: str) -> str | None:
    """rough / finish from the operation code (TURN_OD_ROUGH, TURN_ID_FINISH, ...)."""
    return (
        "rough"
        if operation.endswith("_ROUGH")
        else "finish"
        if operation.endswith("_FINISH")
        else None
    )


def tie_prefs(rows: tuple["ToolRow | None", ...], kind: str | None) -> tuple[int, int]:
    """(chipbreaker, hand) preference of a tool and its partner: the insert's chipbreaker by
    rough / finish, the lathe holder's hand. Neither applies: 0."""
    cb = hand = 0
    for r in rows:
        if r is None:
            continue
        if r.is_insert and kind is not None:
            cb = CHIPBREAKER_ORDER[kind].get(r.chipbreaker_class or "", 3)
        if r.tool_type in LATHE_HOLDERS:
            hand = HAND_ORDER.get(r.hand or "", 3)
    return cb, hand


def soft_insert(r: "ToolRow | None") -> str | None:
    """How an insert is not one for roughing, in words, or None: a finishing chipbreaker (F)
    or a cermet substrate (tools.substrate_code)."""
    if r is None or not r.is_insert:
        return None
    cermet = (r.substrate_code or "").upper() == "CERMET"
    if r.chipbreaker_class == "F":
        return (
            "a finishing cermet insert (chipbreaker F)"
            if cermet
            else ("a finishing insert (chipbreaker F)")
        )
    return "a cermet insert" if cermet else None


def rough_rank(rows: tuple["ToolRow | None", ...], kind: str | None) -> int:
    """A roughing step's insert: 0 tough (chipbreaker M or R, not cermet), 1 chipbreaker not
    known, 2 finishing or cermet. Not a roughing step, or no insert: 0."""
    insert = next((r for r in rows if r is not None and r.is_insert), None)
    if kind != "rough" or insert is None:
        return 0
    if soft_insert(insert):
        return 2
    return 0 if insert.chipbreaker_class in ("M", "R") else 1


def longest_key(p: "ToolRow | None") -> tuple[int, float]:
    """Boring bars longest reach first, a reach not known last (a depth not known or not
    trusted: the bar most likely to reach)."""
    if p is None or p.tool_type != "BORING_BAR" or p.reach_mm is None:
        return (1, 0.0)
    return (0, -p.reach_mm)


# ── queries and rows ─────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ToolQuery:
    """One tool type and the filters on it (all optional)."""

    tool_type: str
    thread_designation: str | None = None
    pitch: float | None = None
    min_thread_d_upto: float | None = None  # tools.min_thread_d_mm <= this
    boring_size: float | None = None  # dc_mm <= size <= dc_max_mm
    hole_tol_in: tuple[str, ...] | None = None
    dc_eq: float | None = None
    dc_min: float | None = None
    dc_max: float | None = None
    cw_max: float | None = None
    cw_eq: float | None = None
    reach_min: float | None = None  # lu_mm IS NULL or lu_mm >= this


@dataclass(frozen=True)
class ToolRow:
    tool_code: str
    name: str
    tool_type: str
    origin: str
    dc_mm: float | None
    cw_mm: float | None
    rating: str
    insert_interface: str | None
    is_insert: bool
    is_holder: bool
    min_bore_mm: float | None
    owned: int
    free: int
    chipbreaker_class: str | None = None  # turning inserts: F / M / R
    hand: str | None = None  # holders: R / L / N
    kapr_deg: float | None = None  # holders: lead angle (tools.kapr_deg), B7
    reach_mm: float | None = None  # boring bars: how far they reach (repository.bar_reach), B2
    reach_basis: str | None = None  # where reach_mm comes from, in words
    substrate_code: str | None = None  # tools.substrate_code: HM, CERMET, ...
    min_bore_basis: str | None = None  # "Ø32, where from" (repository.bar_min_bore)
    hole_type: str | None = None  # taps: through / blind / both (tools.hole_type)

    @property
    def status(self) -> str:
        return "ready" if self.free > 0 else "waiting" if self.owned > 0 else "outsource"


@dataclass(frozen=True)
class PartnerQuery:
    interfaces: tuple[str, ...]
    want_holder: bool  # True: holders for inserts; False: inserts for holders
    holder_types: tuple[str, ...] | None = None
    bore_upto: float | None = None  # holders: min_bore_mm IS NULL or <= this
    thread_d_upto: float | None = None  # holders: min_thread_d_mm IS NULL or <= this
    iso_group: str | None = None  # partner suitability: never not_recommended, rated first


class ToolSource(Protocol):
    """What Phase B reads from the database (repository.ShopTools in the app)."""

    shop_code: str

    async def find_tools(
        self, query: ToolQuery, iso_group: str | None, any_rating: bool = False
    ) -> list[ToolRow]: ...

    async def partner_rows(self, query: PartnerQuery) -> list[ToolRow]: ...

    async def largest_drill(self, tool_types: tuple[str, ...]) -> tuple[float, str] | None: ...

    async def owned_machines(self, operation: str) -> list[tuple[str, str]]: ...


# ── which query, which ranking ───────────────────────────────────────────────
@dataclass(frozen=True)
class Search:
    query: ToolQuery
    ranking: str  # exact | any | predrill_ream | predrill_bore | limit_min | limit_max
    fallback: ToolQuery | None = None  # spot drill: the largest <= 12 when none is >= D + 0.4


def _no_thread(feature: Feature) -> Missing:
    text = fact_text("thread size", feature.type, feature.params.thread_designation)
    return Missing(text, "thread size")


def build_search(
    tool_type: str,
    step: PlannedOperation,
    size: StepSize,
    feature: Feature,
    inputs: FeatureInputs,
    has_deep_step: bool,
) -> Search | str:
    """The tool search for one tool type, or a problem (needs review)."""
    t, rule, s = tool_type, step.size_rule, size.size_mm
    thread: MetricThread | None = inputs.thread
    D = inputs.facts.D
    q = ToolQuery(tool_type=t)
    if t.startswith("TAP"):
        if thread is None:
            return _no_thread(feature)
        return Search(replace(q, thread_designation=thread.designation), "exact")
    if t == "THREAD_MILL":
        if thread is None:
            return _no_thread(feature)
        return Search(replace(q, pitch=thread.pitch_mm, min_thread_d_upto=D), "exact")
    if t == "THREAD_INSERT":
        if thread is None:
            return _no_thread(feature)
        return Search(replace(q, pitch=thread.pitch_mm), "exact")
    if t == "BORING_HEAD":
        if s is None:
            return "The bore size is not known, so no boring head can be chosen."
        tol = ("H5", "H6", "H7") if step.operation == "BORE_FINISH" else None
        return Search(replace(q, boring_size=s, hole_tol_in=tol), "exact")
    if t == "COUNTERBORE":
        if thread is None:
            return _no_thread(feature)
        if thread.inch:  # B1: the catalogue's counterbores are listed by metric screw size
            return (
                f"The catalogue's counterbores are listed by metric screw size, so none is chosen "
                f"for inch thread {thread.designation}. Choose one by hand."
            )
        screw = f"M{thread.nominal_d_mm:g}"  # a counterbore is made for the screw size (4B)
        return Search(replace(q, thread_designation=screw), "exact")
    if t == "SPOT_DRILL" and rule == "SPOT_FOR_D":
        return Search(
            replace(q, dc_min=s), "limit_min", fallback=replace(q, dc_max=SPOT_FALLBACK_MAX_MM)
        )
    if t == "COUNTERSINK" and rule in ("CSK_DIA", "D"):
        return Search(replace(q, dc_min=s), "limit_min")
    if t == "GROOVE_PART_INSERT" and rule == "WIDTH_LE" and s is not None:
        return Search(replace(q, cw_max=s), "limit_max")
    if t == "GROOVE_PART_INSERT" and rule == "PARTOFF_WIDTH":
        return Search(replace(q, cw_eq=s), "exact")
    if t == "END_MILL_SQUARE" and rule == "D" and feature.type != "SLOT":
        # helical interpolation / counterbore by end mill: smaller than the hole (reference)
        return Search(replace(q, dc_min=0.5 * s, dc_max=0.8 * s), "limit_max")
    if t in END_MILLS and rule in ("CORNER_RADIUS_LIMIT", "WIDTH_FRACTION", "CONCAVE_RADIUS_LIMIT"):
        return Search(replace(q, dc_max=s), "limit_max") if s is not None else Search(q, "any")
    if t == "DRILL_INDEXABLE" and s is not None:
        if rule in PRE_DRILL_RULES:
            ranking = "predrill_bore" if rule == "BORE_PREDRILL" else "predrill_ream"
            return Search(replace(q, dc_min=s - PRE_DRILL_WINDOW_MM, dc_max=s), ranking)
        return Search(replace(q, dc_min=s - INDEXABLE_WINDOW_MM, dc_max=s), "limit_max")
    if t == "END_MILL_SQUARE" and feature.type == "SLOT" and rule == "D":
        return Search(replace(q, dc_eq=s), "exact")
    if s is not None and (t.startswith("DRILL") or t == "REAMER"):
        # a counterbored hole's drill goes as deep as the narrow hole (hole_depth)
        own = feature.params.depth
        if own is None:
            own = feature.params.hole_depth
        depth = step.reach_mm if step.reach_mm is not None else own
        if is_lathe_predrill(step):  # B2: only the depth from its end, when it can be trusted
            depth = step.reach_mm
        if has_deep_step and step.operation == "DRILL":
            depth = 2 * s  # a pilot hole only needs about 2 x D (reference)
        if rule in PRE_DRILL_RULES:
            ranking = "predrill_bore" if rule == "BORE_PREDRILL" else "predrill_ream"
            q = replace(q, dc_min=s - PRE_DRILL_WINDOW_MM, dc_max=s, reach_min=depth)
            return Search(q, ranking)
        return Search(replace(q, dc_eq=s, reach_min=depth), "exact")
    return Search(q, "any")


def _inf(x: float | None) -> float:
    return x if x is not None else float("inf")


def rank_key(
    row: ToolRow, status: str, ranking: str, type_pref: int, prefs: tuple[int, int] = (0, 0)
) -> tuple:
    common = (
        type_pref,
        0 if row.origin == "generic_standard" else 1,
        RATING_ORDER.get(row.rating, 2),
    )
    last = (*prefs, row.tool_code)  # tie-breaks: chipbreaker, hand, then the tool code
    st = STATUS_ORDER[status]
    dc = row.dc_mm
    if ranking == "predrill_ream":
        return (-_inf(dc), st, *common, *last)
    if ranking == "predrill_bore":
        return (0 if status != "outsource" else 1, -_inf(dc), st, *common, *last)
    if ranking == "limit_min":
        return (st, _inf(dc), *common, *last)
    if ranking == "limit_max":
        value = row.cw_mm if row.cw_mm is not None and dc is None else dc
        return (st, -(value if value is not None else float("-inf")), *common, *last)
    return (st, *common, _inf(dc), *last)  # exact / any


def worse(a: str, b: str) -> str:
    return a if STATUS_ORDER[a] >= STATUS_ORDER[b] else b


@dataclass(frozen=True)
class Candidate:
    row: ToolRow
    partner: ToolRow | None
    status: str
    key: tuple


def _partner_key(p: ToolRow, kind: str | None = None) -> tuple:
    return (
        STATUS_ORDER[p.status],
        RATING_ORDER.get(p.rating, 2),
        0 if p.origin == "generic_standard" else 1,
        0 if p.min_bore_mm is not None else 1,
        -(p.min_bore_mm or 0),
        *tie_prefs((p,), kind),
        p.tool_code,
    )


# ── the plan ─────────────────────────────────────────────────────────────────
@dataclass
class _Context:
    source: ToolSource
    book: RuleBook
    material: MaterialGroup | None
    cache: dict
    machines: dict[str, list[tuple[str, str]]]
    chosen_dc: dict = None  # (feature id, step order) -> the chosen tool's dc_mm (B2)

    def __post_init__(self) -> None:
        if self.chosen_dc is None:
            self.chosen_dc = {}

    async def cached(self, key, make: Callable[[], Awaitable]):
        if key not in self.cache:
            self.cache[key] = await make()
        return self.cache[key]


async def _candidates(
    ctx: _Context,
    types: tuple[str, ...],
    step: PlannedOperation,
    size: StepSize,
    feature: Feature,
    inputs: FeatureInputs,
    has_deep_step: bool,
    bar_need: float | None = None,
    hole: StartHole | None = None,
) -> tuple[list[Candidate], list[str]]:
    """bar_need (B2): the depth a boring bar must reach; bars that reach rank first. hole
    (B2): the hole an internal step starts from; bars that enter it rank first, before
    reach."""
    iso = ctx.material.iso_group if ctx.material else None
    found: list[Candidate] = []
    problems: list[str] = []
    for pref, t in enumerate(types):
        search = build_search(t, step, size, feature, inputs, has_deep_step)
        if isinstance(search, str):
            problems.append(search)
            continue
        rows = await ctx.cached(
            ("tools", search.query, iso), lambda q=search.query: ctx.source.find_tools(q, iso)
        )
        ranking = search.ranking
        if not rows and search.fallback is not None:
            rows = await ctx.cached(
                ("tools", search.fallback, iso),
                lambda q=search.fallback: ctx.source.find_tools(q, iso),
            )
            ranking = "limit_max"
        partners = await _partners(ctx, rows, step, inputs)
        kind = cut_kind(step.operation)
        for row in rows:
            if not suits_hole(row, feature):
                continue
            needs = row.insert_interface is not None and (row.is_insert or row.is_holder)
            options = partners.get((row.is_insert, row.insert_interface), []) if needs else []
            if row.is_insert and row.insert_interface is not None and not options:
                continue  # an insert with no holder that fits this job
            options, entry_rank = _by_entry(options, hole, step.operation)
            options, reach_rank = _by_reach(options, bar_need, step.operation)
            longest = step.operation in BORE_OPS and bar_need is None
            partner = (
                min(options, key=lambda p: (*(longest_key(p) if longest else ()),
                                            *_partner_key(p, kind)))
                if options
                else None
            )  # fmt: skip
            status = worse(row.status, partner.status) if partner else row.status
            prefs = tie_prefs((row, partner), kind)
            key = (
                entry_rank,  # a bar that cannot enter the hole cannot cut at all
                reach_rank,
                rough_rank((row, partner), kind),  # roughing: a tough insert before status
                pref if longest else 0,  # the catalogue's type order before a longer bar
                *(longest_key(partner) if longest else (0, 0.0)),
                *rank_key(row, status, ranking, pref, prefs),
            )
            found.append(Candidate(row, partner, status, key))
    found.sort(key=lambda c: c.key)
    return found, problems


def suits_hole(row: ToolRow, feature: Feature) -> bool:
    """A tool listed for through holes only (a spiral-point tap) is used only when the part
    model says the hole is through: not for a blind hole, nor when it is not known."""
    return row.hole_type != "through" or feature.params.through is True


def _by_entry(options: list[ToolRow], hole: StartHole | None, operation: str):
    """B2: an internal step's bars - those whose minimum bore is at most the hole it starts
    from (rank 0), else those whose minimum bore is not known (1), else all (2). The hole not
    known, or no bar (an insert whose holder the catalogue does not give): 1 for all, so never
    ranked as entering. Not an internal step: no ranking (0)."""
    if hole is None or operation not in ID_OPS:
        return options, 0
    bars = [p for p in options if p.tool_type in INTERNAL_BARS]
    if not bars or hole.d is None:
        return options, 1
    enter = [p for p in bars if p.min_bore_mm is not None and p.min_bore_mm <= hole.d + 0.0005]
    if enter:
        return enter, 0
    unknown = [p for p in bars if p.min_bore_mm is None]
    return (unknown, 1) if unknown else (bars, 2)


def entry_finding(
    rows: tuple[ToolRow | None, ...], hole: StartHole | None
) -> tuple[str | None, bool]:
    """B2: (the review text of an internal step's bar and the hole it starts from, or None;
    True when the bar cannot enter it)."""
    if hole is None:
        return None, False
    bar = next((r for r in rows if r is not None and r.tool_type in INTERNAL_BARS), None)
    if bar is None:
        return None, False
    word = INTERNAL_BARS[bar.tool_type]
    if hole.d is None:
        known = (
            f"whether {word} {bar.tool_code} enters it is not checked (its minimum bore is "
            f"{bar.min_bore_basis})"
            if bar.min_bore_mm is not None
            else f"the catalogue gives no minimum bore for {word} {bar.tool_code}, so whether "
            "it enters is not checked"
        )
        return f"{cap(hole.words)}, so {known}. Check it.", False
    if bar.min_bore_mm is None:
        return (
            f"The catalogue gives no minimum bore for {word} {bar.tool_code}, so whether it "
            f"enters {hole.words} is not checked. Check it."
        ), False
    if bar.min_bore_mm > hole.d + 0.0005:
        return (
            f"No {word} that fits this step enters {hole.words}: the minimum bore of "
            f"{bar.tool_code} is {bar.min_bore_basis}. Make the hole larger first, or choose a "
            "smaller bar."
        ), True
    return None, False


def no_end_finding(bar: ToolRow | None) -> str:
    """B2: a boring step with no lathe end: its depth is not known (the longest bar is taken)."""
    if bar is None:
        return (
            "No boring bar is chosen, and the end this is bored from is not known, so how deep "
            "it goes is not known and the reach is not checked. Check it."
        )
    return (
        "The end this is bored from is not known, so how deep it goes is not known and the "
        f"reach of boring bar {bar.tool_code} is not checked. Check it."
    )


def _by_reach(options: list[ToolRow], need: float | None, operation: str):
    """B2: a boring step's bars - those that reach (rank 0), else those whose reach is not
    known (1), else all (2). No bar at all (an insert whose holder the catalogue does not give)
    is a reach not known (1): never ranked as reaching. No depth to reach: no ranking (0)."""
    if need is None or operation not in BORE_OPS:
        return options, 0
    bars = [p for p in options if p.tool_type == "BORING_BAR"]
    if not bars:
        return options, 1
    reach = [p for p in bars if p.reach_mm is not None and p.reach_mm >= need - 0.0005]
    if reach:
        return reach, 0
    unknown = [p for p in bars if p.reach_mm is None]
    return (unknown, 1) if unknown else (bars, 2)


def bar_finding(
    bar: ToolRow | None, end: str, need: float | None, why: str | None = None
) -> str | None:
    """B2: the review text of a boring step's bar and the depth it must reach, or None. why:
    why the depth is not used (sequencing.step_reach)."""
    why = why or UNKNOWN_DEPTH
    if bar is None:  # an insert whose holder is not chosen
        if need is None:
            return (
                f"No boring bar is chosen, and how deep this goes from the {end_label(end)} "
                f"{why}, so the reach is not checked. Check it."
            )
        return (
            f"No boring bar is chosen, so the reach is not checked against the {need:g} mm this "
            f"goes from the {end_label(end)}. Check it."
        )
    if need is None:
        return (
            f"How deep this goes from the {end_label(end)} {why}, so the reach of boring bar "
            f"{bar.tool_code} is not checked. Check it."
        )
    if bar.reach_mm is None:
        return (
            f"The catalogue gives no reach for boring bar {bar.tool_code}, so it is not checked "
            f"against the {need:g} mm this goes from the {end_label(end)}. Check it."
        )
    if bar.reach_mm < need - 0.0005:
        return (
            f"No boring bar that takes this insert reaches {need:g} mm from the "
            f"{end_label(end)}: {bar.tool_code} reaches {bar.reach_mm:g} mm ({bar.reach_basis}). "
            "Use a longer bar, or bore from the other end."
        )
    return None


def drill_depth_finding(step: PlannedOperation, turn: Turn | None) -> str | None:
    """B2: a lathe pre-drill whose depth from its end is not known or not trusted: its length
    is not checked."""
    if turn is None or not is_lathe_predrill(step) or turn[1] is not None:
        return None
    return (
        f"How deep this drill goes from the {end_label(turn[0])} {turn[2] or UNKNOWN_DEPTH}, "
        "so the drill's length is not checked. Check it."
    )


async def _partners(
    ctx: _Context, rows: list[ToolRow], step: PlannedOperation, inputs: FeatureInputs
):
    out: dict[tuple[bool, str], list[ToolRow]] = {}
    for is_insert in (True, False):
        interfaces = tuple(sorted({
            r.insert_interface for r in rows
            if r.insert_interface is not None and (r.is_insert if is_insert else r.is_holder)
        }))  # fmt: skip
        if not interfaces:
            continue
        iso = ctx.material.iso_group if ctx.material else None
        q = PartnerQuery(interfaces, want_holder=is_insert, iso_group=iso)
        if is_insert and step.operation in HOLDER_FOR_OP:
            q = replace(q, holder_types=HOLDER_FOR_OP[step.operation])
            D = inputs.facts.D
            if step.operation in ID_OPS and D is not None:
                bore = inputs.thread.tap_drill_cut_mm if inputs.thread else D
                q = replace(q, bore_upto=bore or D)
            if step.operation == "THREAD_TURN_ID" and D is not None:
                q = replace(q, thread_d_upto=D)
        partner_rows = await ctx.cached(("partners", q), lambda q=q: ctx.source.partner_rows(q))
        if q.bore_upto is not None:  # a minimum bore read from params (DMIN), not the column
            partner_rows = [p for p in partner_rows
                            if p.min_bore_mm is None or p.min_bore_mm <= q.bore_upto + 0.0005]  # fmt: skip
        for p in partner_rows:
            out.setdefault((is_insert, p.insert_interface), []).append(p)
    return out


def _choice(
    c: Candidate, substitute_for: str | None, book: RuleBook
) -> tuple[ToolChoice, PartnerChoice | None]:
    tool = ToolChoice(
        tool_code=c.row.tool_code,
        name=c.row.name,
        tool_type=c.row.tool_type,
        origin=c.row.origin,
        suitability=c.row.rating,
        substitute_for=substitute_for,
        type_name=book.type_name(c.row.tool_type),
        substitute_name=book.type_name(substitute_for) if substitute_for else None,
    )
    partner = (
        PartnerChoice(
            tool_code=c.partner.tool_code,
            name=c.partner.name,
            tool_type=c.partner.tool_type,
            status=c.partner.status,
        )
        if c.partner
        else None
    )
    return tool, partner


async def _match_step(
    ctx: _Context,
    step: PlannedOperation,
    feature: Feature,
    inputs: FeatureInputs,
    has_deep_step: bool,
    setup_kind: str | None = None,
    turn: Turn | None = None,
    hole: StartHole | None = None,
) -> PlannedOperation:
    """turn: (the end a turning step is planned from, how far it must reach, why not). hole:
    the hole an internal step starts from (lathe.start_hole)."""
    if turn is not None and is_lathe_predrill(step):
        step = step.model_copy(update={"reach_mm": turn[1]})  # B2: never an untrusted depth
    if step.operation == MANUAL_REVIEW:
        return _review(step, {}, [ReviewFinding(text="No tool: a person decides.")])
    size = size_step(
        step.size_rule, step.size_param, feature, inputs.facts, inputs.thread, ctx.book
    )
    update: dict = {"size_mm": size.size_mm, "size_basis": size.basis}
    if step.outsourced_by_default:
        return step.model_copy(update={**update, "status": "outsource"})
    if size.problem:
        finding = ReviewFinding(
            fact=size.missing, text=size.problem, effect=NO_SIZE if size.missing else None
        )
        return _review(step, update, [finding])

    # C1 (K4a): only tool types that fit the setup (a chamfer mill needs a milling spindle);
    # a preferred type that does not fit is replaced, and recorded as the one replaced
    fits = [t for t in ctx.book.tool_types_for(step.operation)
            if ctx.book.fits_setup(t, setup_kind)]  # fmt: skip
    allowed = tuple(fits)
    preferred = step.preferred_tool_type
    replaced = None
    if preferred and not ctx.book.fits_setup(preferred, setup_kind):
        preferred, replaced = (allowed[0] if allowed else None), preferred
    primary = (preferred,) if preferred else allowed
    others = tuple(t for t in allowed if t != preferred) if preferred else ()
    if not primary:
        filtered = bool(ctx.book.tool_types_for(step.operation)) or replaced is not None
        where = f" in a {setup_kind} setup" if filtered else ""
        text = (
            f"The tooling data lists no tool type for this operation{where}. Choose a tool by hand."
        )
        return _review(step, update, [ReviewFinding(text=text)])

    need = turn[1] if turn and step.operation in BORE_OPS else None
    found, problems = await _candidates(
        ctx, primary, step, size, feature, inputs, has_deep_step, need, hole
    )
    chosen, substitute_for = (found[0] if found else None), None
    tried = list(primary)
    other: list[Candidate] = []
    kind = cut_kind(step.operation)
    soft = chosen is not None and rough_rank((chosen.row, chosen.partner), kind) == 2
    if preferred and others and (chosen is None or chosen.status == "outsource" or soft):
        other, other_problems = await _candidates(
            ctx, others, step, size, feature, inputs, has_deep_step, need, hole
        )
        tried += others
        problems += other_problems
        if ctx.material and ctx.material.iso_group == HARD_GROUP:
            other = [c for c in other if c.row.rating != "unrated"]  # hardened part
        owned = [c for c in other if c.status != "outsource"]
        # key: (entry, reach, roughing, ...): as good a bar, and a tough insert
        tough = [c for c in other if c.key[2] < 2 and c.key[:2] <= chosen.key[:2]] if soft else []
        if tough:  # roughing: a tough insert of another type before a finishing one
            chosen, substitute_for = tough[0], preferred
        elif soft:
            pass  # no tougher insert of another type: the finding below
        elif owned:
            chosen, substitute_for = owned[0], preferred
        elif chosen is None and other:
            chosen, substitute_for = other[0], preferred

    if chosen is None:
        reason = (
            problems[0]
            if problems and len(problems) == len(tried)
            else (_no_tool_reason(step, size, tried, ctx.book))
        )
        drills = tuple(t for t in tried if t.startswith("DRILL"))
        if drills and size.size_mm is not None and not problems:
            largest = await ctx.cached(
                ("largest", drills), lambda: ctx.source.largest_drill(drills)
            )
            if largest and size.size_mm > largest[0]:
                reason += (
                    f" The largest catalogue drill is Ø{largest[0]:g} ({largest[1]}). {TUBE_HINT}"
                )
        fact = getattr(reason, "fact", None)
        finding = ReviewFinding(fact=fact, text=str(reason), effect=NO_TOOL if fact else None)
        return _review(step, update, [finding])

    findings = [ReviewFinding(text=size.caveat)] if size.caveat else []
    note = step.note
    if step.operation == "CHAMFER_EDGE" and setup_kind == "turning" and turn:
        chosen, text, why = _chamfer_choice(chosen, [*found, *other], feature, turn[0])
        if text:
            findings.append(ReviewFinding(text=text))
        if why:
            note = f"{note} {why}" if note else why
    if chosen.row.is_insert and chosen.row.insert_interface is None:
        findings.append(ReviewFinding(text=no_holder_text(chosen.row.tool_code)))
    entry, too_big = entry_finding((chosen.row, chosen.partner), hole)
    if entry:
        findings.append(ReviewFinding(text=entry))
    if step.operation in BORE_OPS:
        bar = next((r for r in (chosen.partner, chosen.row)
                    if r is not None and r.tool_type == "BORING_BAR"), None)  # fmt: skip
        if not turn:  # no lathe end: the longest bar is taken, its depth is not known
            findings.append(ReviewFinding(text=no_end_finding(bar)))
        elif text := bar_finding(bar, turn[0], turn[1], turn[2]):
            findings.append(ReviewFinding(text=text))
    if text := drill_depth_finding(step, turn):
        findings.append(ReviewFinding(text=text))
    ctx.chosen_dc[(feature.id, step.order_in_feature)] = chosen.row.dc_mm
    # B7: a type chosen because the rule's type does not fit the machine is no substitute
    tool, partner = _choice(chosen, None if replaced else substitute_for, ctx.book)
    if ctx.material is None:
        findings.append(
            ReviewFinding(
                fact="material group",
                text=fact_text("material group", feature.type),
                effect=NOT_CHECKED,
            )
        )
    status = chosen.status
    insert = next((r for r in (chosen.row, chosen.partner) if r is not None and r.is_insert), None)
    if kind == "rough" and (what := soft_insert(insert)):
        bar = (
            chosen.partner if chosen.partner and chosen.partner.tool_type == "BORING_BAR" else None
        )
        reaches = (
            need is not None
            and bar is not None
            and bar.reach_mm is not None
            and (bar.reach_mm >= need - 0.0005)
        )
        where = f"a boring bar that reaches {need:g} mm" if reaches else "this step"
        findings.append(ReviewFinding(text=(
            f"No insert for roughing (chipbreaker M or R, not cermet) in the catalogue fits "
            f"{where}, so {insert.tool_code}, {what}, is planned. Choose an insert for roughing."
        )))  # fmt: skip
        status = "needs_review"  # never ready with an insert that is not for roughing
    if too_big:
        status = "needs_review"  # never ready with a bar that cannot enter the hole
    return step.model_copy(update={
        **update, "status": status, "tool": tool, "partner": partner, "note": note,
        "review_reason": " ".join(f.text for f in findings) or None, "findings": findings,
    })  # fmt: skip


def _pair(c: Candidate) -> tuple[ToolRow, ToolRow] | None:
    """(insert, holder) of a candidate, or None when it is not an insert in a holder."""
    insert = next((r for r in (c.row, c.partner) if r is not None and r.is_insert), None)
    holder = next((r for r in (c.row, c.partner) if r is not None and r.is_holder), None)
    return (insert, holder) if insert is not None and holder is not None else None


def _chamfer_of(c: Candidate, feature: Feature, end: str) -> tuple[bool, str | None] | None:
    """B7: the chamfer check of a candidate (an insert in a holder); None: not one to check."""
    pair = _pair(c)
    if pair is None:
        return None
    insert, holder = pair
    return chamfer_check(
        feature, end, holder.tool_code, holder.kapr_deg, insert.tool_code, insert.insert_interface
    )


SWITCHED_ALL_WAYS = "Chosen so that it can cut this chamfer whichever way it faces."
SWITCHED_SOME_WAY = "Chosen because the first choice cannot cut this chamfer either way it faces."


def _chamfer_choice(chosen: Candidate, pool: list[Candidate], feature: Feature, end: str):
    """B7: (candidate, review text, note). Kept: the first choice when it cuts every reading.
    Else, of the candidates that can cut at least one reading (at the limit included), those of
    the best stock status (ready, waiting, outsource): the first (rank order) that cuts every
    reading, else the first, with the review text of the readings it cannot cut. So a waiting
    tool that cuts every reading never replaces a ready one that cuts some. None can cut any (or
    none can be checked): the first choice, with its review text."""
    first = _chamfer_of(chosen, feature, end)
    if first is None or first[0]:
        return chosen, None, None
    usable = []
    for c in pool:
        pair = _pair(c)
        cut = (
            readings_cut(feature, end, pair[1].kapr_deg, pair[0].insert_interface) if pair else None
        )
        if cut is not None and cut[0] > 0:
            usable.append(c)
    if not usable:
        return chosen, first[1], None
    best = min(STATUS_ORDER[c.status] for c in usable)
    same = [c for c in usable if STATUS_ORDER[c.status] == best]
    full = next((c for c in same if (_chamfer_of(c, feature, end) or (False,))[0]), None)
    if full is not None:
        return full, None, SWITCHED_ALL_WAYS if full is not chosen else None
    pick = same[0]
    note = None if pick is chosen else SWITCHED_SOME_WAY
    return pick, (_chamfer_of(pick, feature, end) or (False, None))[1], note


def picked_turning_texts(
    step: PlannedOperation,
    rows: tuple[ToolRow | None, ...],
    feature: Feature,
    setup_kind: str | None,
    turn: Turn | None,
) -> list[str]:
    """A tool picked by hand on a lathe, checked as `_match_step` checks the plan's: B7, can the
    insert in the holder cut the chamfer; B2, does the boring bar reach, is the depth known
    (no lathe end: not known)."""
    if step.operation in BORE_OPS and turn is None:
        bar = next((r for r in rows if r is not None and r.tool_type == "BORING_BAR"), None)
        return [no_end_finding(bar)]
    if setup_kind != "turning" or turn is None:
        return []
    end, need, why = turn
    operation = step.operation
    out: list[str] = []
    insert = next((r for r in rows if r is not None and r.is_insert), None)
    holder = next((r for r in rows if r is not None and r.is_holder), None)
    if operation == "CHAMFER_EDGE" and insert is not None and holder is not None:
        _, text = chamfer_check(feature, end, holder.tool_code, holder.kapr_deg,
                                insert.tool_code, insert.insert_interface)  # fmt: skip
        if text:
            out.append(text)
    if operation in BORE_OPS:
        bar = next((r for r in rows if r is not None and r.tool_type == "BORING_BAR"), None)
        if text := bar_finding(bar, end, need, why):
            out.append(text)
    if text := drill_depth_finding(step, turn):
        out.append(text)
    return out


def no_holder_text(code: str) -> str:
    return (
        f"The catalogue does not say which holder takes insert {code}, so no holder was "
        "chosen. Choose the holder by hand."
    )


def _review(step: PlannedOperation, update: dict, findings: list[ReviewFinding]):
    """The step needs review: its findings, and their texts as its review reason."""
    return step.model_copy(update={
        **update, "status": "needs_review", "findings": findings,
        "review_reason": " ".join(f.text for f in findings),
    })  # fmt: skip


@dataclass(frozen=True)
class StepOptions:
    tool_types: tuple[str, ...]
    size: StepSize | None
    options: list[tuple[ToolChoice, PartnerChoice | None, str]]  # tool, partner, status
    problems: list[str]


async def step_options(
    source: ToolSource,
    book: RuleBook,
    material: MaterialGroup | None,
    step: PlannedOperation,
    feature: Feature,
    inputs: FeatureInputs,
    has_deep_step: bool,
    setup_kind: str | None,
    limit: int,
    turn: Turn | None = None,
    hole: StartHole | None = None,
) -> StepOptions:
    """Phase E (tool picker): the tools Phase B's search finds for the step, best first, as
    `_match_step` ranks them: the types that fit the setup, the preferred one first (C1: or the
    first fitting type in its place), then owned tools of the other types, then the rest. The
    first option is the one the plan would pick now (B7: on a lathe, a chamfer's first is the
    one that can cut it whichever way it faces, from the end in `turn`). No sized search possible: no options and
    the reason (the user can still enter any catalogue code; Phase D checks it)."""
    if step.operation == MANUAL_REVIEW:
        return StepOptions((), None, [], ["No tool: a person decides."])
    size = size_step(step.size_rule, step.size_param, feature, inputs.facts, inputs.thread, book)
    fits = tuple(t for t in book.tool_types_for(step.operation) if book.fits_setup(t, setup_kind))
    if size.problem:
        return StepOptions(fits, size, [], [size.problem])
    preferred = step.preferred_tool_type
    if preferred and not book.fits_setup(preferred, setup_kind):
        preferred = fits[0] if fits else None
    primary = (preferred,) if preferred else fits
    others = tuple(t for t in fits if t != preferred) if preferred else ()
    if not primary:
        return StepOptions(
            fits,
            size,
            [],
            [("The tooling data lists no tool type for this operation that fits the setup.")],
        )
    ctx = _Context(source=source, book=book, material=material, cache={}, machines={})
    if turn is not None and is_lathe_predrill(step):
        step = step.model_copy(update={"reach_mm": turn[1]})
    need = turn[1] if turn is not None and step.operation in BORE_OPS else None
    end = turn[0] if turn is not None else None
    first, problems = await _candidates(
        ctx, primary, step, size, feature, inputs, has_deep_step, need, hole
    )
    rest, more = await _candidates(
        ctx, others, step, size, feature, inputs, has_deep_step, need, hole
    )
    owned = [c for c in rest if c.status != "outsource"]
    if first and first[0].status != "outsource":
        ordered = [*first, *owned]
    else:  # _match_step: an owned tool of another type beats an outsourced preferred one
        ordered = [*owned, *first]
    ordered += [c for c in rest if c.status == "outsource"]
    if ordered and step.operation == "CHAMFER_EDGE" and setup_kind == "turning" and end:
        chosen, _, _ = _chamfer_choice(ordered[0], ordered, feature, end)
        if chosen is not ordered[0]:
            ordered = [chosen, *(c for c in ordered if c is not chosen)]
    seen: set[tuple] = set()
    out: list[tuple[ToolChoice, PartnerChoice | None, str]] = []
    for c in ordered:
        key = (c.row.tool_code, c.partner.tool_code if c.partner else None)
        if key in seen:
            continue
        seen.add(key)
        substitute = preferred if preferred and c.row.tool_type != preferred else None
        if step.preferred_tool_type and step.preferred_tool_type != preferred:
            substitute = None  # B7: replaced to fit the machine, not for a missing tool
        tool, partner = _choice(c, substitute, book)
        out.append((tool, partner, c.status))
        if len(out) == limit:
            break
    return StepOptions(fits, size, out, [str(p) for p in [*problems, *more]] if not out else [])


# ── B2: rough boring where the drill leaves more than the method allows ──────────
async def _rough_needs(
    ctx: _Context, features: list[FeatureOperations], by_id: dict[str, Feature]
) -> dict[str, str]:
    """Every bore a lathe pre-drill serves (the drills matched): rough boring is required when
    the drill (own or shared) is more than PRE_DRILL_WINDOW_MM under the bore's own pre-drill
    size, or no drill within that window was found. Feature id -> why, in words (the stock
    left)."""
    book = ctx.book
    types = tuple(t for t in book.tool_types_for("DRILL_LATHE")
                  if t.startswith("DRILL") and book.fits_setup(t, "turning"))  # fmt: skip
    largest = await ctx.cached(("largest", types), lambda: ctx.source.largest_drill(types))
    index = {fo.feature_id: i for i, fo in enumerate(features)}
    needs: dict[str, str] = {}  # feature id -> why
    for fo in features:
        for d in fo.operations:
            if not is_lathe_predrill(d) or d.size_mm is None:
                continue
            dc = ctx.chosen_dc.get((fo.feature_id, d.order_in_feature)) if d.tool else None
            for fid in d.feature_ids:
                member = features[index[fid]] if fid in index else None
                feature = by_id.get(fid)
                rule_step = own_predrill(book, member.rule_id) if member else None
                bore = bore_of(feature, book, ctx.material) if feature else None
                if rule_step is None or bore is None:
                    continue
                target = round(bore[0] - 2 * (rule_step.size_param or 0.0), 1)
                if dc is not None and dc >= target - PRE_DRILL_WINDOW_MM - 0.0005:
                    continue
                if dc is None and d.status != "needs_review":
                    continue
                needs[fid] = stock_words(
                    bore[0], bore[1], rule_step.size_param or 0.0, dc,
                    largest[0] if largest else None, target, PRE_DRILL_WINDOW_MM,
                )  # fmt: skip
    return needs


def _with_rough(book: RuleBook, fo: FeatureOperations, feature: Feature, why: str):
    """Rough boring made required (an optional step) or added (the method has none), said on
    the step; not matched (match_tools matches it with the other steps)."""
    steps = list(fo.operations)
    rough = next((i for i, s in enumerate(steps) if s.operation == "TURN_ID_ROUGH"), None)
    if rough is not None:
        s = steps[rough]
        if not s.optional:
            return fo
        text = f"Not optional here: {why}."
        steps[rough] = s.model_copy(
            update={"optional": False, "note": f"{text} {s.note}" if s.note else text}
        )
        return fo.model_copy(update={"operations": steps})
    template = rough_template(book, feature.type)
    drill = own_predrill(book, fo.rule_id)
    if template is None or drill is None:
        return fo
    at = drill.seq + 1
    steps = [
        s.model_copy(update={"order_in_feature": s.order_in_feature + 1})
        if s.order_in_feature >= at
        else s
        for s in steps
    ]
    steps.append(rough_step(book, template, fo.feature_id, at, why))
    steps.sort(key=lambda s: s.order_in_feature)
    return fo.model_copy(update={"operations": steps})


def _hole(
    ctx: _Context,
    fo: FeatureOperations,
    step: PlannedOperation,
    feature: Feature,
    features: list[FeatureOperations],
) -> StartHole | None:
    """B2: the hole an internal step of a plan being made starts from (lathe.start_hole)."""
    if step.operation not in ID_OPS:
        return None
    drill = None
    for other in features:
        d = next(
            (
                s
                for s in other.operations
                if is_lathe_predrill(s) and fo.feature_id in s.feature_ids
            ),
            None,
        )
        if d is not None:
            dc = ctx.chosen_dc.get((other.feature_id, d.order_in_feature)) if d.tool else None
            drill = (d.tool.tool_code if d.tool else None, dc)
            break
    passes = [Pass(s.operation, s.order_in_feature, s.optional, s.size_mm) for s in fo.operations]
    bore = bore_of(feature, ctx.book, ctx.material)
    rule_step = own_predrill(ctx.book, fo.rule_id)
    stock = rule_step.size_param if rule_step else None
    return start_hole(step.operation, step.order_in_feature, passes, drill,
                      bore[0] if bore else None, stock)  # fmt: skip


def _no_tool_reason(
    step: PlannedOperation, size: StepSize, tried: list[str], book: RuleBook
) -> str:
    searched = "; ".join(lower(book.type_name(t)) for t in tried)
    if step.size_rule in PRE_DRILL_RULES:
        low = size.size_mm - PRE_DRILL_WINDOW_MM
        return (
            f"There is no drill from Ø{low:g} to Ø{size.size_mm:g} in the catalogue. "
            f"Searched: {searched}."
        )
    sized = f" for {size.size_mm:g} mm" if size.size_mm is not None else ""
    return f"There is no tool{sized} in the catalogue. Searched: {searched}."


async def saved_hole(
    source: ToolSource,
    steps: list,
    step,
    feature: Feature,
    rule_id: str | None,
    book: RuleBook,
    material: MaterialGroup | None,
) -> StartHole | None:
    """B2: the hole an internal step of a saved plan starts from (its steps now, edits and
    deletions included; the drill's Ø read from the catalogue), for the tool picker and a
    tool picked by hand."""
    if step.operation not in ID_OPS:
        return None
    fid = step.feature_ids[0]
    d = next((s for s in steps if is_lathe_predrill(s) and fid in s.feature_ids), None)
    drill = None
    if d is not None:
        code = d.tool.tool_code if d.tool else None
        found = await source.tool(code, material.iso_group if material else None) if code else None
        drill = (code, found[0].dc_mm if found else None)
    passes = [Pass(s.operation, s.order_in_feature, s.optional, s.size_mm)
              for s in steps if s.feature_ids[0] == fid]  # fmt: skip
    bore = bore_of(feature, book, material)
    rule_step = own_predrill(book, rule_id)
    return start_hole(step.operation, step.order_in_feature, passes, drill,
                      bore[0] if bore else None, rule_step.size_param if rule_step else None)  # fmt: skip


async def match_tools(
    result: OperationsResult,
    part: PartFeatures,
    book: RuleBook,
    material: MaterialGroup | None,
    source: ToolSource,
    availability_as_of=None,
) -> OperationsResult:
    """Phase B on a Phase A result: every step sized, matched and given a status."""
    ctx = _Context(source=source, book=book, material=material, cache={}, machines={})
    features_by_id = {f.id: f for f in part.features}
    kinds = step_kinds(result, part)
    ends = turning_ends(result, part)
    machine_gaps: dict[str, list[str]] = {}
    unverified: dict[str, list[str]] = {}

    def turn_of(fo: FeatureOperations, step: PlannedOperation) -> Turn | None:
        if kinds.get((fo.feature_id, step.order_in_feature)) != "turning":
            return None
        end = ends.get(fo.feature_id, (None, None))[0]
        served = [features_by_id[f] for f in step.feature_ids if f in features_by_id]
        return (end, *step_reach(served, end, part)) if end else None

    async def match(fo: FeatureOperations, step: PlannedOperation, hole=None) -> PlannedOperation:
        feature = features_by_id[fo.feature_id]
        inputs = feature_inputs(feature, book.threads, material)
        has_deep = any(o.operation == "DRILL_DEEP" for o in fo.operations)
        kind = kinds.get((fo.feature_id, step.order_in_feature))
        return await _match_step(
            ctx, step, feature, inputs, has_deep, kind, turn_of(fo, step), hole
        )

    # B2: the lathe drills first; whether rough boring is needed, and the hole each internal
    # step starts from, follow from them
    drills: dict[tuple[str, int], PlannedOperation] = {}
    for fo in result.features:
        for s in fo.operations:
            if is_lathe_predrill(s):
                drills[(fo.feature_id, s.order_in_feature)] = await match(fo, s)
    drilled = [
        fo.model_copy(
            update={
                "operations": [
                    drills.get((fo.feature_id, s.order_in_feature), s) for s in fo.operations
                ]
            }
        )
        for fo in result.features
    ]
    needs = await _rough_needs(ctx, drilled, features_by_id)
    drilled = [
        _with_rough(book, fo, features_by_id[fo.feature_id], needs[fo.feature_id])
        if fo.feature_id in needs
        else fo
        for fo in drilled
    ]
    kinds = step_kinds(result.model_copy(update={"features": drilled}), part)  # an added step

    out_features: list[FeatureOperations] = []
    for fo in drilled:
        steps: list[PlannedOperation] = []
        for step in fo.operations:
            if is_lathe_predrill(step) and (fo.feature_id, step.order_in_feature) in drills:
                matched = step  # matched above
            else:
                done = fo.model_copy(update={"operations": [*steps, *fo.operations[len(steps) :]]})
                hole = _hole(ctx, done, step, features_by_id[fo.feature_id], drilled)
                matched = await match(fo, step, hole)
            steps.append(matched)
            where = fo.feature_id
            if step.outsourced_by_default or step.operation == MANUAL_REVIEW:
                continue
            machines = await ctx.cached(
                ("machines", step.operation), lambda op=step.operation: source.owned_machines(op)
            )
            if not machines:
                machine_gaps.setdefault(step.operation, []).append(where)
            elif all(origin == "user_entered" for _, origin in machines):
                unverified.setdefault(step.operation, []).append(where)
        findings = findings_of(fo)
        reasons = compose(findings, steps)
        out_features.append(
            fo.model_copy(update={"operations": steps, "review_reasons": reasons,
                                  "findings": findings, "needs_review": bool(reasons)})
        )  # fmt: skip
    warnings = [
        f"No machine owned in shop {source.shop_code} can do "
        f"{lower(book.operation_types[op].name)}. Needed for: {joined(where)}."
        for op, where in machine_gaps.items()
    ] + [
        f"{cap(book.operation_types[op].name)} can only be done on machines entered by users, "
        f"whose specs are not checked. Needed for: {joined(where)}."
        for op, where in unverified.items()
    ]
    return result.model_copy(update={
        "features": out_features, "shop_code": source.shop_code,
        "availability_as_of": availability_as_of, "warnings": warnings,
    })  # fmt: skip
