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
treated as the preferred one), and the tool records the rule's preferred type in
`substitute_for`. CHAMFER_EDGE inserts take an external turning holder.

Not as the reference resolver (listed in the build notes):
- a partner (an insert for a holder, a holder for an insert) is checked for the material like
  the tool itself: never not_recommended, first_choice before unrated before good_choice (the
  reference picks partners by stock only, e.g. a P25 face-mill insert for grey cast iron);
- ties (same status, type preference, origin, suitability, size) are broken by preferences,
  then the lower tool code (the reference leaves them to the database's row order):
  turning inserts by chipbreaker (roughing operations R, M, F; finishing F, M, R; by the
  operation code's _ROUGH / _FINISH), lathe holders by hand (R, N, L). They come after status,
  so they never turn an owned tool into outsource. A roughing step left with an F insert gets
  the note "take light cuts" (its status is unchanged).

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
from app.services.process_plan.inputs import FeatureInputs, feature_inputs
from app.services.process_plan.operations import MANUAL_REVIEW
from app.services.process_plan.rulebook import MaterialGroup, MetricThread, RuleBook
from app.services.process_plan.sequencing import step_kinds
from app.services.process_plan.sizing import PRE_DRILL_RULES, StepSize, size_step
from app.services.process_plan.wording import (
    LIGHT_CUTS_NOTE,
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
        depth = feature.params.depth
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
) -> tuple[list[Candidate], list[str]]:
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
            needs = row.insert_interface is not None and (row.is_insert or row.is_holder)
            options = partners.get((row.is_insert, row.insert_interface), []) if needs else []
            if row.is_insert and row.insert_interface is not None and not options:
                continue  # an insert with no holder that fits this job
            partner = min(options, key=lambda p: _partner_key(p, kind)) if options else None
            status = worse(row.status, partner.status) if partner else row.status
            prefs = tie_prefs((row, partner), kind)
            found.append(
                Candidate(row, partner, status, rank_key(row, status, ranking, pref, prefs))
            )
    found.sort(key=lambda c: c.key)
    return found, problems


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
) -> PlannedOperation:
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

    found, problems = await _candidates(ctx, primary, step, size, feature, inputs, has_deep_step)
    chosen, substitute_for = (found[0] if found else None), None
    tried = list(primary)
    if preferred and others and (chosen is None or chosen.status == "outsource"):
        other, other_problems = await _candidates(
            ctx, others, step, size, feature, inputs, has_deep_step
        )
        tried += others
        problems += other_problems
        owned = [c for c in other if c.status != "outsource"]
        if owned:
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

    tool, partner = _choice(chosen, replaced or substitute_for, ctx.book)
    findings = [ReviewFinding(text=size.caveat)] if size.caveat else []
    if chosen.row.is_insert and chosen.row.insert_interface is None:
        findings.append(ReviewFinding(text=no_holder_text(chosen.row.tool_code)))
    if ctx.material is None:
        findings.append(
            ReviewFinding(
                fact="material group",
                text=fact_text("material group", feature.type),
                effect=NOT_CHECKED,
            )
        )
    note = step.note
    insert = next((r for r in (chosen.row, chosen.partner) if r is not None and r.is_insert), None)
    if cut_kind(step.operation) == "rough" and insert and insert.chipbreaker_class == "F":
        note = with_light_cuts(note)  # advice, not review
    return step.model_copy(update={
        **update, "status": chosen.status, "tool": tool, "partner": partner, "note": note,
        "review_reason": " ".join(f.text for f in findings) or None, "findings": findings,
    })  # fmt: skip


def no_holder_text(code: str) -> str:
    return (
        f"The catalogue does not say which holder takes insert {code}, so no holder was "
        "chosen. Choose the holder by hand."
    )


def with_light_cuts(note: str | None) -> str:
    return f"{note} {LIGHT_CUTS_NOTE}" if note else LIGHT_CUTS_NOTE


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
) -> StepOptions:
    """Phase E (tool picker): the tools Phase B's search finds for the step, best first, as
    `_match_step` ranks them: the types that fit the setup, the preferred one first (C1: or the
    first fitting type in its place), then owned tools of the other types, then the rest. The
    first option is the one the plan would pick now. No sized search possible: no options and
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
    first, problems = await _candidates(ctx, primary, step, size, feature, inputs, has_deep_step)
    rest, more = await _candidates(ctx, others, step, size, feature, inputs, has_deep_step)
    owned = [c for c in rest if c.status != "outsource"]
    if first and first[0].status != "outsource":
        ordered = [*first, *owned]
    else:  # _match_step: an owned tool of another type beats an outsourced preferred one
        ordered = [*owned, *first]
    ordered += [c for c in rest if c.status == "outsource"]
    seen: set[tuple] = set()
    out: list[tuple[ToolChoice, PartnerChoice | None, str]] = []
    for c in ordered:
        key = (c.row.tool_code, c.partner.tool_code if c.partner else None)
        if key in seen:
            continue
        seen.add(key)
        substitute = preferred if preferred and c.row.tool_type != preferred else None
        if step.preferred_tool_type and step.preferred_tool_type != preferred:
            substitute = step.preferred_tool_type  # C1: the rule's type, replaced
        tool, partner = _choice(c, substitute, book)
        out.append((tool, partner, c.status))
        if len(out) == limit:
            break
    return StepOptions(fits, size, out, [str(p) for p in [*problems, *more]] if not out else [])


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
    machine_gaps: dict[str, list[str]] = {}
    unverified: dict[str, list[str]] = {}
    out_features: list[FeatureOperations] = []
    for fo in result.features:
        feature = features_by_id[fo.feature_id]
        inputs = feature_inputs(feature, book.threads, material)
        has_deep = any(o.operation == "DRILL_DEEP" for o in fo.operations)
        steps = []
        for step in fo.operations:
            matched = await _match_step(
                ctx, step, feature, inputs, has_deep,
                kinds.get((fo.feature_id, step.order_in_feature)),
            )  # fmt: skip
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
