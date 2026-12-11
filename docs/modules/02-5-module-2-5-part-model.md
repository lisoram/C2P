# Module 2.5 — Part Model (Features + Stock)

Between Module 2 (verification) and Module 4 (process plan). From a confirmed verification it
builds a part model (material, bounding box, features with `source_refs` into the verified
facts, `unassigned_facts`) and a stock definition; the user reviews and confirms both, and
Module 4 reads only confirmed part models. Module 1, 2 and 3 code is not changed.

Branch `feature/m2.5-part-model`, based on `feature/m3-shop-setup` (it uses Module 3's tooling
tables); it goes into `dev` after Module 3.

## Decisions (agreed with the team before Step 1)
- **Feature types** are the tooling DB's `feature_types` codes (`HOLE`, `THREADED_HOLE`,
  `COUNTERBORED_HOLE`, `POCKET`, `OD_CYLINDER`, … 21 codes), not the spec's 12-type list:
  `feature_operation_rules` (tool selection) and Module 4 key on them, so there is no third
  vocabulary to map.
- **Material** is a tooling `materials.material_code` (e.g. `AL_6061_T6`), resolved from the
  verified material through `material_aliases`. `stock_catalog` stores the code and the
  confirm gate compares codes, not free text.
- **Which verification.** A part model points at the confirmed verification *snapshot*
  (`verification_versions`: `verification_id` + `verification_version`), not the editable
  `verifications` row. Reopening a verification for editing does not change what an existing
  part model was built from; generation uses the latest confirmed version.
- **`source_refs`** use the spec's form `"<section>[<index>]"` (e.g. `"dimensions[0]"`),
  indexes into that snapshot's `verified_json` — stable, because snapshots never change.
- **Module 1 already links facts** (`dimensions.feature_ref`, `tolerances.dimension_ref`,
  `threads/gdt/surface_finish.feature_ref`, and a `features` section). Feature structuring
  sends those links to Gemini as grounding and checks them.
- **Module 4 note (not built here):** the spec's `machines_catalog` would duplicate Module 3's
  `machines` table, which already has the work envelope (`x/y/z_travel_mm`,
  `max_turning_dia_mm`, `max_turning_len_mm`) and per-shop availability (`shop_machines`).
  To be settled when Module 4 is planned.

## Step 1 — tables (migration 0006)
`stock_catalog`: `id`, `shape` (`block | plate | round_bar`), `material_code`, `dimensions`
(mm; `{x,y,z}` for block/plate, `{diameter,length}` for round bar — keys, positive numbers and
no extra keys enforced by a check constraint), `available`; one row per size
(`uq_stock_catalog_size`). 20 sample rows (aluminium 6061-T6 / 6082-T6 blocks, plates, bars;
mild steel E250 blocks and plates; EN3B and EN8 bars) are inserted by the migration with ids
derived from their content (uuid5), so every database has the same ids.
`material_code` has **no foreign key**: `load_seed --reset` truncates `materials` with
CASCADE (that would empty the stock catalogue) and on a fresh database the migration runs
before the tooling seed is loaded. A test checks every code exists in `materials`.

`part_models`: as in the spec, plus
- `verification_version` (composite foreign key to `verification_versions`),
- `revision` (optimistic locking for PATCH, the Module 2 pattern), `updated_at`,
  `confirmed_by` (until auth exists).

Constraints: `(drawing_id, version)` unique, `version >= 1`; status
`draft | blocked_missing_fields | confirmed`; `confirmed_at` set exactly when confirmed; a
confirmed row has stock. A trigger refuses **any** update of a confirmed row (Module 4 can
rely on it never changing); deleting the drawing still removes its part models.

ORM models: `app/models/part_model.py` (registered in `alembic/env.py`).
Tests: `tests/integration/test_part_model_tables.py`.

## Step 2 — Pydantic models (`app/schemas/part_model.py`)
- `PartFeatures` (= `features_json`): `material` {`material_code`, `raw_text`,
  `source_refs`}, `bounding_box` {x, y, z, unit mm, `source_refs`} (a round part:
  x = y = diameter, z = length), `features`, `unassigned_facts`.
- `Feature`: `id` (`F1`, `F2`…), `type` (tooling code), `params`, `tolerance` and
  `surface_finish` (text as on the drawing), `location` {`face`, `note`,
  `face_acknowledged`}, `source_refs`, `confidence`, `origin`.
