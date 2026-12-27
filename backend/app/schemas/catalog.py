"""
Response models for /api/v1/catalog (Module 3, read-only tooling catalogue).

Numbers stored as NUMERIC are returned as JSON numbers (float). Suitability maps an
ISO 513 group letter (P, M, K, N, S, H) to first_choice / good_choice / not_recommended.
"""

from typing import Any, Literal

from pydantic import BaseModel, Field

Origin = Literal["generic_standard", "vendor"]
MachineKind = Literal["milling", "turning", "both"]
Rating = Literal["first_choice", "good_choice", "not_recommended"]


# ── tool categories ──────────────────────────────────────────────────────────
class ToolTypeSummary(BaseModel):
    tool_type: str
    name: str
    is_insert: bool
    is_holder: bool
    machine_kind: MachineKind
    count_generic: int
    count_vendor: int


class ToolCategory(BaseModel):
    category: str
    label: str
    tool_types: list[ToolTypeSummary]


# ── tool search ──────────────────────────────────────────────────────────────
class ToolSummary(BaseModel):
    tool_code: str
    name: str
    tool_type: str
    category: str
    origin: Origin
    vendor: str | None = None
    dc_mm: float | None = None
    thread_designation: str | None = None
    insert_iso_code: str | None = None
    insert_interface: str | None = None
    substrate_code: str | None = None
    suitability: dict[str, Rating] = Field(default_factory=dict)
    owned_qty: int = Field(0, description="Owned in the requested shop (0 = not owned)")


class ToolPage(BaseModel):
    items: list[ToolSummary]
    total: int = Field(description="Matching tools across all pages")
    page: int
    page_size: int


# ── tool detail ──────────────────────────────────────────────────────────────
class ToolOperation(BaseModel):
    operation: str
    name: str
    preference: int = Field(description="1 = the preferred tool type for this operation")


class ToolPartner(BaseModel):
    tool_code: str
    name: str
    tool_type: str
    origin: Origin


class SourceRef(BaseModel):
    source_id: str
    title: str
    publisher: str | None = None
    url: str | None = None
    page: str | None = None


class ToolDetail(BaseModel):
    tool_code: str
    tool_type: str
    tool_type_name: str
    category: str
    is_insert: bool
    is_holder: bool
    machine_kind: MachineKind
    name: str
    origin: Origin
    vendor: str | None = None
    vendor_ordering_code: str | None = None
    product_family: str | None = None
    generic_equivalent: str | None = None
    standard_ref: str | None = None
    substrate_code: str | None = None
    coating: str | None = None
    grade_class: str | None = None
    dc_mm: float | None = None
    dc_max_mm: float | None = None
    lu_mm: float | None = None
    apmx_mm: float | None = None
    oal_mm: float | None = None
    dcon_mm: float | None = None
    nof: int | None = None
    re_mm: float | None = None
    sig_deg: float | None = None
    kapr_deg: float | None = None
    depth_ratio_max: float | None = None
    hole_tol_capability: str | None = None
    thread_designation: str | None = None
    tp_mm: float | None = None
    thread_class: str | None = None
    min_thread_d_mm: float | None = None
    hole_type: str | None = None
    insert_iso_code: str | None = None
    insert_interface: str | None = None
    chipbreaker_class: str | None = None
    cw_mm: float | None = None
    hand: str | None = None
    shank_h_mm: float | None = None
    shank_b_mm: float | None = None
    min_bore_mm: float | None = None
    machine_interface: str | None = None
    clamp_min_mm: float | None = None
    clamp_max_mm: float | None = None
    coolant_through: bool | None = None
    dimension_basis: str
    params: dict[str, Any] = Field(default_factory=dict)
    is_active: bool
    suitability: dict[str, Rating] = Field(default_factory=dict)
    operations: list[ToolOperation] = Field(description="Operations this tool type can perform")
    compatible_partners: list[ToolPartner] = Field(
        description="Holders for an insert, or inserts for a holder, with the same "
                    "insert_interface (at most 50, generic first)")
    source: SourceRef


# ── machines ─────────────────────────────────────────────────────────────────
class MachineTypeOperation(BaseModel):
    operation: str
    name: str


class MachineTypeOut(BaseModel):
    machine_type: str
    name: str
    machine_kind: MachineKind
    description: str
    operations: list[MachineTypeOperation]


class MachineOut(BaseModel):
    machine_code: str
    machine_type: str
    machine_type_name: str
    machine_kind: MachineKind
    origin: Literal["catalogue", "user_entered"]
    make: str | None = None
    model: str | None = None
    is_generic_profile: bool
    controller: str | None = None
    axes: int | None = None
    spindle_interface: str | None = None
    max_rpm: int | None = None
    spindle_power_kw: float | None = None
    x_travel_mm: int | None = None
    y_travel_mm: int | None = None
    z_travel_mm: int | None = None
    table_l_mm: int | None = None
    table_w_mm: int | None = None
    max_table_load_kg: int | None = None
    atc_capacity: int | None = None
    max_tool_dia_mm: int | None = None
    max_tool_len_mm: int | None = None
    through_spindle_coolant: bool | None = None
    chuck_size_mm: int | None = None
    max_turning_dia_mm: int | None = None
    max_turning_len_mm: int | None = None
    bar_capacity_mm: int | None = None
    turret_stations: int | None = None
    tool_shank_mm: str | None = None
    max_boring_bar_mm: int | None = None
    live_tooling: bool | None = None
    positioning_accuracy_mm: float | None = None
    source_id: str
    note: str | None = None


# ── starter kits ─────────────────────────────────────────────────────────────
class StarterKitSummary(BaseModel):
    kit_code: str
    name: str
    description: str
    tool_count: int
    machine_count: int


class StarterKitTool(BaseModel):
    tool_code: str
    name: str
    tool_type: str
    category: str
    qty: int


class StarterKitMachine(BaseModel):
    machine_code: str
    machine_type: str
    make: str | None = None
    model: str | None = None
    qty: int


class StarterKitDetail(StarterKitSummary):
    tools: list[StarterKitTool]
    machines: list[StarterKitMachine]
