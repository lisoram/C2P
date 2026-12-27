"""
Module 4: process plan.

Phase A: the operations each feature of a confirmed part model needs, taken from the tooling
database rules (feature_operation_rules + rule_operations). `order_in_feature` is the rule's
own step order (rule_operations.seq).

Phase B: each operation sized and matched to a catalogue tool, with its status in the shop
(ready / waiting / outsource / needs_review). The Phase B fields stay empty in a Phase A-only
result.

Phase C: every step placed in a setup and numbered 10, 20, 30... across the whole plan.

Phase D: the plan saved as versions (draft / approved / discarded), edited, approved.

Wording (agreed 23 Dec 2026): review texts and step notes in plain words, without rule codes,
operation or tool-type codes or table names. A feature's review items are worded from its
`findings` and its steps' `findings`: one item per missing fact per feature. Plans saved
before have no findings and keep their texts as saved.
"""

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.timeutils import ISTDatetime
from app.models.process_plan import PLAN_NAME_MAX

MachineKind = Literal["milling", "turning", "both", "external"]
StepStatus = Literal["ready", "waiting", "outsource", "needs_review"]
SetupKind = Literal["turning", "milling", "external"]
ToolStatus = Literal["ready", "waiting", "outsource"]


class ThreadInputs(BaseModel):
    """A feature's thread, looked up in the tooling `metric_threads` table."""

    written: str = Field(description="thread_designation as in the part model")
    matched: str | None = Field(
        None,
        description="The metric_threads row it matched (diameter and pitch both match; a "
        "designation without a pitch matches the row of exactly that name, the coarse "
        "thread). Null: unknown thread",
    )
    nominal_d_mm: float | None = None
    pitch_mm: float | None = None
    series: str | None = None


class RuleInputs(BaseModel):
    """The values the rule conditions were checked against (null = not known)."""

    D: float | None = Field(
        None, description="Feature diameter in mm (a thread's nominal diameter for threads)"
    )
    depth_ratio: float | None = Field(None, description="depth / D")
    it_grade: int = Field(
        description="Tightest IT grade on the feature; 12 (ISO 2768-m) when it has none"
    )
    ra: float | None = Field(
        None, description="Smallest required Ra in µm; null = no finish requirement"
    )
    through: bool | None = None
    width: float | None = None
    flatness: float | None = Field(None, description="null = no flatness requirement")
    thread: ThreadInputs | None = Field(None, description="Set for features with a thread")


class ReviewFinding(BaseModel):
    """One reason to review a feature or a step, before it is worded into a review item."""

    fact: str | None = Field(
        None,
        description="A missing fact (e.g. 'depth', 'thread size'); the findings of one feature "
        "with the same fact become one review item. Null: the text stands alone",
    )
    text: str = Field(description="The problem and what to do, in plain words")
    not_used: list[str] = Field(
        default_factory=list, description="Methods (rule descriptions) not used because of it"
    )
    used: list[str] = Field(default_factory=list, description="Methods used even so")
    if_known: str | None = Field(
        None,
        description="The text when it says what is not known, what is planned without it and "
        "what would change once it is known (in place of the lists of methods), one line per "
        "case when there are more than one. Null: the text lists the methods",
    )
    effect: str | None = Field(
        None, description="On a step: what it means for the step, e.g. 'No size, so no tool, for'"
    )


NoteHint = Literal["spot_drill", "countersink"]


class ToolChoice(BaseModel):
    tool_code: str
    name: str
    tool_type: str
    origin: str = Field(description="generic_standard | vendor")
    suitability: str = Field(
        description="first_choice | good_choice | unrated for the material's ISO group"
    )
    substitute_for: str | None = Field(
        None,
        description="The rule's preferred tool type this tool replaces (the shop owns none of "
        "the preferred type)",
    )
    type_name: str | None = Field(None, description="tool_types name of tool_type")
    substitute_name: str | None = Field(None, description="tool_types name of substitute_for")


class PartnerChoice(BaseModel):
    """The holder an insert needs, or the insert a holder needs."""

    tool_code: str
    name: str
    tool_type: str
    status: ToolStatus


