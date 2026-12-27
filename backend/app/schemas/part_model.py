"""
Module 2.5: part model (features + stock). Request/response models for
/api/v1/drawings/{id}/part-model and /api/v1/stock.

Shape of the stored data:
    part_models.features_json  = PartFeatures  (material, bounding_box, features, unassigned_facts,
                                                unassigned_required, set_aside)
    part_models.stock_json     = Stock

- Feature types are the tooling DB's `feature_types` codes, and `params` uses that table's
  attribute names, so tool selection and Module 4 can read features directly. A test checks
  both lists against the database.
- Material and stock use tooling `materials.material_code` (e.g. AL_6061_T6).
- `source_refs` point into the confirmed verification snapshot's verified_json as
  "<section>[<index>]", e.g. "dimensions[0]". Whether a ref exists is checked by the
  structuring service (it needs the snapshot); here only the form is checked.
- All lengths in mm, angles in degrees, Ra in micrometres.

These models are strict (extra="forbid"). The schema sent to Gemini is a separate, looser
model (Gemini rejects `additionalProperties`); its output is validated against these.
"""

import uuid
from typing import Annotated, Any, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    model_validator,
)
from pydantic_core import PydanticCustomError

from app.core.timeutils import ISTDatetime
from app.schemas.verification import PatchOperation

# ── vocabularies ─────────────────────────────────────────────────────────────
FeatureType = Literal[
    "HOLE",
    "THREADED_HOLE",
    "COUNTERBORED_HOLE",
    "COUNTERSUNK_HOLE",
    "CHAMFER_EDGE",
    "PLANAR_FACE",
    "POCKET",
    "SLOT",
    "STEP_SHOULDER",
    "PROFILE_2D",
    "SURFACE_3D",
    "TURNED_FACE",
    "OD_CYLINDER",
    "OD_PROFILE",
    "ID_BORE",
    "AXIAL_HOLE",
    "GROOVE_OD",
    "GROOVE_ID",
    "THREAD_OD",
    "THREAD_ID",
    "PART_OFF",
]
FEATURE_TYPES: tuple[str, ...] = get_args(FeatureType)

# feature_types.required_attributes, copied so the gate can check params without a query.
REQUIRED_PARAMS: dict[str, tuple[str, ...]] = {
    "HOLE": ("diameter",),
    "THREADED_HOLE": ("thread_designation",),
    "COUNTERBORED_HOLE": ("thread_designation",),
    "COUNTERSUNK_HOLE": ("diameter", "csk_diameter"),
    "CHAMFER_EDGE": ("size",),
    "PLANAR_FACE": ("length", "width"),
    "POCKET": ("length", "width", "depth"),
    "SLOT": ("width", "depth", "length"),
    "STEP_SHOULDER": ("depth", "width"),
    "PROFILE_2D": ("depth",),
    "SURFACE_3D": (),
    "TURNED_FACE": ("diameter",),
    "OD_CYLINDER": ("diameter", "length"),
    "OD_PROFILE": ("max_diameter",),
    "ID_BORE": ("diameter", "depth"),
    "AXIAL_HOLE": ("diameter", "depth"),
    "GROOVE_OD": ("width", "depth", "diameter"),
    "GROOVE_ID": ("width", "depth", "diameter"),
    "THREAD_OD": ("thread_designation", "length"),
    "THREAD_ID": ("thread_designation", "depth"),
    "PART_OFF": ("diameter",),
}

