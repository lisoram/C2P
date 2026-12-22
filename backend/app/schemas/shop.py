"""
Request/response models for /api/v1/shops (Module 3: what the shop owns, what's free).

`updated_by` (R11): optional, 1-50 characters, "anonymous" when left out. There is no
login yet; the frontend asks for a name once and sends it with every write.
All timestamps are IST ISO 8601 (R12).
"""

import uuid
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from pydantic_core import PydanticCustomError

from app.core.timeutils import ISTDatetime

UpdatedBy = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
ToolReason = Literal["in_use", "worn", "regrind", "lost", "other"]
MachineReason = Literal["running_job", "maintenance", "breakdown", "other"]
ANONYMOUS = "anonymous"


class _Write(BaseModel):
    model_config = ConfigDict(extra="forbid")
    updated_by: UpdatedBy | None = Field(
        None, description="Who made the change (default anonymous)"
    )

    @property
    def author(self) -> str:
        return self.updated_by or ANONYMOUS


# ── shops ────────────────────────────────────────────────────────────────────
class ShopOut(BaseModel):
    shop_code: str
    name: str
    city: str | None = None
    is_sample: bool
    is_default: bool
    created_at: ISTDatetime


class LastUpdate(BaseModel):
    at: ISTDatetime
    by: str


class ShopSummary(BaseModel):
    shop_code: str
    tool_types_owned: int
    tools_owned_qty: int
    tools_available_qty: int
    machines_owned: int
    machines_available: int
    warnings_count: int
    last_availability_update: LastUpdate | None = Field(
        None, description="Latest change of a free count; null while the shop owns nothing"
    )


# ── owned tools ──────────────────────────────────────────────────────────────
class ToolPut(_Write):
    qty_owned: int = Field(description="1 or more; to stop owning a tool, DELETE it")
    location: str | None = Field(
        None, max_length=200, description="Left out: unchanged; null: cleared"
    )
    note: str | None = Field(
        None, max_length=1000, description="Left out: unchanged; null: cleared"
    )


class OwnedTool(BaseModel):
    shop_code: str
    tool_code: str
    name: str
    tool_type: str
    category: str
    origin: Literal["generic_standard", "vendor"]
    vendor: str | None = None
    dc_mm: float | None = None
    thread_designation: str | None = None
    insert_interface: str | None = None
    qty_owned: int
    qty_available: int
    unavailable_reason: ToolReason | None = None
    location: str | None = None
    note: str | None = None
    availability_updated_at: ISTDatetime
    availability_updated_by: str
    created_at: ISTDatetime
    updated_at: ISTDatetime


class OwnedToolWrite(OwnedTool):
    clamped: bool = Field(
        False, description="R3: the free count was lowered to the new owned count"
    )


class OwnedToolPage(BaseModel):
    items: list[OwnedTool]
    total: int
    page: int
    page_size: int


class BulkItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_code: str = Field(min_length=1, max_length=100)
    qty_owned: int


class BulkRequest(_Write):
    items: list[BulkItem] = Field(min_length=1, max_length=1000)


class BulkResult(BaseModel):
    added: int
    updated: int = Field(description="Already owned, with a changed count")


class ApplyKitRequest(_Write):
    kit_code: str = Field(min_length=1, max_length=100)


class ApplyKitResult(BaseModel):
    tools_added: int
    tools_updated: int
    machines_added: int
    machines_updated: int


# ── owned machines ───────────────────────────────────────────────────────────
class MachinePut(_Write):
    qty_owned: int = Field(description="1 or more; to stop owning a machine, DELETE it")
    note: str | None = Field(
        None, max_length=1000, description="Left out: unchanged; null: cleared"
    )


class OwnedMachine(BaseModel):
    shop_code: str
    machine_code: str
    machine_type: str
    machine_type_name: str
    machine_kind: Literal["milling", "turning", "both"]
    origin: Literal["catalogue", "user_entered"] = Field(
        description="user_entered: specs not verified by C2P"
    )
    make: str | None = None
    model: str | None = None
    qty_owned: int
    qty_available: int
    unavailable_reason: MachineReason | None = None
    note: str | None = None
    availability_updated_at: ISTDatetime
    availability_updated_by: str
    created_at: ISTDatetime
    updated_at: ISTDatetime


