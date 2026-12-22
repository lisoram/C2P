"""
Module 4: process plan. Phase A: the operations each feature of a confirmed part model
needs, taken from the tooling database rules (feature_operation_rules + rule_operations).

Nothing here is sized or matched to a tool yet (Phase B), and nothing is put into setups
or a sequence (Phase C). `order_in_feature` is the rule's own step order (rule_operations.seq).
"""

import uuid
from typing import Literal

from pydantic import BaseModel, Field

MachineKind = Literal["milling", "turning", "both", "external"]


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
    part_model_version: int | None = None
    material_code: str | None = None
    iso_group: str | None = Field(None, description="ISO 513 group of the material; null: unknown")
    features: list[FeatureOperations] = Field(
        description="One entry per part-model feature, in the part model's order; none dropped"
    )
