# Data dictionary

Tables are listed in load order. Full column definitions and constraints are in `schema/001_tooling_reference.sql`.
Units: mm, degrees, m/min, mm/rev, mm/tooth.

## A. Provenance

**`data_sources`**: one row per source (standard, vendor catalogue, handbook, public listing, C2P rule or assumption). Every other table points here through `source_id`. `source_kind` tells you how much to trust a number:
`standard` > `vendor_catalog` > `vendor_guidance` / `handbook` > `public_listing` > `derived_rule` > `c2p_assumption`.

## B. Workpiece materials

| Table | What it holds | Key columns |
|---|---|---|
| `iso_material_groups` | the six ISO 513 letters with their colour codes | `iso_group` P/M/K/N/S/H |
| `vdi_material_groups` | VDI 3323 sub-groups 1–41 (e.g. 2 = carbon steel ≥ 0.25 %C annealed, 14 = austenitic stainless) | `vdi_group`, `iso_group`, `hardness_hb` |
| `materials` | 54 concrete grades in a given condition | `material_code` (`EN8_C40`, `SS304`, `AL_6061_T6`), designations in every system, `equivalence_confidence` |
| `material_aliases` | every name a drawing might use, normalised (upper-case, no spaces, dots, dashes or slashes) | `alias_normalized` → `material_code` |

Matching a drawing's material text: `normalize(text)` → look it up in `material_aliases`. If it isn't found, Module 2's verification gate should ask the user.
**Hardness overrides the condition.** If the drawing says "harden to 50 HRC" and the feature is machined after heat treatment, treat the material as ISO H (VDI 38/39).

## C. Standards lookups

| Table | Use |
|---|---|
| `iso13399_parameters` | 214 ISO 13399 symbols and definitions (DC, LU, APMX…); the vocabulary of `tools` columns and `tools.params` |
| `metric_threads` | 28 metric threads (ISO 261/262): pitch, **tap drill for cutting taps** (D − P rounded to a standard drill, DIN 336) and **for forming taps** (D − P/2) |
| `fastener_holes` | ISO 273 clearance holes (fine/medium/coarse) and counterbore diameters for ISO 4762 socket-head screws |
| `ream_allowances` | stock to leave before reaming, by diameter (general / hardened) |

## D. Tools

**`tool_types`** (46): the functional kind of tool. Important flags:
- `is_insert`: the row is an insert; it needs a holder whose `insert_interface` matches.
- `is_holder`: the row carries inserts or tools (turning holder, cutter body, boring bar, collet chuck).
- `cutting_family`: key into `cutting_data.tool_family`.
- `key_params`: which ISO 13399 values matter when selecting this type.

**`tools`** (5,413): one row per tool. `origin` is either `generic_standard` (defined by DIN/ISO, brand-neutral) or `vendor` (a real Sandvik ordering code).

| Column group | Columns | Notes |
|---|---|---|
| identity | `tool_code`, `tool_type`, `name`, `origin`, `vendor`, `vendor_ordering_code`, `product_family`, `generic_equivalent` | `generic_equivalent` links a vendor row to the generic row it can replace |
| material | `substrate_code`, `coating`, `grade_class` | `grade_class` = ISO 513 application class of inserts (P25, M30, K15, N10, S15, H10) |
| geometry | `dc_mm`, `dc_max_mm`, `lu_mm`, `apmx_mm`, `oal_mm`, `dcon_mm`, `nof`, `re_mm`, `sig_deg`, `kapr_deg`, `depth_ratio_max`, `hole_tol_capability` | ISO 13399 names; `hole_tol_capability` = tolerance the tool produces (H7 reamer, H9 carbide drill) |
| threading | `thread_designation`, `tp_mm`, `thread_class`, `min_thread_d_mm`, `hole_type` | thread mills / threading bars: `min_thread_d_mm` = smallest thread they can cut |
| inserts / holders | `insert_iso_code`, `insert_interface`, `chipbreaker_class` (F/M/R), `cw_mm`, `hand`, `shank_h_mm`, `shank_b_mm`, `min_bore_mm` | inserts and holders pair up on `insert_interface` |
| machine side | `machine_interface`, `clamp_min_mm`, `clamp_max_mm`, `coolant_through` | collet chuck clamps `dcon_mm` within its range |
| provenance | `dimension_basis`, `params`, `source_id`, `source_page` | `dimension_basis`: `standard_table` / `vendor_catalog` / `nominal_rule` |

