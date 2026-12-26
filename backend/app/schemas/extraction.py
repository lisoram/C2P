"""
Module 1 extraction output schema, as Pydantic models.

Source of truth: docs/modules/extraction_schema.json (v2). Keep the two in sync.

- Field and key order matter: the google-genai SDK turns model field order into
  Gemini's `propertyOrdering`, which makes Gemini follow the extraction route
  (title block -> drawing views -> final check).
- Optional fields default to None. When storing, dump with exclude_none=True so
  optional fields are left out rather than written as null.
- This file is used both as the Gemini `response_schema` and to validate what
  Gemini returns.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Source = Literal["title_block", "notes_area", "drawing_area"]
P1CheckValue = Literal["found", "not_present", "unreadable"]


class _Item(BaseModel):
    # Do NOT set extra="forbid": it emits `additionalProperties`, which Gemini's
    # response_schema rejects with 400 INVALID_ARGUMENT (verified in Step 0).
    # Unknown keys can't appear anyway: Gemini's constrained decoding follows the schema.
    model_config = ConfigDict(extra="ignore")


# ── Group 2: title block & notes ─────────────────────────────────────────────
class MetadataItem(_Item):
    key: Literal[
        "part_name", "drawing_number", "revision", "scale",
        "projection", "quantity", "units", "other",
    ]
    raw_text: str
    source: Source


class MaterialItem(_Item):
    id: str
    item_kind: Literal["base_material", "heat_treatment"]
    family: Literal[
        "steel", "stainless_steel", "tool_steel", "cast_iron", "aluminium",
        "copper_alloy", "titanium", "plastic", "other",
    ] | None = None
    grade: str | None = Field(default=None, description="e.g. EN8, C45, SS304")
    condition: str | None = Field(default=None, description="e.g. annealed, hardened and tempered")
    process: Literal[
        "harden", "harden_and_temper", "case_harden", "induction_harden", "nitride",
        "anneal", "normalise", "stress_relieve", "other",
    ] | None = None
    hardness_min: float | None = None
    hardness_max: float | None = None
    hardness_unit: Literal["HRC", "HB", "HV", "other"] | None = None
    case_depth_mm: float | None = None
    raw_text: str
    source: Source


class NoteItem(_Item):
    id: str
    note_type: Literal["manufacturing", "coating", "marking", "general"]
    raw_text: str
    source: Source


# ── Group 1: drawing views ───────────────────────────────────────────────────
class FeatureItem(_Item):
    id: str
    feature_type: Literal[
        "hole", "threaded_hole", "external_thread", "bore", "external_diameter",
        "counterbore", "countersink", "slot", "pocket", "step", "groove", "keyway",
        "boss", "face", "other",
    ]
    count: int
    raw_text: str
    source: Source


class DimensionItem(_Item):
    id: str
    dim_type: Literal[
        "diameter", "length", "depth", "radius", "angle", "chamfer", "location", "other",
    ]
    value: float
    secondary_value: float | None = Field(
        default=None, description="Chamfer angle in degrees, e.g. the 45 in 1x45°"
    )
    unit: Literal["mm", "inch", "deg"]
    is_basic: bool | None = None
    is_reference: bool | None = None
    feature_ref: str | None = None
    hole_part: Literal["counterbore", "countersink", "hole"] | None = Field(
        default=None,
        description="Only for a diameter or depth of a counterbored or countersunk hole: "
                    "which part it sizes (the counterbore / countersink, or the hole itself)",
    )
    raw_text: str
    source: Source


class ToleranceItem(_Item):
    id: str
    tol_type: Literal["plus_minus", "limits", "fit", "general"]
    upper: float | None = Field(
        default=None,
        description="plus_minus: signed deviation (+0.02). limits: absolute upper size (20.02)",
    )
    lower: float | None = Field(
        default=None,
        description="plus_minus: signed deviation (-0.02). limits: absolute lower size (19.98)",
    )
    fit_code: str | None = Field(default=None, description="e.g. H7, g6")
    standard: str | None = Field(
        default=None, description="General tolerance standard, e.g. ISO 2768-m"
    )
    dimension_ref: str | None = None
    raw_text: str
    source: Source


# The 14 GD&T symbols + "unknown". Shared with the GD&T re-check schema.
GdtSymbol = Literal[
    "straightness", "flatness", "circularity", "cylindricity", "profile_of_line",
    "profile_of_surface", "parallelism", "perpendicularity", "angularity", "position",
    "concentricity", "symmetry", "circular_runout", "total_runout", "unknown",
]


class GdtItem(_Item):
    id: str
    kind: Literal["frame", "datum"]
    symbol: GdtSymbol | None = None
    value: float | None = None
    diameter_zone: bool | None = None
    modifier: Literal["none", "MMC", "LMC"] | None = None
    datums: list[str] | None = None
    datum_label: str | None = None
    feature_ref: str | None = None
    raw_text: str
    source: Source
    box_2d: list[int] | None = Field(
        default=None,
        description="Frames only: box around the whole feature control frame, "
                    "[ymin, xmin, ymax, xmax] normalized to 0-1000.",
    )

    @field_validator("box_2d", mode="before")
    @classmethod
    def _lenient_box(cls, v):
        """
        A bad box must never fail the whole first pass. Floats are rounded; anything that
        is not a list of numbers becomes None (the re-check then flags GDT_BOX_INVALID).
        The length (4) and range (0-1000) are checked later, in recheck.box_to_pixels.
        """
        if v is None or not isinstance(v, (list, tuple)):
            return None
        try:
            if any(isinstance(x, bool) for x in v):
                return None
            return [round(float(x)) for x in v]
        except (TypeError, ValueError, OverflowError):
            return None


class ThreadItem(_Item):
    id: str
    standard: Literal["metric", "unified", "pipe", "other"]
    kind: Literal["internal", "external"] | None = None
    nominal_diameter: float = Field(
        description="Size number as written: M10 -> 10, G1/4 -> 0.25, 1/4-20 UNC -> 0.25"
    )
    pitch: float | None = Field(default=None, description="Metric pitch in mm")
    tpi: float | None = Field(default=None, description="Unified threads per inch, e.g. 20")
    tol_class: str | None = Field(default=None, description="e.g. 6H, 6g")
    depth: float | None = None
    feature_ref: str | None = None
    raw_text: str
    source: Source


class SurfaceFinishItem(_Item):
    id: str
    scope: Literal["surface", "general"]
    parameter: Literal["Ra", "Rz", "N_grade", "other"] | None = None
    value: float | None = None
    unit: Literal["um", "uin"] | None = None
    process: str | None = Field(default=None, description="e.g. ground, lapped")
    feature_ref: str | None = None
    raw_text: str
    source: Source


# ── Final check ──────────────────────────────────────────────────────────────
class UnclassifiedItem(_Item):
    raw_text: str
    source: Source


class P1Check(_Item):
    material: P1CheckValue
    heat_treatment: P1CheckValue
    manufacturing_notes: P1CheckValue
    features: P1CheckValue
    dimensions: P1CheckValue
    tolerances: P1CheckValue
    gdt: P1CheckValue
    threads: P1CheckValue


class ExtractionResult(_Item):
    """
    C2P extraction output. Key order = extraction route: Group 2 (title block)
    first, then Group 1 (drawing views), then the final check.
    """

    metadata: list[MetadataItem]
    material: list[MaterialItem]
    notes: list[NoteItem]
    features: list[FeatureItem]
    dimensions: list[DimensionItem]
    tolerances: list[ToleranceItem]
    gdt: list[GdtItem]
    threads: list[ThreadItem]
    surface_finish: list[SurfaceFinishItem]
    unclassified: list[UnclassifiedItem]
    p1_check: P1Check

    def to_storage(self) -> dict:
        """JSON-safe dict with optional fields left out (not null)."""
        return self.model_dump(mode="json", exclude_none=True)


class VerifiedGdtItem(GdtItem):
    """A GD&T item in a verification draft (never in Gemini's schema).

    recheck_symbol: the GD&T re-check's read of this frame, copied by code when the draft is
    created from the extraction; never edited. symbol_checked: the symbol the reviewer
    checked on the drawing when it differs from the re-check (it counts only while the frame
    still has that symbol)."""

    recheck_symbol: GdtSymbol | None = None
    symbol_checked: GdtSymbol | None = None


class VerifiedDimensionItem(DimensionItem):
    """A dimension in a verification draft (never in Gemini's schema: automatic spans were
    tried in Module 2.5 Phase C and did not work, so the reviewer types them).

    span_from / span_to: only for a length, depth or location along a turned part's axis,
    the two points it runs between, as drawn - left_end, right_end, <feature id>:left or
    <feature id>:right; several names for one point joined by '=' (f2:right=f3:left).
    span_from is the point nearer the left. Module 2.5 places turned features from them."""

    span_from: str | None = None
    span_to: str | None = None


class VerifiedDocument(ExtractionResult):
    """A verification draft: the extraction schema, with VerifiedGdtItem for GD&T and
    VerifiedDimensionItem for dimensions."""

    dimensions: list[VerifiedDimensionItem]
    gdt: list[VerifiedGdtItem]


# The top-level keys that hold lists of items (everything except p1_check), in schema order.
LIST_SECTIONS: tuple[str, ...] = tuple(
    name for name in ExtractionResult.model_fields if name != "p1_check"
)


# ── GD&T re-check (separate small schema, not part of ExtractionResult) ──────
class FrameSymbolRead(BaseModel):
    frame_id: str
    symbol: GdtSymbol


class GdtRecheckResult(BaseModel):
    frames: list[FrameSymbolRead]