class PlannedOperation(BaseModel):
    feature_ids: list[str] = Field(
        description="The part-model features this operation is for: one, or (B2) the coaxial "
        "bores one lathe pre-drill serves, the one it is sized for first"
    )
    order_in_feature: int = Field(
        description="Step order within the feature: the rule's seq, one more after a rough "
        "boring step the plan added (B2)"
    )
    operation: str = Field(description="tooling operation_types code, e.g. DRILL, TAP")
    operation_name: str
    machine_kind: MachineKind
    outsourced_by_default: bool
    optional: bool = Field(
        description="The rule marks the step as one that may be skipped; never a step that "
        "holds the feature's tolerance or finish (B5), nor a rough boring step the drill "
        "leaves too much stock for (B2)"
    )
    preferred_tool_type: str | None = None
    size_rule: str = Field(description="How Phase B sizes the tool (rule_operations.size_rule)")
    size_param: float | None = None
    note: str | None = None
    reach_mm: float | None = Field(
        None,
        description="B2: the depth a lathe pre-drill must reach from the face of its end (mm); "
        "null: the feature's depth is used",
    )
    # Phase B
    size_mm: float | None = Field(None, description="Tool size from the size rule (mm)")
    size_basis: str | None = Field(
        None, description="How the size was found, naming the table row used"
    )
    status: StepStatus | None = Field(
        None,
        description="ready: owned and free; waiting: owned, none free; outsource: not owned, "
        "or the operation is outsourced by default; needs_review: no usable tool",
    )
    tool: ToolChoice | None = None
    partner: PartnerChoice | None = None
    review_reason: str | None = Field(None, description="Why a person should check this step")
    findings: list[ReviewFinding] | None = Field(
        None, description="The step's review reasons, worded into its feature's review items"
    )
    note_hint: NoteHint | None = Field(
        None,
        description="The note is completed from the plan as it is (spot drill: is the hole's "
        "drill solid carbide; countersink: is the spot drilling step there)",
    )
    # Phase C
    step_no: int | None = Field(None, description="10, 20, 30... in plan order")
    setup_no: int | None = Field(
        None, description="The setup it is done in; null: no setup (MANUAL_REVIEW)"
    )


class Setup(BaseModel):
    """One clamping of the part (spec: turning it over or moving it to another machine starts
    a new setup); `external` holds the steps outsourced by default."""

    number: int
    kind: SetupKind
    label: str = Field(description="e.g. 'left end (as drawn)', 'top face', 'face not known'")
    feature_ids: list[str] = Field(description="Features with steps in this setup, plan order")
    needs_review: bool
    review_reasons: list[str]


class FeatureOperations(BaseModel):
    feature_id: str
    feature_type: str
    quantity: int
    rule_id: str | None = Field(None, description="Null: no rule matched")
    rule_description: str | None = None
    needs_review: bool
    review_reasons: list[str] = Field(description="Why a person should check this feature")
    findings: list[ReviewFinding] | None = Field(
        None, description="The feature's own review reasons (review_reasons is worded from them)"
    )
    inputs: RuleInputs
    operations: list[PlannedOperation]


class OperationsResult(BaseModel):
    part_model_id: uuid.UUID | None = None
    shop_code: str | None = Field(None, description="Phase B: the shop the tools were matched in")
    availability_as_of: ISTDatetime | None = Field(
        None, description="Phase B: the shop's last availability change (planned as of)"
    )
    warnings: list[str] = Field(
        default_factory=list, description="Plan warnings, e.g. no owned machine for an operation"
    )
    setups: list[Setup] = Field(default_factory=list, description="Phase C: in plan order")
    part_model_version: int | None = None
    material_code: str | None = None
    iso_group: str | None = Field(None, description="ISO 513 group of the material; null: unknown")
    features: list[FeatureOperations] = Field(
        description="One entry per part-model feature, in the part model's order; none dropped"
    )


