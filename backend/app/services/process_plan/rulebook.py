"""
Module 4, Phase A: the tooling rule book and how a rule is chosen for a feature.

The rules are rows of the tooling database (feature_operation_rules, rule_operations,
operation_types, metric_threads), loaded by repository.py; nothing about which operations a
feature needs is written in this code. Rules of a feature type are tried in priority order
(lowest first) and the FIRST rule whose conditions all hold wins (schema comment in
app/db/sql/001_tooling_reference.sql).

Each condition gives the same answer as the Module 3 reference resolver
(tools/tooling_db/resolve_feature.py, `Resolver.holds`), including for a value that is not
known (an unknown diameter fails `dia_max`; an unknown depth passes `depth_ratio_max`).
Decided for Module 4 (decision 1B): when a rule's outcome depended on an unknown value -
every known condition of the rule holds and at least one condition could not be checked -
the feature is marked "needs review" with the reason. The rule choice itself is unchanged.

Missing-value meaning (decided with the team):
- Unknown, flagged as above: sizes and facts of the part (diameter or thread size, depth,
  through / blind, width, thread pitch and series, material group and hardness).
- Not unknown: a missing Ra or flatness means the drawing asks for no such requirement (as a
  missing tolerance means IT 12); the rule needing it simply does not apply.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Rule:
    rule_id: str
    feature_type: str
    priority: int
    conditions: dict
    description: str


@dataclass(frozen=True)
class RuleStep:
    rule_id: str
    seq: int
    operation: str
    preferred_tool_type: str | None
    size_rule: str
    size_param: float | None
    optional: bool
    note: str | None


@dataclass(frozen=True)
class OperationType:
    operation: str
    name: str
    machine_kind: str
    outsourced_by_default: bool


@dataclass(frozen=True)
class MetricThread:
    """A metric_threads row; or (B1, 24 Dec 2026) an inch thread read from its designation
    (inputs.inch_thread): `tpi` set, sizes from formulas, not from a table."""

    designation: str
    nominal_d_mm: float
    pitch_mm: float
    series: str
    tap_drill_cut_mm: float | None = None
    tap_drill_form_mm: float | None = None
    tpi: float | None = None  # inch threads only: threads per inch, as written

    @property
    def inch(self) -> bool:
        return self.tpi is not None


@dataclass(frozen=True)
class OperationToolType:
    """A tool type that can do an operation (operation_tool_types); 1 = preferred."""

    operation: str
    tool_type: str
    preference: int


@dataclass(frozen=True)
class FastenerHole:
    """ISO 273 clearance holes and ISO 4762 counterbores for one screw size (fastener_holes)."""

    thread: str
    clearance_medium_mm: float | None
    cbore_dia_mm: float | None


@dataclass(frozen=True)
class ReamAllowance:
    """Stock to leave for reaming above dia_over_mm up to dia_upto_mm (ream_allowances)."""

    dia_over_mm: float
    dia_upto_mm: float
    material_scope: str
    allowance_min_mm: float
    allowance_max_mm: float


@dataclass(frozen=True)
class MaterialGroup:
    """The part material's tooling `materials` row (only what the rules read)."""

    material_code: str
    iso_group: str
    hardness_hrc_typ: int | None