# feature_types.optional_attributes and .name (checked against the database by a test).
OPTIONAL_PARAMS: dict[str, tuple[str, ...]] = {
    "HOLE": ("depth", "through", "it_grade", "ra", "position_tol"),
    "THREADED_HOLE": ("depth", "through", "thread_class"),
    "COUNTERBORED_HOLE": (
        "cbore_diameter",
        "cbore_depth",
        "hole_diameter",
        "hole_depth",
        "through",
    ),
    "COUNTERSUNK_HOLE": ("csk_angle",),
    "CHAMFER_EDGE": ("angle",),
    "PLANAR_FACE": ("ra", "flatness"),
    "POCKET": ("corner_radius", "ra", "floor_ra"),
    "SLOT": ("it_grade", "open"),
    "STEP_SHOULDER": ("ra",),
    "PROFILE_2D": ("ra", "corner_radius"),
    "SURFACE_3D": ("ra", "min_concave_radius"),
    "TURNED_FACE": ("ra",),
    "OD_CYLINDER": ("it_grade", "ra"),
    "OD_PROFILE": ("ra", "min_concave_radius"),
    "ID_BORE": ("it_grade", "ra", "through"),
    "AXIAL_HOLE": ("it_grade", "through"),
    "GROOVE_OD": ("ra",),
    "GROOVE_ID": (),
    "THREAD_OD": ("thread_class",),
    "THREAD_ID": ("thread_class",),
    "PART_OFF": (),
}
FEATURE_TYPE_NAMES: dict[str, str] = {
    "HOLE": "Plain hole",
    "THREADED_HOLE": "Tapped / threaded hole",
    "COUNTERBORED_HOLE": "Counterbored hole",
    "COUNTERSUNK_HOLE": "Countersunk hole",
    "CHAMFER_EDGE": "Edge chamfer / edge break",
    "PLANAR_FACE": "Flat face",
    "POCKET": "Pocket (closed)",
    "SLOT": "Slot / keyway",
    "STEP_SHOULDER": "Step / shoulder",
    "PROFILE_2D": "Outside 2D profile",
    "SURFACE_3D": "3D freeform surface",
    "TURNED_FACE": "Turned face",
    "OD_CYLINDER": "External cylinder",
    "OD_PROFILE": "External profile (taper / radius / contour)",
    "ID_BORE": "Internal bore (turned)",
    "AXIAL_HOLE": "Axial hole on lathe",
    "GROOVE_OD": "External groove / undercut",
    "GROOVE_ID": "Internal groove",
    "THREAD_OD": "External thread (turned)",
    "THREAD_ID": "Internal thread on lathe",
    "PART_OFF": "Part-off",
}

# feature_types.domain = 'rotational': only made by turning. A part with any of these is
# turned from round bar ('both' types such as HOLE or CHAMFER_EDGE do not decide it).
ROTATIONAL_TYPES: frozenset[str] = frozenset(
    {
        "TURNED_FACE",
        "OD_CYLINDER",
        "OD_PROFILE",
        "ID_BORE",
        "AXIAL_HOLE",
        "GROOVE_OD",
        "GROOVE_ID",
        "THREAD_OD",
        "THREAD_ID",
        "PART_OFF",
    }
)

Face = Literal["top", "bottom", "front", "back", "left", "right", "unknown"]
Confidence = Literal["high", "medium", "low"]
StockShape = Literal["block", "plate", "round_bar"]
PartModelStatus = Literal["draft", "blocked_missing_fields", "confirmed"]

# verified_json sections that are lists (p1_check is an object and cannot be referenced)
FACT_SECTIONS = (
    "metadata",
    "material",
    "notes",
    "features",
    "dimensions",
    "tolerances",
    "gdt",
    "threads",
    "surface_finish",
    "unclassified",
)
SourceRef = Annotated[
    str,
    StringConstraints(pattern=rf"^({'|'.join(FACT_SECTIONS)})\[(0|[1-9]\d*)\]$"),
]
FeatureId = Annotated[str, StringConstraints(pattern=r"^F[1-9]\d*$")]
MaterialCode = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9_]{2,40}$")]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]