- `params` has exactly the tooling attribute names (`diameter`, `depth`, `through`,
  `thread_designation`, `it_grade`, `ra`, … 23 in all), typed and range-checked; unknown keys are
  rejected. Required ones per type (`REQUIRED_PARAMS`, copied from
  `feature_types.required_attributes`) are *reported* (`Feature.missing_params()`), not
  rejected, so a partly read feature is kept for the user to complete.
- Traceability: a generated feature needs at least one `source_ref`; a feature the user adds in
  review (`origin: "user"`) may have none. A ref may be shared by two features but cannot be
  both used and listed in `unassigned_facts`; ids and refs may not repeat.
  `PartFeatures.used_refs()` gives every ref in use (for the "nothing silently dropped" check).
- `Stock` (= `stock_json`): `shape`, `dimensions` ({x,y,z} for block/plate,
  {diameter,length} for round bar, must match the shape), `material_code`, `source`
  (`user | suggested`); a suggested stock also records `allowance_per_side_mm` and the
  `catalog_id` it came from. `StockSuggestion` carries `status: suggested | no_stock_fits`.
- Requests: `GenerateRequest` (optional user stock, allowance), `PartModelPatchRequest`
  (Module 2's RFC 6902 `PatchOperation`s + `expected_revision`), `StockSuggestionRequest`,
  `PartModelConfirmRequest`. Responses: `PartModelOut` (with `missing_fields: GateIssue[]`,
  `can_confirm`), `PartModelGenerated` (+ `rejected_features`, `stock_suggestion`).
- Strict models (`extra="forbid"`). The Gemini output schema (Step 4) is a separate model:
  Gemini rejects `additionalProperties`.

Tests: `tests/unit/test_part_model_schemas.py`; the vocabularies are checked against the
database in `test_part_model_tables.py` (feature types, required params, param names,
material-code form).

## Step 3 — stock suggestion (`app/services/part_model/stock.py`)
Pure functions (no database, clock or randomness): same bounding box + allowance + catalogue →
same stock.
- `suggest_stock(bbox, material_code, catalog, allowance_mm, round_part=…)`:
  1. needed size = bounding box + allowance on every side (default
     `STOCK_ALLOWANCE_PER_SIDE_MM` = 3 mm, from `.env`);
  2. a round part gets a round bar (diameter = the larger of x / y, length = z), a prismatic
     part a block or plate;
  3. a size holds the part if it is at least the needed size **and** larger than the part on
     every axis (so zero allowance still needs bigger stock, matching the confirm gate); the
     part may be turned 90° (sorted sizes compared);
  4. the smallest available size by volume wins (ties: shape, size, id), and its dimensions
     are returned in the part's axes (largest stock size along the part's largest axis).
- Status when nothing is suggested: `missing_input` (no material or bounding box),
  `no_stock_fits` (no stock of that material and kind, or every size too small) or
  `not_available` (only sizes marked not available would fit). The reason says which, with the
  size needed, and asks the user to enter stock by hand.
- `is_round_part(features)`: true if any feature has a rotational-only type
  (`ROTATIONAL_TYPES` = tooling `feature_types.domain = 'rotational'`). Types valid on both
  (`HOLE`, `CHAMFER_EDGE`, …) don't decide it.
- `stock_fits(bbox, stock, round_part=…, allowance_mm=0)`: the same check for any stock,
  including user-entered stock; the confirm gate will use it. A prismatic part in a round bar
  needs its cross-section diagonal inside the diameter (any axis may be the bar axis).

Tests: `tests/unit/test_stock_suggestion.py` (written first); the seeded catalogue is checked
in `test_part_model_tables.py`.

## Build order (spec)
1. ~~Migration + seed for `stock_catalog`; `part_models` table.~~ Done.
2. ~~Pydantic models: Feature, Stock, PartModel (with enums).~~ Done.
3. ~~Stock suggestion service (pure function, unit tested first).~~ Done.
4. Feature structuring service (Gemini call, `source_refs` validation, `unassigned_facts`).
5. Confirm gate service + endpoints.
6. Frontend review screen.
7. Tests: unit tests for services 3–5, one integration test per endpoint.