class RuleBook:
    """The rules, their steps, the operation types and the sizing tables (metric threads,
    fastener holes, ream allowances), indexed. Built from rows in any order; the order of
    rules and steps comes from priority and seq only, so the same rows always give the same
    plan."""

    def __init__(
        self,
        rules: Iterable[Rule],
        steps: Iterable[RuleStep],
        operation_types: Iterable[OperationType],
        threads: Iterable[MetricThread],
        fastener_holes: Iterable[FastenerHole] = (),
        ream_allowances: Iterable[ReamAllowance] = (),
        operation_tool_types: Iterable[OperationToolType] = (),
        tool_type_kinds: dict[str, str] | None = None,
        tool_type_names: dict[str, str] | None = None,
        iso_group_names: dict[str, str] | None = None,
    ) -> None:
        self.operation_types = {o.operation: o for o in operation_types}
        # tool_types.machine_kind (milling / turning / both): which setups a tool type fits
        self.tool_type_kinds = dict(tool_type_kinds or {})
        self.tool_type_names = dict(tool_type_names or {})  # tool_types.name, for the wording
        self.iso_group_names = dict(iso_group_names or {})  # iso_material_groups.name, wording
        self.threads = tuple(sorted(threads, key=lambda t: t.designation))
        self.fastener_holes = {h.thread: h for h in fastener_holes}
        self.ream_allowances = tuple(
            sorted(ream_allowances, key=lambda r: (r.material_scope, r.dia_over_mm))
        )
        by_op: dict[str, list[OperationToolType]] = {}
        for o in operation_tool_types:
            by_op.setdefault(o.operation, []).append(o)
        self._tool_types = {
            op: tuple(o.tool_type for o in sorted(os_, key=lambda o: (o.preference, o.tool_type)))
            for op, os_ in by_op.items()
        }
        by_type: dict[str, list[Rule]] = {}
        rule_ids = set()
        for r in rules:
            by_type.setdefault(r.feature_type, []).append(r)
            rule_ids.add(r.rule_id)
        self._rules = {
            t: tuple(sorted(rs, key=lambda r: (r.priority, r.rule_id))) for t, rs in by_type.items()
        }
        by_rule: dict[str, list[RuleStep]] = {}
        for s in steps:
            if s.rule_id not in rule_ids:
                raise ValueError(f"rule step {s.rule_id}/{s.seq} belongs to no rule")
            if s.operation not in self.operation_types:
                raise ValueError(f"rule step {s.rule_id}/{s.seq}: unknown operation {s.operation}")
            by_rule.setdefault(s.rule_id, []).append(s)
        self._steps = {r: tuple(sorted(ss, key=lambda s: s.seq)) for r, ss in by_rule.items()}

    def rules_for(self, feature_type: str) -> tuple[Rule, ...]:
        return self._rules.get(feature_type, ())

    def every_rule(self) -> tuple[Rule, ...]:
        """Every rule: by feature type, then priority."""
        return tuple(r for t in sorted(self._rules) for r in self._rules[t])

    def steps_for(self, rule_id: str) -> tuple[RuleStep, ...]:
        return self._steps.get(rule_id, ())

    def tool_types_for(self, operation: str) -> tuple[str, ...]:
        """The tool types the database allows for an operation, preferred first."""
        return self._tool_types.get(operation, ())

    def fits_setup(self, tool_type: str, setup_kind: str | None) -> bool:
        """A tool type can be used in a turning / milling setup when its machine kind is that
        kind or both (C1, K4a). Any other setup, or a type with no kind: no limit."""
        if setup_kind not in ("turning", "milling"):
            return True
        return self.tool_type_kinds.get(tool_type, "both") in (setup_kind, "both")

    def key(self) -> tuple:
        """Everything the book holds, in a fixed order (for comparing two books)."""
        return (
            tuple(sorted(self.operation_types.items())),
            self.threads,
            tuple(sorted(self.fastener_holes.items())),
            self.ream_allowances,
            tuple(sorted(self._tool_types.items())),
            tuple(sorted(self._rules.items())),
            tuple(sorted(self._steps.items())),
            tuple(sorted(self.tool_type_kinds.items())),
            tuple(sorted(self.tool_type_names.items())),
            tuple(sorted(self.iso_group_names.items())),
        )

    def type_name(self, tool_type: str) -> str:
        """A tool type's name (tool_types.name); the code when the book has none."""
        return self.tool_type_names.get(tool_type, tool_type)


# ── conditions ───────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Facts:
    """What the conditions read for one feature (None = not known / no requirement)."""

    D: float | None
    D_name: str  # how an unknown D is named in a reason: "diameter" or "thread size"
    depth: float | None
    it_grade: int
    ra: float | None
    through: bool | None
    width: float | None
    flatness: float | None
    pitch: float | None
    series: str | None
    iso_group: str | None
    hardness_hrc: int | None

    @property
    def depth_ratio(self) -> float | None:
        return self.depth / self.D if self.depth is not None and self.D else None


# A check gives the reference resolver's answer and the names of the inputs it lacked.
Check = Callable[[object, Facts], tuple[bool, list[str]]]


def _missing(**named) -> list[str]:
    return [name for name, value in named.items() if value is None]


