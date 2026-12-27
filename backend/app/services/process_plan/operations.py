"""
Module 4, Phase A: from a confirmed part model to the operations each feature needs.

Pure functions: the rule book and the material come in as arguments (repository.py loads
them), so the same part model and rule book always give the same result.

- Every feature of the part model appears in the result, in the part model's order. A
  feature no rule matches is kept with no operations and "needs review" (never dropped).
- A rule whose step is MANUAL_REVIEW (the tooling's "no rule matched: a person decides",
  e.g. HOLE-999) also marks the feature "needs review".
- Operations are the rule's steps, in rule order (`order_in_feature` = rule_operations.seq),
  optional steps included and marked. A feature with quantity 4 (4X) has one set of
  operations, not four. Nothing is sized or matched to a tool here (Phase B).
- Wording (23 Dec 2026): the review reasons are findings, one per missing fact, naming every
  rule the fact kept out or let in (wording.compose); the step notes are in plain words.
"""

import uuid

from app.schemas.part_model import Feature, PartFeatures
from app.schemas.process_plan import (
    FeatureOperations,
    OperationsResult,
    PlannedOperation,
    ReviewFinding,
)
from app.services.process_plan.inputs import feature_inputs
from app.services.process_plan.rulebook import MaterialGroup, Rule, RuleBook, Skipped, choose_rule
from app.services.process_plan.wording import (
    compose,
    fact_parts,
    if_known,
    lower,
    noun,
    plain_note,
    with_article,
)

MANUAL_REVIEW = "MANUAL_REVIEW"  # tooling operation_types: "No rule matched: a person must decide"


def missing_findings(
    missing: list[Skipped],
    feature: Feature,
    book: RuleBook,
    used: Rule | None,
    d: float | None = None,
) -> list[ReviewFinding]:
    """One finding per missing fact, with the rules it kept out and let in, and (wording,
    24 Dec 2026) what is planned without it and what would change once it is known."""
    out: dict[str, ReviewFinding] = {}
    for s in missing:
        f = out.setdefault(s.fact, ReviewFinding(fact=s.fact, text=""))
        (f.used if s.held else f.not_used).append(s.rule.description)
    for fact, f in out.items():
        head, tail = fact_parts(fact, feature.type, feature.params.thread_designation)
        same = [s for s in missing if s.fact == fact]
        known = if_known(book, used, same, feature.type, head, tail, d)
        f.text = known or f"{head}. {tail}"
        f.if_known = known
    return list(out.values())


def depth_reasons(feature: Feature) -> list[str]:
    """A counterbored hole's missing depths: the plan says so, and never guesses them."""
    if feature.type != "COUNTERBORED_HOLE":
        return []
    out = []
    if feature.params.hole_depth is None and not feature.params.through:
        out.append(
            "The depth of the hole is not known, so the drill's length is not checked. Check "
            "the drawing."
        )
    if feature.params.cbore_depth is None:
        out.append("The counterbore depth is not known. Check the drawing.")
    return out


def feature_operations(
    feature: Feature, book: RuleBook, material: MaterialGroup | None
) -> FeatureOperations:
    inputs = feature_inputs(feature, book.threads, material)
    reasons = list(inputs.reasons)
    rules = book.rules_for(feature.type)
    choice = choose_rule(rules, inputs.facts)
    reasons += choice.reasons
    findings = [ReviewFinding(text=r) for r in dict.fromkeys(reasons)]
    findings += missing_findings(choice.missing, feature, book, choice.rule, inputs.facts.D)
    reasons = depth_reasons(feature)
    operations: list[PlannedOperation] = []
    rule = choice.rule
    n = noun(feature.type)
    if rule is None:
        reasons.append(
            f"The tooling data has no method for {with_article(n)}. Plan this feature by hand."
            if not rules
            else f"None of the tooling data's methods for {with_article(n)} fits this feature. "
            "Plan it by hand."
        )
    else:
        for step in book.steps_for(rule.rule_id):
            op = book.operation_types[step.operation]
            if step.operation == MANUAL_REVIEW:
                reasons.append(
                    f"The method “{rule.description}” leaves this feature to a person: "
                    f"{lower(op.name)}."
                )
            note, hint = plain_note(step.note)
            operations.append(
                PlannedOperation(
                    feature_ids=[feature.id],
                    order_in_feature=step.seq,
                    operation=step.operation,
                    operation_name=op.name,
                    machine_kind=op.machine_kind,
                    outsourced_by_default=op.outsourced_by_default,
                    optional=step.optional,
                    preferred_tool_type=step.preferred_tool_type,
                    size_rule=step.size_rule,
                    size_param=step.size_param,
                    note=note,
                    note_hint=hint,
                )
            )
        if not operations:
            reasons.append(
                f"The method “{rule.description}” has no steps in the tooling data. Plan this "
                "feature by hand."
            )
    findings += [ReviewFinding(text=r) for r in dict.fromkeys(reasons)]
    reasons = compose(findings, operations)
    return FeatureOperations(
        feature_id=feature.id,
        feature_type=feature.type,
        quantity=feature.quantity,
        rule_id=rule.rule_id if rule else None,
        rule_description=rule.description if rule else None,
        needs_review=bool(reasons),
        review_reasons=reasons,
        findings=findings,
        inputs=inputs.shown,
        operations=operations,
    )


def part_operations(
    part: PartFeatures,
    book: RuleBook,
    material: MaterialGroup | None,
    *,
    part_model_id: uuid.UUID | None = None,
    part_model_version: int | None = None,
) -> OperationsResult:
    """`material`: the tooling row of part.material.material_code (None if not found)."""
    return OperationsResult(
        part_model_id=part_model_id,
        part_model_version=part_model_version,
        material_code=part.material.material_code,
        iso_group=material.iso_group if material else None,
        features=[feature_operations(f, book, material) for f in part.features],
    )
