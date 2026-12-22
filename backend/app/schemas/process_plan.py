"""
Module 4: process plan.

Phase A: the operations each feature of a confirmed part model needs, taken from the tooling
database rules (feature_operation_rules + rule_operations). `order_in_feature` is the rule's
own step order (rule_operations.seq).

Phase B: each operation sized and matched to a catalogue tool, with its status in the shop
(ready / waiting / outsource / needs_review). The Phase B fields stay empty in a Phase A-only
result.

Phase C: every step placed in a setup and numbered 10, 20, 30... across the whole plan.
"""

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from app.core.timeutils import ISTDatetime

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


class PartnerChoice(BaseModel):
    """The holder an insert needs, or the insert a holder needs."""

    tool_code: str
    name: str
    tool_type: str
    status: ToolStatus


class PlannedOperation(BaseModel):
    feature_ids: list[str] = Field(description="The part-model features this operation is for")
    order_in_feature: int = Field(description="Step order within the feature (rule seq)")
    operation: str = Field(description="tooling operation_types code, e.g. DRILL, TAP")
    operation_name: str
    machine_kind: MachineKind
    outsourced_by_default: bool
    optional: bool = Field(description="The rule marks the step as one that may be skipped")
    preferred_tool_type: str | None = None
    size_rule: str = Field(description="How Phase B sizes the tool (rule_operations.size_rule)")
    size_param: float | None = None
    note: str | None = None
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