def _dia(f: Facts) -> list[str]:
    return [f.D_name] if f.D is None else []


def _ratio(f: Facts) -> list[str]:
    return (["depth"] if f.depth is None else []) + _dia(f)


def _thread(f: Facts, value) -> list[str]:
    return ["thread size"] if value is None else []


CHECKS: dict[str, Check] = {
    "dia_min": lambda v, f: (f.D is not None and f.D >= v, _dia(f)),
    "dia_max": lambda v, f: (f.D is not None and f.D <= v, _dia(f)),
    "depth_ratio_min": lambda v, f: (f.depth_ratio is not None and f.depth_ratio >= v, _ratio(f)),
    "depth_ratio_max": lambda v, f: (f.depth_ratio is None or f.depth_ratio <= v, _ratio(f)),
    "it_min": lambda v, f: (f.it_grade >= v, []),
    "it_max": lambda v, f: (f.it_grade <= v, []),
    # no Ra / flatness = no requirement: the rule does not apply, nothing is unknown
    "ra_min": lambda v, f: (f.ra is not None and f.ra >= v, []),
    "ra_max": lambda v, f: (f.ra is not None and f.ra <= v, []),
    "flatness_min": lambda v, f: (f.flatness is not None and f.flatness >= v, []),
    "flatness_max": lambda v, f: (f.flatness is not None and f.flatness <= v, []),
    "through": lambda v, f: (f.through is v, _missing(**{"through or blind": f.through})),
    "thread_series": lambda v, f: (f.series == v, _thread(f, f.series)),
    "pitch_min": lambda v, f: (f.pitch is not None and f.pitch >= v, _thread(f, f.pitch)),
    "pitch_max": lambda v, f: (f.pitch is not None and f.pitch <= v, _thread(f, f.pitch)),
    "iso_groups": lambda v, f: (
        f.iso_group is not None and f.iso_group in v,
        _missing(**{"material group": f.iso_group}),
    ),
    "iso_groups_not": lambda v, f: (
        f.iso_group is not None and f.iso_group not in v,
        _missing(**{"material group": f.iso_group}),
    ),
    "hardness_hrc_min": lambda v, f: (
        (f.hardness_hrc or 0) >= v,
        _missing(**{"material hardness": f.hardness_hrc}),
    ),
    "width_min": lambda v, f: (
        (f.width if f.width is not None else 0) >= v,
        _missing(width=f.width),
    ),
    "width_max": lambda v, f: (
        (f.width if f.width is not None else 1e9) <= v,
        _missing(width=f.width),
    ),
}


@dataclass(frozen=True)
class Skipped:
    """A rule checked without a fact it needs. held: it holds anyway (so it is the rule
    used); conditions: its conditions that need the fact."""

    fact: str
    rule: Rule
    held: bool
    conditions: dict


@dataclass
class RuleChoice:
    rule: Rule | None
    reasons: list[str] = field(default_factory=list)
    # the rules checked without a fact they need, in priority order
    missing: list[Skipped] = field(default_factory=list)


def choose_rule(rules: tuple[Rule, ...], facts: Facts) -> RuleChoice:
    """The first rule (in the given priority order) whose conditions all hold, and the
    reasons a person should check the choice."""
    choice = RuleChoice(rule=None)
    for rule in rules:
        unknown_keys = sorted(k for k in rule.conditions if k not in CHECKS)
        if unknown_keys:
            choice.reasons.append(
                f"The method “{rule.description}” has a condition this program cannot read "
                f"({', '.join(unknown_keys)}), so it was not used. Report this to whoever "
                "maintains the tooling data."
            )
            continue
        results = {k: CHECKS[k](v, facts) for k, v in sorted(rule.conditions.items())}
        holds = all(ok for ok, _ in results.values())
        missing: list[str] = []
        for _, names in results.values():
            missing += [n for n in names if n not in missing]
        known_hold = all(ok for ok, names in results.values() if not names)
        if missing and known_hold:
            choice.missing += [
                Skipped(
                    name,
                    rule,
                    holds,
                    {k: rule.conditions[k] for k, (_, names) in results.items() if name in names},
                )
                for name in missing
            ]
        if holds:
            choice.rule = rule
            return choice
    return choice