class OwnedMachineWrite(OwnedMachine):
    clamped: bool = False


class MachineSpecs(BaseModel):
    """Optional machine data (columns of `machines`); unknown keys are rejected."""

    model_config = ConfigDict(extra="forbid")
    controller: str | None = Field(None, max_length=100)
    axes: int | None = Field(None, ge=2, le=9)
    spindle_interface: str | None = Field(None, max_length=50)
    max_rpm: int | None = Field(None, gt=0, le=200000)
    spindle_power_kw: float | None = Field(None, gt=0, le=9999)
    x_travel_mm: int | None = Field(None, gt=0)
    y_travel_mm: int | None = Field(None, gt=0)
    z_travel_mm: int | None = Field(None, gt=0)
    table_l_mm: int | None = Field(None, gt=0)
    table_w_mm: int | None = Field(None, gt=0)
    max_table_load_kg: int | None = Field(None, gt=0)
    atc_capacity: int | None = Field(None, ge=0, le=32767)
    max_tool_dia_mm: int | None = Field(None, gt=0)
    max_tool_len_mm: int | None = Field(None, gt=0)
    through_spindle_coolant: bool | None = None
    chuck_size_mm: int | None = Field(None, gt=0)
    max_turning_dia_mm: int | None = Field(None, gt=0)
    max_turning_len_mm: int | None = Field(None, gt=0)
    bar_capacity_mm: int | None = Field(None, gt=0)
    turret_stations: int | None = Field(None, ge=0, le=32767)
    tool_shank_mm: str | None = Field(None, max_length=20, description="e.g. 25x25")
    max_boring_bar_mm: int | None = Field(None, gt=0)
    live_tooling: bool | None = None
    positioning_accuracy_mm: float | None = Field(None, gt=0, lt=100)
    note: str | None = Field(None, max_length=1000)


class CustomMachineRequest(_Write):
    machine_type: str = Field(min_length=1, max_length=50)
    make: str | None = Field(None, max_length=100)
    model: str = Field(min_length=1, max_length=100)
    specs: MachineSpecs = Field(default_factory=MachineSpecs)
    qty_owned: int = 1


# ── Step 2: free now ─────────────────────────────────────────────────────────
class ToolAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tool_code: str = Field(min_length=1, max_length=100)
    qty_available: int = Field(description="0..qty_owned (R5)")
    unavailable_reason: ToolReason | None = Field(
        None,
        description="Why some aren't free; 'other' if left out (R6); ignored when all are free",
    )


class MachineAvailability(BaseModel):
    model_config = ConfigDict(extra="forbid")
    machine_code: str = Field(min_length=1, max_length=100)
    qty_available: int = Field(description="0..qty_owned (R5)")
    unavailable_reason: MachineReason | None = Field(
        None,
        description="Why some aren't free; 'other' if left out (R6); ignored when all are free",
    )


class AvailabilityPatch(_Write):
    tools: list[ToolAvailability] = Field(default_factory=list, max_length=1000)
    machines: list[MachineAvailability] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def _not_empty(self) -> "AvailabilityPatch":
        if not self.tools and not self.machines:
            # not ValueError: its error context is an exception object, not JSON
            raise PydanticCustomError("empty_request", "give at least one tool or machine")
        return self


class AvailabilityReset(_Write):
    pass


class AvailabilityResult(BaseModel):
    tools_changed: int
    machines_changed: int
    updated_at: ISTDatetime | None = Field(
        description="When the changes were saved; null when nothing changed"
    )


# ── warnings and history ─────────────────────────────────────────────────────
class ShopWarning(BaseModel):
    warning: Literal["insert_without_holder", "holder_without_insert", "no_machine_for_tool"]
    tool_code: str
    name: str
    message: str


class InventoryEvent(BaseModel):
    event_id: uuid.UUID
    shop_code: str
    item_kind: Literal["tool", "machine"]
    item_code: str
    action: Literal["added", "removed", "qty_owned_changed", "availability_changed", "kit_applied"]
    old_value: dict[str, Any] | None = None
    new_value: dict[str, Any] | None = None
    changed_by: str
    changed_at: ISTDatetime