Length = Annotated[float, Field(gt=0, le=10_000)]
Angle = Annotated[float, Field(gt=0, lt=180)]
Roughness = Annotated[float, Field(gt=0, le=100)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _unique(values: list[str], what: str) -> None:
    seen, dupes = set(), []
    for v in values:
        if v in seen and v not in dupes:
            dupes.append(v)
        seen.add(v)
    if dupes:
        raise PydanticCustomError(
            "duplicate",
            "{what} listed more than once: {dupes}",
            {"what": what, "dupes": ", ".join(dupes)},
        )


# ── features ─────────────────────────────────────────────────────────────────
class FeatureParams(_Strict):
    """The tooling `feature_types` attributes. Which are required depends on the type
    (REQUIRED_PARAMS); missing ones are reported by the confirm gate, not rejected here."""

    diameter: Length | None = None
    depth: Length | None = None
    length: Length | None = None
    width: Length | None = None
    size: Length | None = Field(None, description="Chamfer leg length")
    angle: Angle | None = Field(None, description="Chamfer angle")
    through: bool | None = None
    open: bool | None = Field(None, description="Slot open at one or both ends")
    max_diameter: Length | None = None
    corner_radius: Length | None = None
    min_concave_radius: Length | None = None
    hole_diameter: Length | None = Field(None, description="Counterbored hole: through-hole")
    cbore_diameter: Length | None = None
    cbore_depth: Length | None = None
    hole_depth: Length | None = Field(
        None, description="Counterbored hole: depth of the narrow hole, from the top surface"
    )
    csk_diameter: Length | None = None
    csk_angle: Angle | None = None
    thread_designation: ShortText | None = Field(None, description="e.g. M8x1.25")
    thread_class: ShortText | None = Field(None, description="e.g. 6H, 6g")
    it_grade: int | None = Field(None, ge=1, le=18, description="ISO IT grade, e.g. 7 for H7")
    ra: Roughness | None = Field(None, description="Surface roughness Ra, micrometres")
    floor_ra: Roughness | None = None
    flatness: Length | None = None
    position_tol: Length | None = None


PARAM_NAMES: tuple[str, ...] = tuple(FeatureParams.model_fields)

_PARAMS_OF_TYPE = "params_of_type"
# validation context for new data (generation, PATCH): a feature may only use its type's params
CHECK_PARAMS_OF_TYPE = {_PARAMS_OF_TYPE: True}


class AxialPosition(_Strict):
    """Where a turned feature is along the part: distance from a named end (as drawn)
    to the start of the feature."""

    from_end: Literal["left", "right"]
    distance_mm: float = Field(ge=0, le=10_000)
    basis: Literal["dimensions", "reviewer", "model"] = Field(
        "model",
        description="Where the position comes from (set by the server, never by the client): "
        "'dimensions' = worked out from what the drawing's dimensions span; 'reviewer' = "
        "entered in review; 'model' = Gemini's reading (or stored before this was recorded). "
        "Only 'dimensions' and 'reviewer' positions can block confirmation (AXIAL_OVERLAP)",
    )
    formula: ShortText | None = Field(
        None,
        description="basis 'dimensions': how the distance was worked out, in the drawing's own "
        "numbers (e.g. '8.55 - .63 - 1.73 in = 156.2 mm')",
    )
    extent_formula: ShortText | None = Field(
        None,
        description="basis 'dimensions': how the feature's length / depth / width was worked "
        "out, when the dimensions gave it",
    )


class FeatureLocation(_Strict):
    face: Face = Field(description="Never guessed: 'unknown' when the drawing does not show it")
    note: ShortText = ""
    face_acknowledged: bool = Field(
        False, description="The user accepts 'unknown'; the confirm gate then lets it pass"
    )
    axial_position: AxialPosition | None = Field(
        None,
        description="Distance along the turning axis. Required instead of a face for turned "
        "(rotational) features; on a round part any feature may use it instead of a face",
    )
    view: ShortText | None = Field(
        None,
        description="The drawing view the face was read from (as labelled, e.g. 'FRONT VIEW')",
    )
    view_edge: Literal["top", "bottom", "left", "right"] | None = Field(
        None,
        description="The edge of that view's outline where the feature opens (a slot or notch "
        "cut into the bottom edge of the front view opens onto the bottom face); null when the "
        "view looks straight into the feature",
    )
    position_refs: list[SourceRef] = Field(
        default_factory=list,
        description="Verified facts that locate the feature (e.g. distances from an edge to a "
        "hole centre). They place it; they are not its size",
    )


class FeatureTolerance(_Strict):
    """A tolerance of the feature. Numbers are always mm; `text` is the drawing's own
    text, whose numbers are in `text_unit` (an inch drawing keeps its inch text)."""

    source_ref: SourceRef | None = Field(
        None, description="The tolerance fact (null: entered by the user)"
    )
    tol_type: Literal["plus_minus", "limits", "fit", "general"] | None = None
    fit_code: ShortText | None = Field(None, description="e.g. H7, h6")
    upper_mm: float | None = Field(
        None, description="plus_minus: signed deviation; limits: upper size (mm)"
    )
    lower_mm: float | None = Field(
        None, description="plus_minus: signed deviation; limits: lower size (mm)"
    )
    text: ShortText | None = Field(None, description="As on the drawing")
    nominal_mm: float | None = Field(
        None,
        gt=0,
        description="The size this tolerance belongs to (its linked dimension), mm; null if "
        "not linked",
    )
    text_unit: Literal["mm", "inch"] | None = Field(
        None,
        description="Unit of the numbers in `text`; null when the tolerance has no limits "
        "(a fit code such as H7, a general tolerance standard)",
    )


class FeatureFinish(_Strict):
    """A surface-finish requirement. `value` is in µm for Ra/Rz; an N grade (ISO 1302, N8)
    is stored as its Ra value (N8 -> Ra 3.2 µm) with the drawing's "N8" kept in `text`.
    `text` is the drawing's own text, its number in `text_unit` (null for an N grade)."""

    source_ref: SourceRef | None = None
    parameter: Literal["Ra", "Rz", "N_grade", "other"] | None = None
    value: float | None = Field(None, gt=0)
    unit: Literal["um"] | None = Field(None, description="'um' for Ra/Rz values; null for N")
    text: ShortText | None = None
    text_unit: Literal["um", "uin"] | None = Field(None, description="Unit of the number in `text`")


class Feature(_Strict):
    id: FeatureId
    type: FeatureType
    params: FeatureParams = Field(default_factory=FeatureParams)
    tolerances: list[FeatureTolerance] = Field(
        default_factory=list, description="Built from the tolerance facts the feature references"
    )
    surface_finishes: list[FeatureFinish] = Field(
        default_factory=list, description="Built from the surface-finish facts it references"
    )
    location: FeatureLocation
    quantity: int = Field(
        1,
        ge=1,
        le=10_000,
        description="How many of this feature (4X -> 4); from the verified feature's count",
    )
    source_refs: list[SourceRef] = Field(
        default_factory=list, description="Verified facts this feature is built from"
    )
    confidence: Confidence
    origin: Literal["generated", "user"] = Field(
        "generated",
        description="'user': added by hand in review; it may have no source_refs",
    )
    user_edited: bool = Field(
        False,
        description="A generated feature the user changed in review: its values are the "
        "user's, no longer only what the facts say",
    )

    def params_not_allowed(self) -> list[str]:
        """Params set that are not this type's required / optional params (tooling DB)."""
        allowed = REQUIRED_PARAMS[self.type] + OPTIONAL_PARAMS[self.type]
        return [p for p in PARAM_NAMES if getattr(self.params, p) is not None and p not in allowed]

    @model_validator(mode="after")
    def _params_of_type(self, info: ValidationInfo):
        """New data (generation, PATCH: validated with CHECK_PARAMS_OF_TYPE) may only use the
        type's params - refused like an unknown key. Stored rows are read without it, so an
        older row stays readable; the confirm gate then reports PARAM_NOT_ALLOWED."""
        extra = self.params_not_allowed() if (info.context or {}).get(_PARAMS_OF_TYPE) else []
        if extra:
            allowed = REQUIRED_PARAMS[self.type] + OPTIONAL_PARAMS[self.type]
            raise PydanticCustomError(
                "param_not_allowed",
                "{id}: {params} not a param of {type} (its params: {allowed})",
                {"id": self.id, "params": ", ".join(extra), "type": self.type,
                 "allowed": ", ".join(allowed) or "none"},
            )  # fmt: skip
        return self

    @model_validator(mode="after")
    def _traceable(self):
        _unique(self.source_refs, f"{self.id} source_refs")
        _unique(self.location.position_refs, f"{self.id} position_refs")
        if self.origin == "generated" and not self.source_refs:
            raise PydanticCustomError(
                "untraceable",
                "{id}: a generated feature needs at least one source_ref",
                {"id": self.id},
            )
        return self

    def missing_params(self) -> list[str]:
        return [p for p in REQUIRED_PARAMS[self.type] if getattr(self.params, p) is None]


class HeatTreatment(_Strict):
    """What the verified drawing says about hardness, as written: no scale is converted."""

    processes: list[ShortText] = Field(
        default_factory=list, description="e.g. harden_and_temper, case_harden"
    )
    hardness_min: float | None = Field(None, ge=0, le=10_000)
    hardness_max: float | None = Field(None, ge=0, le=10_000)
    hardness_unit: Literal["HRC", "HB", "HV", "other"] | None = None
    raw_text: ShortText | None = Field(None, description="As on the drawing")


class PartMaterial(_Strict):
    material_code: MaterialCode | None = Field(
        None, description="Tooling materials code; null until resolved or chosen"
    )
    raw_text: ShortText | None = Field(None, description="As on the drawing")
    source_refs: list[SourceRef] = Field(default_factory=list)
    candidates: list[MaterialCode] = Field(
        default_factory=list,
        description="When several tooling materials match the drawing: the ones to pick from "
        "(none is chosen for the user)",
    )
    heat_treatment: HeatTreatment | None = Field(
        None,
        description="Heat treatment and hardness from the verified drawing; null when the "
        "drawing has none, or the part model was made before this was recorded",
    )


class BoundingBox(_Strict):
    """Finished part size. A round part: two equal sides are its diameter, the third its
    length (the turning axis); see stock.turning_axis for the rule."""

    x: Length
    y: Length
    z: Length
    unit: Literal["mm"] = "mm"
    source_refs: list[SourceRef] = Field(default_factory=list)
    turning_axis: Literal["x", "y", "z"] | None = Field(
        None,
        description="Round parts: the axis the part is turned about (its length). Chosen by "
        "the user when the sizes do not decide it (all three sides equal, or no two equal); "
        "when set, it is used as given",
    )


Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class SetAsideFact(_Strict):
    """A verified fact the user chose not to use in any feature, and why (e.g. "reference
    dimension, not machined"). Removed automatically once the fact is assigned."""

    ref: SourceRef
    reason: Reason


class RecessSide(_Strict):
    feature_id: FeatureId = Field(description="The feature next to the recess on this side")
    opening_mm: float = Field(
        description="The diameter a tool passes through there: a bore's diameter; for an "
        "internal thread, the bore it is cut in, else its nominal size"
    )


class Recess(_Strict):
    """Computed (generation and every edit, never edited): an internal feature wider than the
    internal features on both sides of it, so it is reached through a smaller opening. Only
    features whose positions come from the drawing's dimensions or the reviewer are used."""

    feature_id: FeatureId
    diameter_mm: float
    left: RecessSide
    right: RecessSide


class PartFeatures(_Strict):
    """part_models.features_json"""

    material: PartMaterial = Field(default_factory=PartMaterial)
    bounding_box: BoundingBox | None = None
    features: list[Feature] = Field(default_factory=list)
    unassigned_facts: list[SourceRef] = Field(
        default_factory=list, description="Verified facts not used anywhere above"
    )
    unassigned_required: list[SourceRef] = Field(
        default_factory=list,
        description="Computed: unassigned facts the confirm gate requires (P1 in Module 1's "
        "priority table: features, size dimensions, tolerances other than general, threads, "
        "GD&T frames - not datum markers), minus those set aside. Each blocks confirmation (UNASSIGNED_FACT)",
    )
    set_aside: list[SetAsideFact] = Field(
        default_factory=list,
        description="Unassigned facts the user set aside on purpose, each with a reason",
    )
    recesses: list[Recess] = Field(
        default_factory=list,
        description="Computed at generation and on every edit (axis.recesses); empty in rows "
        "stored before Phase C until their next edit",
    )

    @model_validator(mode="after")
    def _consistent(self):
        _unique([f.id for f in self.features], "feature id")
        _unique(self.unassigned_facts, "unassigned fact")
        _unique([a.ref for a in self.set_aside], "set-aside fact")
        used = self.used_refs()
        both = [r for r in self.unassigned_facts if r in used]
        if both:
            raise PydanticCustomError(
                "assigned_and_unassigned",
                "used and also listed as unassigned: {refs}",
                {"refs": ", ".join(both)},
            )
        unassigned = set(self.unassigned_facts)
        aside = {a.ref for a in self.set_aside}
        wrong = [r for r in [*self.unassigned_required, *aside] if r not in unassigned]
        wrong += [r for r in self.unassigned_required if r in aside]
        if wrong:
            raise PydanticCustomError(
                "unassigned_lists",
                "required / set-aside facts must be unassigned, and not both: {refs}",
                {"refs": ", ".join(dict.fromkeys(wrong))},
            )
        return self

    def used_refs(self) -> set[str]:
        refs = set(self.material.source_refs)
        if self.bounding_box:
            refs.update(self.bounding_box.source_refs)
        for f in self.features:
            refs.update(f.source_refs)
            refs.update(f.location.position_refs)
        return refs


# ── stock ────────────────────────────────────────────────────────────────────
class BlockDimensions(_Strict):
    x: Length
    y: Length
    z: Length
    unit: Literal["mm"] = "mm"


class BarDimensions(_Strict):
    diameter: Length
    length: Length
    unit: Literal["mm"] = "mm"


class Stock(_Strict):
    """part_models.stock_json"""

    shape: StockShape
    dimensions: BlockDimensions | BarDimensions
    material_code: MaterialCode
    source: Literal["user", "suggested"]
    allowance_per_side_mm: float | None = Field(None, ge=0, le=50, description="Set when suggested")
    catalog_id: uuid.UUID | None = Field(
        None, description="The stock_catalog row it was suggested from"
    )
    shape_acknowledged: bool = Field(
        False,
        description="The user accepts a stock shape that does not match the part (block / "
        "plate on a round part, round bar on a non-round part); the confirm gate then lets "
        "it pass",
    )

    @model_validator(mode="after")
    def _shape_and_source(self):
        bar = isinstance(self.dimensions, BarDimensions)
        if bar != (self.shape == "round_bar"):
            raise PydanticCustomError(
                "shape_dimensions",
                "{shape} needs {needs} dimensions",
                {
                    "shape": self.shape,
                    "needs": "diameter + length" if self.shape == "round_bar" else "x + y + z",
                },
            )
        if self.source == "suggested" and (
            self.allowance_per_side_mm is None or self.catalog_id is None
        ):
            raise PydanticCustomError(
                "suggestion_incomplete",
                "a suggested stock records its allowance_per_side_mm and catalog_id",
            )
        return self


class StockCatalogItemOut(BaseModel):
    id: uuid.UUID
    shape: StockShape
    material_code: str
    dimensions: BlockDimensions | BarDimensions
    available: bool


class FeatureTypeInfo(BaseModel):
    code: FeatureType
    name: str
    rotational: bool = Field(
        description="Turned-only type: placed by an axial position, no face; makes the part round"
    )
    required_params: list[str]
    optional_params: list[str]


class MaterialInfo(BaseModel):
    material_code: str
    common_name: str
    category: str


class PartModelVocabulary(BaseModel):
    """What the review screen offers in its pickers (tooling DB vocabulary)."""

    feature_types: list[FeatureTypeInfo]
    faces: list[Face]
    materials: list[MaterialInfo]


class StockSuggestion(BaseModel):
    status: Literal["suggested", "no_stock_fits", "not_available", "missing_input"] = Field(
        description="no_stock_fits: no stock of the material, or every size is too small. "
        "not_available: only sizes marked not available would fit. missing_input: the "
        "part's material or bounding box is not set yet, or (round part) its turning axis "
        "is unclear."
    )
    stock: Stock | None = Field(None, description="Set when status is 'suggested'")
    required_dimensions: BlockDimensions | BarDimensions | None = Field(
        None, description="Size needed: bounding box + allowance on every side"
    )
    reason: str | None = Field(
        None, description="Why nothing was suggested; the user then enters stock by hand"
    )


# ── confirm gate ─────────────────────────────────────────────────────────────
GateCode = Literal[
    "MATERIAL_MISSING",
    "BOUNDING_BOX_MISSING",
    "NO_FEATURES",
    "PARAM_MISSING",
    "FACE_UNKNOWN",
    "AXIAL_POSITION_MISSING",
    "TURNING_AXIS_UNCLEAR",
    "STOCK_MISSING",
    "STOCK_MATERIAL_MISMATCH",
    "STOCK_TOO_SMALL",
    "PARAM_NOT_ALLOWED",
    "TOLERANCE_TYPE_SUSPECT",
    "STOCK_SHAPE_MISMATCH",
    "UNASSIGNED_FACT",
    "AXIAL_OVERLAP",
    "AXIAL_OVERLAP_UNCERTAIN",  # a warning only (PartModelOut.warnings)
]


class GateIssue(BaseModel):
    code: GateCode
    feature_id: str | None = Field(None, description="Set for per-feature issues")
    feature_type: str | None = None
    param: str | None = Field(None, description="PARAM_MISSING: the missing param")
    source_ref: str | None = Field(None, description="UNASSIGNED_FACT: the fact")
    message: str


class RejectedFeature(BaseModel):
    """A feature from generation that was not stored (e.g. a source_ref that does not
    exist in the verified data)."""

    feature: dict[str, Any]
    reasons: list[str]


# ── requests ─────────────────────────────────────────────────────────────────
class GenerateRequest(_Strict):
    stock: Stock | None = Field(
        None, description="User-entered stock (source 'user'); otherwise one is suggested"
    )
    allowance_per_side_mm: float | None = Field(
        None, ge=0, le=50, description="For the suggestion; default from config"
    )

    @model_validator(mode="after")
    def _user_stock(self):
        if self.stock is not None and self.stock.source != "user":
            raise PydanticCustomError(
                "stock_source", "stock given with the request must have source 'user'"
            )
        return self


class PartModelPatchRequest(_Strict):
    """RFC 6902 operations on the draft, as in Module 2. Paths start with /material,
    /bounding_box, /features or /stock; the result must still be a valid part model."""

    expected_revision: int
    expected_version: int | None = Field(
        None, description="If given, act only if this is still the latest version"
    )
    operations: list[PatchOperation] = Field(min_length=1)


class StockSuggestionRequest(_Strict):
    allowance_per_side_mm: float | None = Field(
        None, ge=0, le=50, description="Default: STOCK_ALLOWANCE_PER_SIDE_MM"
    )
    expected_revision: int | None = Field(
        None, description="If given, act only if the draft is still at this revision"
    )
    expected_version: int | None = Field(
        None, description="If given, act only if this is still the latest version"
    )


class PartModelConfirmRequest(_Strict):
    expected_revision: int | None = Field(
        None, description="If given, confirm only if the draft is still at this revision"
    )


# ── responses ────────────────────────────────────────────────────────────────
class PartModelOut(BaseModel):
    part_model_id: uuid.UUID
    drawing_id: uuid.UUID
    verification_id: uuid.UUID
    verification_version: int = Field(description="The confirmed verification snapshot used")
    version: int
    status: PartModelStatus
    revision: int
    features_json: PartFeatures
    stock_json: Stock | None = None
    missing_fields: list[GateIssue] = Field(
        description="What stops confirming; empty when it can be confirmed"
    )
    warnings: list[GateIssue] = Field(
        default_factory=list,
        description="Worth checking, but they do not stop confirming (AXIAL_OVERLAP_UNCERTAIN)",
    )
    can_confirm: bool
    rejected_features: list[RejectedFeature] = Field(
        description="Features Gemini proposed that were not stored, with the reasons; "
        "the user can add them by hand"
    )
    generation_notes: list[str] = Field(description="What generation could not fill in")
    generated_by: str
    generation_model: str | None = None
    prompt_version: str | None = None
    created_at: ISTDatetime
    updated_at: ISTDatetime
    confirmed_at: ISTDatetime | None = None
    confirmed_by: str | None = None


class PartModelGenerated(PartModelOut):
    stock_suggestion: StockSuggestion | None = Field(
        None, description="Set when no stock was given with the request"
    )


class PartModelWithSuggestion(PartModelOut):
    stock_suggestion: StockSuggestion