# ── Phase D: the saved plan ──────────────────────────────────────────────────
class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlanStep(BaseModel):
    """One step of a saved plan (plan order). `step_key` is stable: feature id + its step."""

    step_key: str = Field(description="e.g. 'F3.2': feature F3, its step 2 (order_in_feature)")
    step_no: int
    setup_no: int | None
    feature_ids: list[str]
    order_in_feature: int
    operation: str
    operation_name: str
    machine_kind: MachineKind
    outsourced_by_default: bool
    optional: bool
    preferred_tool_type: str | None = None
    size_rule: str
    size_param: float | None = None
    note: str | None = None
    reach_mm: float | None = None
    size_mm: float | None = None
    size_basis: str | None = None
    status: StepStatus | None = None
    tool: ToolChoice | None = None
    partner: PartnerChoice | None = None
    review_reason: str | None = None
    findings: list[ReviewFinding] | None = None
    note_hint: NoteHint | None = None
    hint: str | None = Field(
        None, description="The rest of the note, from the plan as it is now (note_hint)"
    )
    tolerance: str | None = Field(
        None,
        description="The feature's tolerances to check, on its last in-house step (no in-house "
        "step: its last step)",
    )
    edited: bool = False
    status_checked_at: ISTDatetime | None = Field(
        None, description="Edited tool: when its status was read from the shop"
    )
    tool_warnings: list[str] = Field(
        default_factory=list, description="Warnings about the tool chosen by hand"
    )


class DeletedStep(BaseModel):
    step: PlanStep
    deleted_at: ISTDatetime
    deleted_by: str | None = None


class PlanFeature(BaseModel):
    feature_id: str
    feature_type: str
    quantity: int
    rule_id: str | None = None
    rule_description: str | None = None
    needs_review: bool
    review_reasons: list[str]
    findings: list[ReviewFinding] | None = None
    inputs: RuleInputs
    tolerance: str | None = Field(None, description="Tolerances to check (kept even if steps go)")


class PlanDocument(BaseModel):
    """process_plans.plan_json"""

    part_model_id: uuid.UUID
    part_model_version: int
    shop_code: str
    availability_as_of: ISTDatetime | None = None
    material_code: str | None = None
    iso_group: str | None = None
    warnings: list[str] = Field(description="Plan warnings from planning (Phases B and C)")
    setups: list[Setup]
    features: list[PlanFeature]
    steps: list[PlanStep] = Field(description="In plan order, numbered 10, 20, 30...")
    deleted_steps: list[DeletedStep] = Field(default_factory=list)
    edit_warnings: list[str] = Field(
        default_factory=list, description="Risky edits in the plan as it is now (never block)"
    )


class ReviewItem(BaseModel):
    id: str = Field(description="Stable: where + a hash of the text")
    where: str
    text: str


class AcknowledgedItem(ReviewItem):
    acknowledged_at: ISTDatetime


class Approval(BaseModel):
    approved_by: str
    approved_at: ISTDatetime
    acknowledged: list[AcknowledgedItem]


class EditLogEntry(BaseModel):
    at: ISTDatetime
    by: str | None = None
    op: str
    step: str
    details: dict = Field(default_factory=dict)
    warnings_raised: list[str] = Field(default_factory=list)
    note: str | None = Field(
        None, description="Phase F: 'from chat: <request>' for an edit accepted from the chat"
    )


class PartModelRef(BaseModel):
    version: int
    status: str = Field(description="draft | blocked_missing_fields (never confirmed here)")