**`tool_material_suitability`**: (tool, ISO group) → `first_choice` / `good_choice` / `not_recommended`. No row means "no statement". Holders have no rows; their inserts carry the rating.

## E. Process knowledge

| Table | What it holds |
|---|---|
| `feature_types` | 21 drawing features (HOLE, THREADED_HOLE, POCKET, OD_CYLINDER…), each with the attributes Module 3 must read from the verified data |
| `operation_types` | 40 operations; `machine_kind` is milling / turning / both / external; `outsourced_by_default` is true for grinding, honing and gun drilling |
| `operation_tool_types` | which tool types can do an operation, ranked by `preference` |
| `process_capability` | the best and typical IT grade and Ra per operation. This is why an H7 hole gets a reamer and an IT5 diameter gets ground |
| `feature_operation_rules` | the rule book: `feature_type`, `priority`, `conditions` (JSON) |
| `rule_operations` | the ordered steps of a rule: `operation`, `preferred_tool_type`, `size_rule`, `size_param`, `optional` |

**Condition keys** (all optional; every one present must hold): `dia_min/max`, `depth_ratio_min/max`, `it_min/max`, `ra_min/max`, `through`, `thread_series`, `pitch_min/max`, `iso_groups`, `iso_groups_not`, `hardness_hrc_min`, `width_min/max`, `flatness_min/max`. Every feature type ends with a catch-all rule `{}`.

**Size rules** turn a feature into a tool size. For example, `REAM_PREDRILL` is D minus the ream allowance, rounded down to 0.1, and `D_MINUS_P` is the tap drill from `metric_threads`. The full vocabulary is in the schema comment above `rule_operations`.

## F. Cutting data

`material_cutting_classes` (14) groups VDI groups that share cutting data (`P_LOW` = VDI 1–2 … `H_HIGH` = VDI 39).
`cutting_data` (730) holds starting values keyed by `tool_family` × `substrate_code` × `cutting_class` × `application` × diameter band:
`vc_min/max` (m/min), feed (`fn_mm_rev`, `fz_mm_tooth`, or `pitch` for taps/threading), `ap` range, and `confidence`.
Spindle speed `n = 1000·vc / (π·D)`; table feed `vf = fz·z·n` or `fn·n`. Start in the middle of the range.

## G. Machines & shop (Module 3)

| Table | What it holds |
|---|---|
| `machine_types` | VMC_3AX, VMC_4AX, VMC_5AX, HMC_4AX, CNC_LATHE_2AX, TURN_MILL, DRILL_TAP_CENTER |
| `machine_type_operations` | which operations a machine type can do |
| `machines` | the machine catalogue: 3 LMW models, 1 typical VMC, 5 generic profiles; `origin = 'user_entered'` for machines users add |
| `shops` | `DEV-SHARED` (`is_default = true`, the shared dev shop) and `DEMO-BLR-01` (`is_sample = true`). Later, one row per user or company |
| `shop_machines` / `shop_tool_inventory` | **Step 1** `qty_owned`; **Step 2** `qty_available` (0…owned) plus `unavailable_reason` (tools: in_use / worn / regrind / lost / other; machines: running_job / maintenance / breakdown / other), and `availability_updated_at/_by` |
| `inventory_events` | append-only change log: added / removed / qty_owned_changed / availability_changed / kit_applied, with old and new values and who made the change |
| `starter_kits`, `starter_kit_tools`, `starter_kit_machines` | one-click selections (`TYPICAL-JOB-SHOP`) |
| `tool_requests` | **future scope**: tickets for tools missing from the catalogue, with AI-filled specs that stay unverified until an admin approves |
| view `shop_inventory_warnings` | setup-screen warnings (insert_without_holder, holder_without_insert, no_machine_for_tool) |

Rules the database enforces itself: `qty_owned > 0` (to stop owning something, delete the row), `0 ≤ qty_available ≤ qty_owned`, and only one default shop.

The demo shop mirrors the starter kit with a few things busy, so Step 2 can be shown. The LMW JV 40 is running a job, M8 spiral-flute taps are 2 of 3 free, the Ø10 4-flute end mill is in use, and the Ø8 HSS reamer is worn.