class ProcessPlanOut(BaseModel):
    id: uuid.UUID
    drawing_id: uuid.UUID
    version: int
    status: Literal["draft", "approved", "discarded"]
    name: str | None = Field(None, description="The user's name for this version; null: none")
    based_on_version: int | None = None
    revision: int
    part_model_id: uuid.UUID
    part_model_version: int
    shop_code: str
    availability_as_of: ISTDatetime | None = None
    planned_at: ISTDatetime
    created_at: ISTDatetime
    updated_at: ISTDatetime
    created_by: str | None = None
    plan: PlanDocument
    review_items: list[ReviewItem] = Field(
        description="Everything that needs review; all must be acknowledged to approve"
    )
    approval: Approval | None = None
    discarded_at: ISTDatetime | None = None
    discarded_by: str | None = None
    edit_log: list[EditLogEntry]
    latest_part_model_version: int | None = Field(
        None, description="The drawing's latest confirmed part model version"
    )
    part_model_outdated: bool = Field(
        description="Planned from an older part model than the latest confirmed one"
    )
    availability_changed_at: ISTDatetime | None = Field(
        None, description="The shop's last change, when it is after availability_as_of"
    )
    live_statuses: dict[str, ToolStatus] = Field(
        default_factory=dict,
        description="When availability changed: each tool step's status now (not saved)",
    )
    newer_draft_part_model: PartModelRef | None = Field(
        None,
        description="Phase E: the drawing's newest part model when it is not confirmed and is "
        "newer than the plan's; the plan never uses it (a notice, not a review item)",
    )
    feature_labels: dict[str, str] = Field(
        default_factory=dict,
        description="Phase E: each feature in readable form with its main size, from the "
        "plan's part model, e.g. 'F3 · bore Ø51'",
    )


class ToolOption(BaseModel):
    """A tool Phase B's search finds for the step (sized, fitting the setup), best first."""

    tool: ToolChoice
    partner: PartnerChoice | None = None
    status: ToolStatus = Field(description="The tool with its partner, in the shop now")


class ToolOptions(BaseModel):
    step_key: str
    operation: str
    tool_types: list[str] = Field(description="The step's tool types that fit its setup, in order")
    tool_type_names: list[str] = Field(
        default_factory=list, description="tool_types names of tool_types, in the same order"
    )
    size_mm: float | None = None
    size_basis: str | None = None
    options: list[ToolOption] = Field(description="At most `limit`; the first is the plan's pick")
    problems: list[str] = Field(
        default_factory=list,
        description="Why no sized search was possible (e.g. the step's size is not known)",
    )


class PlanVersionSummary(BaseModel):
    version: int
    status: Literal["draft", "approved", "discarded"]
    name: str | None = None
    based_on_version: int | None = None
    part_model_version: int
    shop_code: str
    created_at: ISTDatetime
    created_by: str | None = None
    approved_at: ISTDatetime | None = None
    approved_by: str | None = None
    discarded_at: ISTDatetime | None = None
    discarded_by: str | None = None


StepKey = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
ToolCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
PlanName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, max_length=PLAN_NAME_MAX, pattern=r"^[^\x00-\x1f\x7f]*$"
    ),
]


class PlanCreateRequest(_Request):
    shop_code: ToolCode | None = Field(None, description="Your shop (the default)")


class PlanNameRequest(_Request):
    name: PlanName | None = Field(description="Empty or null removes the name")


class ChangeToolEdit(_Request):
    op: Literal["change_tool"]
    step: StepKey
    tool_code: ToolCode
    partner_code: ToolCode | None = Field(
        None, description="Holder for an insert / insert for a holder; default: the best fit"
    )


class MoveEdit(_Request):
    op: Literal["move"]
    step: StepKey
    before: StepKey | None = None
    after: StepKey | None = None
    setup_no: int | None = Field(None, description="Default: the setup of the step it moves to")

    @model_validator(mode="after")
    def _one_anchor(self):
        if (self.before is None) == (self.after is None):
            raise ValueError("give exactly one of before / after")
        return self


class DeleteEdit(_Request):
    op: Literal["delete"]
    step: StepKey


PlanEdit = Annotated[ChangeToolEdit | MoveEdit | DeleteEdit, Field(discriminator="op")]


class PlanEditRequest(_Request):
    version: int = Field(description="The version edited; an approved one makes the next draft")
    expected_revision: int
    edits: list[PlanEdit] = Field(min_length=1, max_length=100)


class PlanApproveRequest(_Request):
    version: int
    expected_revision: int
    acknowledged: list[str] = Field(
        default_factory=list, description="Ids of the review items the user acknowledges"
    )


class PlanDiscardRequest(_Request):
    version: int
    expected_revision: int
