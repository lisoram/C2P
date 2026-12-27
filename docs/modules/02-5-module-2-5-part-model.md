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
  `confirmed_by` (the logged-in user's name),
- `generation_json` (JSONB, default `{}`; migration **0007**, Step 5): what generation
  reported — model, prompt version, rejected features with reasons, notes.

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
- `Feature`: `id` (`F1`, `F2`…), `type` (tooling code), `params`, `tolerances`,
  `surface_finishes`, `location` {`face`, `note`, `face_acknowledged`, `axial_position`
  {`from_end` left|right, `distance_mm`} — Step 5, for turned features}, `source_refs`,
  `confidence`, `origin` (`generated | user`), `user_edited` (Step 5: a generated feature
  changed by the user in review).
- `FeatureTolerance` {`source_ref`, `tol_type`, `fit_code`, `upper_mm`, `lower_mm`, `text`,
  `text_unit`} and `FeatureFinish` {`source_ref`, `parameter`, `value` (µm), `unit`, `text`,
  `text_unit`}: every number is mm (µm); `text` is the drawing's own text and `text_unit` says
  which unit its numbers are in. (Changed in the Step 4 fix, see below: the spec's single
  `tolerance` / `surface_finish` strings could hold inch numbers next to mm values.)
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
  `can_confirm`, `rejected_features`, `generation_notes`), `PartModelGenerated` (+
  `stock_suggestion`, optional) and `PartModelWithSuggestion` (+ `stock_suggestion`).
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
  2. a round part gets a round bar, a prismatic part a block or plate. A round part's
     length is along `turning_axis(bbox)` (Step 5 fix 3): the user's
     `bounding_box.turning_axis` if set; else the odd side when exactly two sides are equal
     (to 0.001 mm), whatever order they were written in (Gemini wrote the locknut as
     216.9 × 89.5 × 89.5, length first); else **nothing is guessed** — all three sides equal or
     no two equal gives `missing_input` ("Turning axis unclear: …, pick it") and the gate
     reports `TURNING_AXIS_UNCLEAR`. The diameter is the larger of the other two sides;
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

## Step 4 — feature structuring (`app/services/part_model/`)
`structuring.structure_features(verified, file_contents, aliases)`: one Gemini call, then
deterministic checks. The model is `PART_MODEL_GEMINI_MODEL` (empty = `GEMINI_MODEL`, the
default); `generate_with_model` is Module 1's `generate` with that model — same retries,
fallback after a 503 (`GEMINI_FALLBACK_MODEL`), usage log (`purpose="part_model"`) and errors;
budget `PART_MODEL_TIMEOUT_S` = 180 s. (Module 1's `generate` always uses `GEMINI_MODEL`; it is
reused through its internal helpers, not changed.)
- **Input to Gemini:** the original file (Module 1's `build_model_input`: image/PDF as is,
  DXF/DWG/STEP as the parsed JSON) + the verified facts, one line per ref, with Module 1's
  links (`feature_ref`, `dimension_ref`) rewritten as refs. Prompt:
  `prompts/structure_features.md` (`PROMPT_VERSION = part-model-structure-v1`); its feature
  type table is generated from the code, so it always matches the 21 codes and their params.
- **Gemini's answer** uses a loose schema (`GeminiPartModel`, no `additionalProperties`),
  parsed feature by feature, so one bad feature does not lose the others.
- **A feature is rejected** (not stored; returned in `rejected_features` with all reasons, and
  logged) only when it has no valid `source_ref` left, or it is not a feature at all (not an
  object, unknown type, a `Feature` model error at a field that cannot be cleared). Since
  Phase A (24 Dec 2026) everything else is cleared, not rejected (confidence `low`, a
  generation note says why): a `source_ref` that does not exist is dropped (one listed twice
  is kept once); a param number that is not a number (in mm) of the facts it cites - from
  another fact, an inch number as written, or in no fact at all - is cleared; a param whose
  number is a cited fact's value that its own text or limits contradict (Module 1 checks 18 /
  19 on the snapshot) is cleared, and `fill_depth` does not fill it back; a `Feature` model
  error at a param or a location field clears that field and the feature is validated once
  more; a tolerance / finish fact that does not make a valid entry is left out of
  `tolerances` / `surface_finishes`. The facts of a rejected feature become unassigned, and
  block confirmation when required (below). Accepted features are numbered F1, F2… in
  Gemini's order.
- **Location note (Step 5 fix 1):** free text, so it never rejects a feature. A note with a
  number not in the cited facts (e.g. "2.75 [69.9]" on an inch drawing) is cleared, the
  feature's confidence set to `low`, and a generation note records it with the original text
  ("F3 (ID_BORE): location note cleared and confidence set to low - …"). Prompt
  `part-model-structure-v2`.
- **Tolerances and surface finishes are not written by Gemini**: they are built from the
  tolerance / surface-finish facts the feature references (numbers in mm / µm from the facts,
  the drawing's text kept with its `text_unit`). Gemini only has to reference the facts.
- **Bounding box:** same checks; if it fails or is missing it is left out with a note.
- **Material:** not from Gemini — `material.resolve_material` looks the verified base material
  (grade + condition, grade, raw text) up in `material_aliases`, normalised exactly like
  `tools/tooling_db/resolve_feature.py`. Exact match only; unmatched or conflicting → code
  null + a note, and the user picks it. All material facts are the material's refs.
- **`unassigned_facts` is computed:** every verified fact not used by the material, the
  bounding box or a kept feature (Gemini's own list is ignored). Every fact is therefore
  used or listed — the acceptance criterion holds by construction and is tested.
- **Required facts (Phase A, 24 Dec 2026):** `unassigned_required` is computed with it: the
  unassigned facts that Module 1's priority table makes P1 (`facts.required_refs`: features,
  dimensions other than chamfer / radius / angle / location and title-block ones, tolerances
  other than general, threads, GD&T frames), minus those in `set_aside`. The material,
  notes and GD&T datum markers are never required (datum markers not until Phase D can
  store datums); surface finishes (P2) are not required (Phase B decided that an unlinked
  finish is a warning only). Each required unassigned fact blocks confirmation (`UNASSIGNED_FACT`) until it is
  attached to a feature or set aside with a reason (`set_aside: [{ref, reason}]`). Drafts
  stored before Phase A get both lists at their next generation or edit.
- **Inch drawings** (more inch than mm dimensions; Module 1 records the unit):
  `facts.in_mm` converts dimension values, tolerances (in their dimension's unit), thread
  depths and GD&T values to mm (4 decimals, exact for inch values given to 3 decimals:
  0.001" = 0.0254 mm) and µin roughness to µm (standard Ra series: 63 µin = 1.6 µm) *before*
  Gemini sees the facts, so Gemini copies mm values and never converts. Numeric params must
  use the mm numbers (the inch value written in a converted fact's text is not accepted; in a
  location note it clears the note, see above); a thread designation stays as written (3/8-16 UNC). A chamfer's angle is
  never converted. **No number has an unclear unit:** tolerance and finish numbers are mm / µm,
  and their drawing text is labelled with `text_unit` (`inch` / `uin` on an inch drawing).
- Failures (Gemini error, timeout, output not JSON / not the expected shape) raise
  `ModelError`; nothing is produced, so nothing is stored (Step 5).

Live check (11 Dec 2026, `gemini-3.5-flash-lite`, the two confirmed drawings in the dev
database): the turned bush (mm, 28 facts) → bounding box 76 × 64 × 64, 4 OD cylinders, 2
chamfers, material `GENERIC_STEEL` ("STEEL"); the inch locknut (73 facts) → 10 features in mm
(e.g. bore Ø73.482), bounding box 216.916 × 89.535 × 89.535, nothing rejected. One run hit
Gemini 503 "high demand" after retries → `ModelError`, as designed.

Model comparison (17 Dec 2026, locknut 5.jpeg, 73 facts, one attempt each, after the fix):

| Model | Features | Rejected | Unassigned | Time |
|---|---|---|---|---|
| `gemini-3.5-flash-lite` (default) | 8 | 1 | 42 | 6 s |
| `gemini-3.5-flash` | 5 | 5 | 46 | 56 s |

`gemini-3.5-flash` fills more params (bore depths, Ra) but writes location notes with the
drawing's inch and bracketed mm numbers ("2.75 [69.9]"), which are not numbers of the facts
in mm, so 4 of its 5 rejections are for the note only. Both models paired the 76.2 mm bore with
the 2.766–2.770" (70.26–70.36 mm) limits — a grouping error no number check can catch; the user
must review it (Step 6 shows each tolerance's drawing text next to the feature for this).

Rerun after fix 1 (17 Dec 2026, one attempt each, no retries or fallback): `gemini-3.5-flash-lite`
9 features / 2 rejected / 37 unassigned in 11 s, 0 location notes cleared (both rejections:
`params.length` 216.916 not in the cited facts; the same bore/limits pairing error again);
`gemini-3.5-flash` failed with 503 "high demand" after 3 s and was not retried. Lite's own
numbers changed between runs (8/1/42 → 9/2/37): the call does not set temperature 0.
Decided: default `gemini-3.5-flash-lite`, configurable with `PART_MODEL_GEMINI_MODEL`.

No confirmed milled (prismatic) drawing exists in the dev database yet: both confirmed drawings
are turned parts, and the unconfirmed extractions (1.jpeg, 3.jpeg, 4.jpeg) list bores, grooves
and diameters too. `location.face` on milled parts is untested live.

Tests: `tests/unit/test_part_model_structuring.py` (Gemini replaced by a stand-in; both
acceptance criteria checked on every result); the optional params and type names are checked
against the database in `test_part_model_tables.py`.

## Step 5 — confirm gate + endpoints
### Confirm gate (`gate.py`, pure)
`gate_issues(part, stock)` returns **every** unmet condition, in this order (empty = can be
confirmed):

| Code | Condition |
|---|---|
| `MATERIAL_MISSING` | part `material_code` resolved |
| `BOUNDING_BOX_MISSING` | bounding box present |
| `TURNING_AXIS_UNCLEAR` | round part: `stock.turning_axis()` known (fix 3); when unclear, the stock-fits check is skipped |
| `NO_FEATURES` | at least one feature |
| `PARAM_MISSING` | per feature, one issue per missing required param: "F3 (POCKET): depth missing" |
| `AXIAL_POSITION_MISSING` | rotational feature types (`ROTATIONAL_TYPES`): no face check, but `location.axial_position` (`from_end` left/right + `distance_mm`) is required |
| `FACE_UNKNOWN` | any other feature: face not `unknown`, unless `face_acknowledged`; on a round part an axial position also places it (fix 2) |
| `STOCK_MISSING` | stock present |
| `STOCK_MATERIAL_MISMATCH` | stock `material_code` = part `material_code` |
| `STOCK_TOO_SMALL` | `stock.stock_fits()` (Step 3, not rewritten) |
| `PARAM_NOT_ALLOWED` | no param outside the type's params (rows stored before the rule) |
| `TOLERANCE_TYPE_SUSPECT` | no `limits` tolerance with zero / negative values or values under 10 % of its nominal |
| `STOCK_SHAPE_MISMATCH` | round bar for a round part, block / plate otherwise, unless `stock.shape_acknowledged` |
| `UNASSIGNED_FACT` | every required verified fact used by a feature (or the bounding box) or set aside with a reason; one issue per fact, `source_ref` set (Phase A) |

Missing params **block** confirm; a feature with missing params is still stored. Types valid
for both domains (e.g. `CHAMFER_EDGE`, `HOLE`) are not rotational; on a round part (one with a
turned-only feature, `is_round_part` as in Step 3) they may use an axial position instead of a
face (fix 2), on a prismatic part they need a face or an acknowledgement as before.
Structuring asks Gemini for `axial_position` on turned features (and allows it for holes and
chamfers on a turned part); its distance must be a number of the referenced facts (0 = the end
itself is allowed), otherwise it is cleared, not rejected (Part A 3 below). The stored status follows the gate on every write: `draft` when it passes,
`blocked_missing_fields` otherwise.

### Endpoints (`app/api/v1/part_model.py`)
| Method + path | Does | Errors |
|---|---|---|
| `POST /drawings/{id}/part-model` | generate a new version (201); body optional: user `stock`, `allowance_per_side_mm`; returns the model + `stock_suggestion` | 404 `DRAWING_NOT_FOUND`; 409 `VERIFICATION_NOT_CONFIRMED`, `GENERATION_IN_PROGRESS`; 422 `UNKNOWN_MATERIAL`; 503 `AI_UNAVAILABLE` |
| `GET /drawings/{id}/part-model` | latest version + `missing_fields` (gate) + `rejected_features` + `generation_notes` | 404 `DRAWING_NOT_FOUND`, `PART_MODEL_NOT_FOUND` |
| `PATCH /drawings/{id}/part-model` | JSON Patch (Module 2's `PatchOperation`) on `/material`, `/bounding_box`, `/features`, `/stock` with `expected_revision` | 409 `STALE_REVISION`, `PART_MODEL_CONFIRMED`; 422 `INVALID_PATCH`, `SCHEMA_VALIDATION_FAILED`, `UNKNOWN_SOURCE_REF`, `UNKNOWN_MATERIAL` |
| `POST /drawings/{id}/part-model/stock-suggestion` | suggest from the catalogue (optional `allowance_per_side_mm`, `expected_revision`); a suggestion found becomes the stock, otherwise nothing changes | 409 `STALE_REVISION`, `PART_MODEL_CONFIRMED` |
| `POST /drawings/{id}/part-model/confirm` | gate, then confirm (optional `expected_revision`); already confirmed → 200 with it unchanged | 409 `PART_MODEL_INCOMPLETE` (`details.issues` = the full gate list), `STALE_REVISION` |
| `POST /drawings/{id}/part-model/assistant` | `{message, version, revision, history}`: the drawing assistant (see Module 2's doc); writes nothing. PATCH and stock-suggestion also take `expected_version` | 409 `STALE_REVISION`; 404 `PART_MODEL_NOT_FOUND` |
| `GET /stock` | the stock catalogue (filters `material_code`, `shape`) | |

Generation reads the **latest confirmed verification snapshot**, and only while the
verification is confirmed (one reopened for editing → 409). The structurer is a FastAPI
dependency (`get_structurer`): the original file from GridFS through Module 1's
`build_model_input` (without Module 1's extraction instruction) + the snapshot → Step 4.

### Rules
- **Versions:** each generation inserts version max + 1; rows are never deleted, so a number is
  never reused. **A failed generation writes nothing:** the previous version is untouched.
- **Revisions count per drawing:** a new version starts one above the drawing's highest
  revision, so a client holding a previous version's revision gets `STALE_REVISION`, never an
  edit of the wrong version.
- **One generation per drawing at a time:** a transaction-scoped Postgres advisory lock
  (`pg_try_advisory_xact_lock(hashtextextended('part_model:<drawing id>', 0))`) is taken before
  the Gemini call and held until the new version commits. A second request gets 409
  `GENERATION_IN_PROGRESS` at once (before any Gemini call), across workers and servers. The
  lock ends with its transaction, so a crash or error never leaves it stuck. Cost: one database
  connection is held per running generation.
- **A confirmed part model is final** (decision): PATCH and stock-suggestion answer 409
  `PART_MODEL_CONFIRMED`; to change it, generate a new version (a new draft). The database
  trigger from Step 1 also refuses any update of a confirmed row.
- **PATCH:** features are edited one at a time (`add /features/-`, `replace`/`remove
  /features/<n>`, or a path inside one); replacing the whole list is refused. `id`, `origin`
  and `user_edited` are set by the server: an added feature gets the next id and
  `origin: "user"` and goes through the same gate; a generated feature the user changed gets
  `user_edited: true` (it keeps `origin: "generated"` and its `source_refs`). A changed stock
  becomes `source: "user"` (catalogue id and allowance cleared). `unassigned_facts` is
  recomputed from the snapshot. Values are validated strictly ("10" is not a number); every
  `source_ref` must exist in the snapshot and every material code in tooling `materials`.
  Since Phase A: `unassigned_required` is recomputed too, and every feature's `tolerances` /
  `surface_finishes` are built again from its `source_refs` (a feature added by hand with refs
  gets their tolerance and finish; a value the client writes there is replaced).
  `set_aside` is edited like a list (`add /set_aside/-` with `{ref, reason}`, `remove
  /set_aside/<n>`); the reason is required (1-300 characters); only an unassigned fact can be
  set aside (422 `SET_ASIDE_NOT_UNASSIGNED`); an entry is removed automatically once its fact
  is assigned. In the review screen, "Add by hand…" on a rejected feature keeps its refs that
  exist (each can be unticked), and the unassigned facts list the required ones first, with a
  set-aside action (one reason for all ticked facts) and "Undo".
- `generation_json` (migration 0007, JSONB) keeps what generation reported: model, prompt
  version, `rejected_features` with reasons, notes (GET and POST return them), plus the
  temperature and Gemini's raw answer (stored only; Part A 1 below).

### Synchronous generation (MVP)
Generation runs inside the request, up to `PART_MODEL_TIMEOUT_S` = 180 s.
- **Any server or proxy timeout in front of the API (uvicorn/gunicorn worker timeout, nginx
  `proxy_read_timeout`, load balancer idle timeout) must be above 180 s**, or the client sees
  a gateway error while the generation still finishes and stores its version.
- **Step 6:** the frontend must show a loading state for the whole call (and disable the
  generate button); on 409 `GENERATION_IN_PROGRESS` it should say a generation is already
  running and reload the part model afterwards.

Tests: `tests/unit/test_part_model_gate.py` (one test per condition, several failures at once,
acknowledged face, user features, the turned locknut's axis order) and
`tests/integration/test_part_model_endpoints.py` (every endpoint on the seeded test database,
Gemini replaced by a fake: rejected features on GET and POST, failed generation, versions,
the lock held by another connection and two overlapping requests, races, the turning-axis
pick). Deliberate-break checks: each gate condition removed in turn → a test fails (13 of 13);
service and database guards (lock, user origin, `user_edited`, user stock, conditional
updates, revision counting) all caught; Step 5 fixes (axial position on round parts, axis
flag, no guessing, user axis, note clearing, low confidence, report entry) 12 of 12.

## Step 6 round — Part A (small fixes)
- **A1 Gemini's raw answer kept:** `generation_json.raw_output` = Gemini's response text exactly
  as returned, before parsing, checks or rejection (and `generation_json.temperature`). Stored
  only; not in API responses (it can be large). A failed generation still stores nothing.
- **A2 temperature 0:** Module 1's `gemini_extractor._config` / `_generate_with_retries` got an
  optional keyword `temperature` (default `None` = not sent, the request is the same as before;
  `tests/unit/test_gemini_temperature.py` compares it with the previous config). Module 1's call
  sites are unchanged. Structuring passes `temperature=0.0` on the main and the fallback call.
- **A3 axial position cleared, not rejected:** like the location note (fix 1). An axial
  distance that is not a number of the cited facts clears `location.axial_position`, sets
  confidence low and adds a generation note ("F1 (OD_CYLINDER): axial position cleared ... (it
  was: 42 mm from the left end). Enter the axial position."). The gate then reports
  `AXIAL_POSITION_MISSING` on a turned feature (on a round part a hole/chamfer needs a face or
  an axial position). An unknown `from_end` is a schema error and still rejects.
- **A4 spec:** the spec now matches the code on every difference listed in the Step 5 report.

Rerun after A2 (17 Dec 2026, locknut 5.jpeg, `gemini-3.5-flash-lite`, one attempt, no retries
or fallback): failed with 503 "high demand" after 3 s; not retried. A later real call from the
review screen (Step 6 check, lite, temperature 0, first attempt) succeeded: 10 features /
0 rejected / 35 unassigned in 5 s, 1 location note cleared.

## Step 6 — review screen (interim frontend)
Same approach as Module 2's verify page; kept apart so it can be replaced without touching
Modules 1–3: `frontend/lib/api/partModel.ts` (like `lib/api/shop.ts`),
`frontend/components/part-model/`, `frontend/app/drawings/[id]/part-model/page.tsx`, and a
list at `frontend/app/part-models/page.tsx` (one "Part models" link in the shared nav,
`app/layout.tsx`, as Module 3 did for /shop). Module 2's pages are not changed; the screen
reads the confirmed snapshot's facts through Module 2's existing
`GET /verification/versions/{n}`.

Backend addition: `GET /api/v1/part-model/vocabulary` (feature types with names, rotational
flag, required / optional params; faces; tooling materials) for the type, face and material
pickers. Read-only, from `part_model.py` and the `materials` table.

Screen states:
| State | What the user sees |
|---|---|
| no part model (GET 404) | "No part model yet" + Generate |
| generating | spinner, seconds counter and bar up to 180 s; every button and editor disabled; previous version stays on screen |
| generation failed (503 `AI_UNAVAILABLE`) | red message "nothing was stored"; the previous version (if any) still shown, unchanged |
| already running (409 `GENERATION_IN_PROGRESS`) | message; the page reloads every 5 s until the new version appears (gives up after 210 s) |
| proxy cut-off (502/504/network) | "the generation may still finish"; same wait-and-reload |
| verification reopened (409) | message with a link to the verification page |
| draft / blocked | editable; each gate issue in red under its feature or in its panel (material, bounding box, stock, features) |
| 409 on confirm (`PART_MODEL_INCOMPLETE`) | `details.issues` replace the shown issues, a red summary, scroll to the first one |
| confirmed | read-only (no editors, pickers or attach), "Generate new version" (asks first; the confirmed version is kept) |
| stale revision (409) | the current model from `details.current` is shown, "please make your change again" |

Feature table: type (name + code), params (missing required ones in red), **each tolerance's
drawing text in quotes with its `text_unit` (MM / INCH) next to the converted mm limits and
its ref**, finishes with their text and unit, location (face / axial position / note),
confidence badge (low = red row with a left bar, and a count above the table), origin
(generated / added by user) and "edited". Editor per row: type picker, params for the type
(required marked), face picker or axial input (rotational types; on a round part also for
holes and chamfers), acknowledge unknown face, note, attach a verified fact, remove.
Side panels: material (resolved code or picker), bounding box (edit; turning-axis picker
x / y / z with each side's size, shown when the gate reports `TURNING_AXIS_UNCLEAR`, or the
axis was picked), stock (current stock, last suggestion's status / reason / needed size, fit
result, suggest with allowance, choose from catalogue, enter by hand), generation notes
(cleared notes and axial positions listed first in red, with the original value). Below:
rejected features with every reason and "Add by hand…" (form pre-filled from the rejected
feature), unassigned facts with their text and "attach to F…". The inch-drawing note is a
banner at the top.

Checked by hand (17 Dec 2026, a copy of the dev database migrated to 0007; the live
`c2p_db` untouched) with Chrome driven by Playwright from a scratch environment: every state
above on the locknut (5.jpeg) and the bush (2.jpeg), including a feature saved through the
editor (stored, `user_edited`, issues 8 → 6), the turning-axis pick after making the box
64 × 63.99 × 76, stock entered by hand and the bush confirmed. Screenshots are outside the
repository. Real Gemini calls from the screen (lite, temperature 0, first attempt each):
locknut 10 features / 0 rejected / 35 unassigned in 5 s, 1 location note cleared; bush
6 features / 0 rejected, 2 axial positions cleared ("8 mm from the left end": 8 is the
shoulder length, not in the cited facts of those features). The bore/limits pairing error on
the locknut (76.2 mm bore with the 2.766–2.770" limits) appeared again; the tolerance text
column shows it.

No frontend unit tests (Module 2 and 3 interim UIs have none); `tsc --noEmit` passes.

## Milled drawing round (C2P_TEST_001 mounting block)
The first milled drawing (80 × 50 × 30 block, ALUMINIUM 6061-T6, third-angle) showed four
problems. Causes (from the stored `raw_output` and the verified snapshot):
1. **Depths missing** (pocket 8, thread 12, slot 6): Gemini cited the depth facts but left
   `depth` empty; the code dropped nothing. The slot's 6 is a dimension with `dim_type` "length"
   in the verified data, so it is not a depth fact.
2. **Faces "top" at high confidence** for the M6 holes and the Ø10 H7 hole (front view): the
   prompt never explained how a view gives a face, Gemini named no view, and nothing checked
   the face. Flash (prompt v2, one attempt) put both on "front".
3. **No quantity; position dimensions unassigned**: the Feature model had no quantity. The
   position dimensions (10, 60, 10, 30, 22, 18, 18, 15) have no `feature_ref` in the verified
   data and Gemini did not cite them.
4. **Material not matched**: grade "6061-T6" normalises to "6061T6", which is no alias; the
   family was not used, there was no temper stripping, and the materials' own names were not
   searched. Also: a fit code ("H7") was labelled "mm".

Fixes (prompt `part-model-structure-v3`; new `enrich.py`; `material.py` rewritten):
- Code fills an empty depth from a cited depth fact (thread depth first for threaded types,
  else a `dim_type` "depth" dimension); several different depths → not filled, note.
- Gemini names the view it read each face from (`face_view` → `location.view`); code caps
  confidence at medium without a view and sets it low when the view shows another face.
- `quantity` (default 1) from the cited Module 1 feature's count; editable.
- `location.position_refs`: dimensions that place the feature (trace the location note, never
  params; count as used). A location/length dimension Gemini put in both lists is a position
  ref unless a param needs it.
- Facts linked in the verified data (feature_ref / dimension_ref, followed through) to a fact
  only this feature cites are attached.
- Material from family + grade against aliases and the materials' names, normalised, temper
  stripped as a fallback; one → used, several → `candidates` (never picked silently).
- `text_unit` null for a tolerance without limits.
- Found on the rerun: lite (v3) typed the Ø10 H7 hole `ID_BORE` (turned), which made the block a
  "round part" (stock suggestion: turning axis unclear). The prompt now marks turned types
  `[turned]` and says a hole in a block is a HOLE; code flags an internal turned type on a part
  with no outside turned feature and no round box section (confidence low, note "change the
  type to HOLE"), without retyping it.

Behaviour changes: a grade + raw text naming two different materials (C45 / EN8 → two codes)
now gives candidates instead of none; the shop's aliases for a bare family word (STEEL →
GENERIC_STEEL) still apply.

Live (17 Dec 2026, `c2p_ui_demo`, one attempt, temperature 0): lite, prompt v3 — 7 features /
0 rejected / 19 unassigned (was 6 / 0 / 31) in 8 s: 4× Ø6.6 top (6 position dims), pocket
40 × 20 depth 8 top, 2× M6 depth 12 front, 2× Ø5 drill depth 15 front, Ø10 H7 depth 20 front,
slot 12 front (no depth, no length), chamfer 1 × 45° unknown; material AL_6061_T6. The rerun
after the ID_BORE fix got a 503 from lite (stopped, not retried; flash not called); that
answer through the final checks flags F5, and after changing it to HOLE the stock suggestion is
a 100 × 75 × 40 AL_6061_T6 block (needed 86 × 56 × 36). Test fixtures: the verified facts,
the v2 and the v3 answers.

### Second round (prompt `part-model-structure-v4`)
Two problems the v3 rerun showed:
1. **Slot face "front"** (it is cut into the bottom face; lite v2 had it right). Cause: rule v3
   tied the face to the view the feature is seen in. Fix: the face is where the tool enters
   (the open side); Gemini also gives `face_view_edge` for a feature cut into an edge of the
   view's outline, and the face check maps view + edge to a face (`enrich.read_face`).
2. **Tap drill as its own HOLE** ("DRILL Ø5 x 15 DEEP" of the 2X M6). The tooling has no
   tap-drill param, so a HOLE in the thread's callout is merged into the THREADED_HOLE (facts
   kept as its source refs, generation note); the prompt says the same.
Also: the prompt asks Gemini to place every unused non-overall dimension (the slot's 34).

Live (22 Dec 2026, `c2p_ui_demo` verified version 2 with the slot's 6 relabelled as depth in
memory: the user's relabel was not saved in any database; one attempt, temperature 0): lite
5 features / 0 rejected / 17 unassigned in 4 s - 4× Ø6.6 thru top; pocket 40 × 20 depth 8 R5
top; 2× M6 depth 12 front with the Ø5 × 15 drill in its source refs (Gemini merged it itself);
Ø10 H7 depth 20 front as HOLE; slot 12 depth 6 bottom (FRONT VIEW, bottom edge; 34 as its
position) - all high confidence. Lite left out the chamfer (`dimensions[30]`, `notes[2]`
unassigned); the slot length (50) is not a slot fact. Material AL_6061_T6, stock a
100 × 75 × 40 block. Flash: 504 "deadline expired" after 180 s (not retried).

### Third round: projection
The projection is read from the verified title block (`facts.projection`) and sent to Gemini
with the view layout (`enrich.projection_text`). The view-edge → face table is per edge as
drawn; which edge is nearest the front view depends on the projection (`enrich.PLACEMENT`,
tested for both). Projection unknown: a top / bottom / side / rear view edge is not used to
check the face (confidence capped at medium, note).

### Final-check round: three findings fixed
Found by the final check on `c2p_db` (22 Dec 2026):
a. the locknut's ID_BORE got `flatness`: params outside a type's list are now refused on new
   data (PATCH 422; Gemini's dropped with a note) and blocked by the gate on stored rows;
b. the bush's "0 / -0.030" is typed `limits` in the verified data: `TOLERANCE_TYPE_SUSPECT`;
   tolerances carry `nominal_mm` from their linked dimension;
c. a 70 × 70 × 82 block passed for the turned bush: `STOCK_SHAPE_MISMATCH`, acknowledgeable.
Stored rows after the change: the locknut draft reads and is blocked by `PARAM_NOT_ALLOWED`
(F2); the bush's confirmed version 1 stays confirmed and now lists `TOLERANCE_TYPE_SUSPECT`.

## End-to-end round (prompt `part-model-structure-v5`)
The run (22 Dec 2026, on `c2p_db` through the review screen, lite with prompt v4): all three
drawings were uploaded, verified, generated, reviewed and confirmed. The mounting block was
confirmed as generated (version 1). The bush (version 3) and the locknut (version 2) needed
fixes by hand. What it found, and the general rule for each (tests on the stored answers in
`tests/unit/test_part_model_e2e_run.py`, plus made-up data for every rule):

| # | Found in the run | Rule now |
|---|---|---|
| 1 | Locknut: OD, through bore and 19X grooves rejected over 216.916 / 88.8746 (numbers of facts they did not cite) | A param number in no cited fact but in another verified fact: param cleared, feature kept, confidence low, the note names the facts. Only a number in no verified fact rejects |
| 2 | Locknut: 19X counted only from the feature's own count | Quantity from "NX" in any feature / thread / note cited or linked (Module 1 links followed upward); a count of 1 is the default, a count above 1 wins |
| 3 | Bush: Ø51 bore typed OD_CYLINDER over Ø55's zone; Ø64 given length 76 | Impossible geometry → confidence low + a note (not a gate block): overlapping outside diameters, a bore not smaller than its OD or the part, a feature longer or larger than the part |
| 4 | Mounting block: lite named no view for any feature, so no face was checked | `face_view` / `face_view_edge` required (nullable) in Gemini's schema |
| 5 | Locknut: box 216.916 (the lower limit of 8.54-8.56") | Box sides at the upper limit of their tolerance (217.424 mm; plus-minus: nominal + plus deviation) |
| 6 | Bush: N8 stored as ra 8 µm | N grades by the ISO 1302 table (N8 → Ra 3.2 µm), the "N8" text kept |
| p | Locknut: the counterbore took the tapped hole's 3/8-16 and 3X | Prompt v5: one callout → one feature, never copy values or counts from another callout |

Also fixed: Module 1's link ids (`dimension_ref: "d8"`) were read as numbers of the drawing,
which made the bush's `ra 8` traceable on Ø55. When a Gemini call fails, the error log now
says why (`failure.kind`: overload, quota, auth, timeout, bad_request...; the error type,
message, code and status); the API answer is unchanged. The Module 1 issues this run found
are in `module-1-extraction-findings.md` (not fixed in Module 1).

### The stored answers through the new code
The answers Gemini gave in the run (prompt v4), checked again with this round's code:

| | Bush (v3 answer) | Locknut (v2 answer) | Mounting block (v1 answer) |
|---|---|---|---|
| Features / rejected | 6 / 0 (before: 1 rejected) | 9 / 0 (before: 3 rejected) | 5 / 0 |
| Quantities | all 1 | grooves 19, tapped holes 3, counterbore 3 (copied, see p) | 4× Ø6.6, 2× M6, the rest 1 |
| Faces / axial positions | turned: axial positions; Ø60 and the OD_PROFILE cleared (8 not in their facts) | OD, bore Ø76.2, holes, thread from the left; Ø73.48 and Ø88.87 from the right; Ø73.66 and the grooves cleared | top, top, front, front, bottom - none tied to a view |
| Confidence | Ø64, Ø51, Ø55 low (three overlap notes); Ø60, OD_PROFILE low (cleared); chamfer medium | OD, bore, grooves, Ø73.66 low; holes medium; the rest high | all medium (no view named) |
| Box | 64 × 64 × 76 | 217.424 × 89.535 × 89.535 (upper limits) | 80 × 50 × 30 |
| Finishes | N8 → Ra 3.2 µm, text "N8"; lite's `ra 8` cleared on Ø51 and Ø55 | 63 / 250 µin → 1.6 / 6.3 µm | Ra 1.6, Ra 0.8 |
| Still a hand fix | the Ø51 / Ø55 lengths and types (Ø51 is the bore), Ø60's axial position | OD length, bore depth, the bore's Ø76.2 itself (Module 1 issue 7), the counterbore's copied thread and 3X | every face (no views in that answer) |

### Pending: regeneration with prompt v5
Not yet tested live. One attempt on the bush (one call, no retry or fallback) failed with
503 `AI_UNAVAILABLE`; the run was stopped there and nothing was written. To do as a separate
step: regenerate each drawing once (stop at the first failure) and check that Gemini names a
view for every feature and keeps to "one callout → one feature"; then update this section.

### Acceptance criteria (final check before merging)
From the final check on `c2p_db` (API, my backend on port 8002, lite + prompt v4), the run
through the review screen, and the stored answers checked again with this round's code:

| # | Criterion | Bush (turned, mm) | Locknut (turned, inch) | Mounting block (milled, mm) |
|---|---|---|---|---|
| 1 | Every fact used or unassigned | Pass: 28 facts, 19 used, 9 unassigned, 0 missing | Pass: 73 facts, 45 used, 28 unassigned, 0 missing | Pass: 55 facts, 38 used, 17 unassigned, 0 missing |
| 2 | Every value traceable to a cited fact | Pass: 0 untraceable | Pass: 0 untraceable | Pass: 0 untraceable |
| 3 | No ambiguous unit | Pass (N8 now Ra µm with its text) | Pass: inch texts labelled `inch`, numbers mm | Pass |
| 4 | Rejected features shown with reasons; add by hand | Pass (final check: 3 rejected shown, one added by hand) | Pass (3 rejected shown) | Nothing rejected in the run |
| 5 | Stock suggestion deterministic | Pass | Pass | Not tested on this drawing (confirmed with a block of AL_6061_T6) |
| 6 | Cannot confirm with anything missing; the answer names it | Pass (409 listing each issue; confirmed after fixing) | Pass (409 with 8 issues; confirmed after fixing) | Pass as far as tested: confirmed once the gate was clear; the 409 itself not seen on this drawing |
| 7 | Overlapping generate clicks → 409 | Pass (201 then 409, one version) | Not tested (one call) | Not tested |
| 8 | Modules 1, 2 and 3 unchanged | Pass (their endpoints answer 200; code outside 2.5 changed only for the A2 temperature option) | Pass | Pass (uploaded, extracted and verified with Modules 1-2) |
| 9 | Module 4 can read the confirmed model alone | Pass (confirmed rows complete; the database refuses an UPDATE; PATCH gives 409) | Pass (version 2 confirmed) | Pass (version 1 confirmed) |

Definition of done: 1. steps 5 and 6 complete, the full suite passing - pass; 2. end to end
by hand on three drawings (turned, milled, inch) - pass (the run); 3. criteria recorded -
this table; 4. decisions in the spec - pass; 5. push and PR - not done (as agreed).

## Phase B (25 Dec 2026): counterbores, surface finishes, GD&T re-check (extraction)
Agreed scope: counterbored holes read as counterbores (diameters, depths, count); surface
finishes linked to the right feature or left unlinked when unclear (a warning only); the GD&T
re-check on, and verification confirm blocked while the two reads disagree. Modules 1 and 2
changed with approval; no database migration.

### What changed
- **Extraction prompt v8** (`system_prompt.md`, copied to `docs/modules/`): a callout with ⌴
  (also when it looks like "L_J" or "[ ]"), CBORE, C'BORE or COUNTERBORE is one `counterbore`
  feature with its count; its diameters and depths are dimensions linked to it, each marked
  with the new optional field `hole_part` (counterbore / countersink / hole), the two depths
  kept as two dimensions; the counterbore is wider and shallower than its hole (v8). Every
  finish symbol is its own item; a link only when clear; a blank symbol takes the value a note
  defines; a note that only defines a symbol ("√ = 125") is not a general finish; a value
  conversion table is not a finish.
- **Checks, rules v5 (warnings, P2):** `COUNTERBORE_TYPE_SUSPECT` (a counterbore sign on a
  feature of another type; spotfaces excluded), `COUNTERBORE_INCOMPLETE` (fewer than two
  diameters, no depth, a size without `hole_part`, two sizes marked for the same part, or a
  counterbore not wider and shallower than its hole: sizes probably swapped), `COUNT_MISMATCH`
  ("2X", "3 X", "3 PLACES" at odds with the count), `SURFACE_FINISH_UNLINKED`.
- **General tolerance table rows** (`checks.is_general_tolerance`): a tolerance typed
  `plus_minus` or `limits` that is linked to no dimension or feature and whose whole text is
  rows of a general table (".XX = ±.03", "X.X ±0.1", "ANGLE ±0.5°", several in one text, an
  "IN." before them) counts as a general tolerance: for `TOLERANCE_MISSING` and for Module
  2.5's required facts. A tolerance linked to a dimension, or any other text ("±0.02",
  "20 ±0.1", "Ø2.90-2.92"), never does. The stored type is not changed.
- **GD&T re-check on by default** (`GDT_RECHECK_ENABLED=True` in `config.py` and
  `.env.example`; an existing `.env` with `false` keeps it off). When a verification draft is
  created, each frame's re-check read is copied into it as `recheck_symbol` (read-only: a
  PATCH that sets, changes or removes it is rejected). New blocking check
  `GDT_SYMBOL_MISMATCH`: the frame's symbol differs from `recheck_symbol`, or the re-check read
  "unknown", and the frame is not marked `symbol_checked` with its current symbol. A frame with
  no read (re-check off, failed or skipped) never blocks, so a busy service does not block
  everything; a frame whose own symbol is unknown is asked by `GDT_UNREADABLE` first. The
  verification screen offers "Use <re-check read>" (not for "unknown") and "Keep <symbol>
  (checked on the drawing)". Drafts made before this have no re-check reads and are not
  affected. Both fields live only in the verification
  draft (`VerifiedGdtItem`), never in Gemini's schema.
- **Open: finish linking.** On 5.jpeg no finish symbol was linked in any run (all are on
  extension lines; the model leaves them unlinked, which is now a warning), and three symbols
  were never read in the runs after the change (the 63 on Ø3.499, the 250 on Ø2.90-2.92, the
  blank 125 on the right end face). Accepted for now (25 Dec 2026); to be taken up later.
- **Open (Phase D):** the part model's COUNTERBORED_HOLE has `cbore_diameter`, `cbore_depth`
  and `hole_diameter` but no field for the hole's own depth (5.jpeg: Ø.25 to .19 deep). Those
  params come from Module 3's `feature_types`; adding one needs a Module 3 data change through
  Alembic, to be done in Phase D, after the Module 4 branch is in dev (migration numbers).

### Before and after (live, in process, nothing stored)
Answer key from the drawings (5.jpeg confirmed by the user). Baseline: prompt v6 (2 runs per
drawing; 5.jpeg's second run used the committed v6 prompt with the new optional `hole_part`
field already in the schema). After: prompt v7 (2 runs per drawing), then v8 (2 more runs of
5.jpeg). 34 requests in all (8 of them 503 retries or failures).

| | Baseline (v6) | After (v7, v8) | Verdict |
|---|---|---|---|
| 5.jpeg counterbore | 0 of 2 runs: typed threaded_hole / hole; .03 and .19 read as unlinked lengths | 4 of 4 runs: counterbore, count 2, both diameters right. Depths: v7 both runs swapped (.19 marked the counterbore's); v8 run 1 right, run 2 not linked (flagged `COUNTERBORE_INCOMPLETE`) | Better; depths not yet reliable |
| False counterbores (2.jpeg, mounting block) | none | none | Same |
| 5.jpeg finishes | 5 of 7 read, 0 of 4 linkable linked (both runs) | 4-5 of 7 read (the 63 on Ø3.499 missing in all 4 runs; one run misread "092", caught by `VALUE_NOT_IN_TEXT`), 0 linked; the 250 on Ø2.90-2.92 and the blank 125 never read | Not better; reading slightly worse. Unlinked symbols now warned |
| Mounting block finishes | 3 of 3 right | 3 of 3 right | Same |
| 2.jpeg N8 | typed surface, not general (2 runs) | the same (2 runs), now warned as unlinked | Same |
| GD&T first read | 5.jpeg 0-1 of 4 right; mounting block 2 of 2 | the same (the GD&T rules did not change) | Same |
| GD&T re-check | 5.jpeg: total runout and perpendicularity right in every run, thread runout right or "unknown", the OD runout "unknown" in every run. Mounting block: position right in 5 of 6 runs (once perpendicularity), flatness "unknown" in every run | – | New: a disagreement or an "unknown" read now blocks confirm until the frame is changed or marked checked (see the replay below); a failed or skipped re-check only warns |
| 5.jpeg general tolerance table | a general item in both runs (and in the stored answer) | in 3 of 4 runs the rows are typed `plus_minus` with no dimension, not `general`: about 20 `TOLERANCE_MISSING` blocks each | Probably worse (3 of 4 against 0 of 3); fixed in code, see the replay |
| Other counts | 5.jpeg dimensions 15 / 26 between the two baseline runs | 22-25 | Runs differ too much to compare |

Replay of the saved answers with the final code (no live calls):
- `TOLERANCE_MISSING` 20 / 19 / 19 → 0 in the three runs that had it, no change in the
  others. Only the rows ".XXX = ±.005", ".XX = ±.015", ".X = ±.1", "ANGLE ±0.5°" are taken as
  general; the five unlinked Ø limits of baseline run 1 and the unlinked "6H" fit are not.
  Required tolerance facts: 6 in every 5.jpeg run, as in the baseline.
- GD&T: on 5.jpeg every misread frame now blocks in every run (3-4 frames: the re-check's
  other read or "unknown"); the correctly read perpendicularity frame blocks only where the
  re-check disagrees. On the mounting block the flatness frame, read right, blocks in every
  run (its re-check reads "unknown") until it is marked checked; in baseline run 2 the
  position frame, read right, blocks (the re-check read perpendicularity).

Tests: rules v5 checks (several counterbore wordings, spotfaces, incomplete and swapped
counterbores, inch sizes, counts, unlinked finishes, general table rows and real tolerances
that are not), required facts (a table row typed plus_minus is not required), the gate (reads copied, a mismatch or "unknown" blocks,
agree / no read / failed or skipped re-check / changed / checked do not, a check counts only
for its symbol, datums never), patching (`recheck_symbol` cannot be edited, `symbol_checked` and `hole_part`
can), and the confirm flow (409 until checked, then confirmed). Full suite passing.

## Phase C (26 Dec 2026): dimension spans, positions, overlap gate, recess
Agreed scope: record what a dimension spans; build turned features' positions and lengths from
it; block confirmation when coaxial features overlap; detect a recess. Decisions (26 Dec): spans
only along a turned part's axis; a worked-out position replaces Gemini's, with a note giving
both; dimensions that do not add up give a note and low confidence, not a block; no override
for an overlap; the opening through a thread is the bore it is cut in, else its nominal size.
Two changes to the gate from the user: a thread and the diameter it is cut on are not an
overlap, and only positions backed by the drawing's dimensions or entered by the reviewer
block (otherwise a warning). No database migration.

### What changed
- **Spans (Module 1 / 2).** A verification dimension may carry `span_from` / `span_to`: the
  two points it runs between, as drawn - `left_end`, `right_end`, `<feature id>:left`,
  `<feature id>:right`, one point with several names joined by `=` (`f2:right=f3:left`);
  `span_from` is the point nearer the left. They live only in the verification draft
  (`VerifiedDimensionItem`), never in Gemini's schema, and the reviewer types them on the
  verification screen (two extra columns of the dimensions table). Checks rules v6
  (warnings): `SPAN_REF_UNKNOWN` (not in that form, a feature that does not exist, or only
  one end), `SPAN_ORDER` (reversed, both ends the same point, or one point named as both ends
  of the part or of one feature).
- **Positions from spans (Module 2.5, `axis.place_from_spans`, at generation).** The axis is
  a set of points; each spanned dimension sets the distance between two; chains count (a
  thread given only as 8.55 - 1.00 - 5.19 - .63). A limits dimension counts at its middle.
  Reference dimensions place a point only when nothing else does. The worked-out start
  (from the left end whenever the dimensions reach it, so all positions share one frame -
  the bounding box holds the upper size, for stock) and length replace Gemini's, with a
  note giving both; `through` is cleared when the dimensions put the ends inside the part;
  the dimensions used become position refs. A dimension that does not agree with the
  others beyond its tolerance (and, in inch, half its last written digit) gives a note and
  low confidence.
- **Where a position comes from** (`AxialPosition.basis`, set only by the server):
  `dimensions` (with `formula`, and `extent_formula` for the length), `reviewer` (a new or
  changed position in a PATCH; one sent back unchanged keeps its basis), `model` (Gemini's
  reading, and every row stored before Phase C). Shown under the position on the review
  screen.
- **Overlap gate** (`axis.overlap_issues`, confirm gate). `AXIAL_OVERLAP` blocks when two
  coaxial internal features (bore, axial hole, internal thread), or two outside ones (outside
  diameter, external thread), cover the same stretch and both positions are `dimensions` or
  `reviewer`. The message names both features, the shared stretch and what to change (the
  axial position or length / depth of one of them, or its type or diameter if misread). A
  thread and the plain diameter it is cut on are no overlap: a diameter within the thread's
  profile, from the minor diameter d3 = D - 1.226869 P (basic profile, ISO 68-1; the same
  for unified threads) to the nominal size D - an internal thread's tap-drill / minor bore,
  an external thread's outside diameter. A different diameter over that stretch blocks. With
  a position that is only the model's reading or unknown, or a thread whose pitch is not
  written: `AXIAL_OVERLAP_UNCERTAIN`, a warning (`PartModelOut.warnings`, shown in amber),
  never a block. Grooves and chamfers are not checked. Module 4's own overlap check is not
  changed.
- **Recesses** (`axis.recesses`, `PartFeatures.recesses`, computed at generation and on
  every edit, never edited): a bore or axial hole wider than the internal features right next
  to it on both sides, using only `dimensions` / `reviewer` positions; it records the feature
  and opening on each side (a bore's diameter; for a thread, the bore it is cut in, else its
  nominal size). A side open to an end of the part, or with no known neighbour, is no recess.
  Shown under the feature. Rows stored before Phase C have none until their next edit.
- **Fixed:** an external thread's extent was read from `depth`, which that type does not
  have, so the geometry check never saw it; it is its `length` now.
- **Merge order:** the Module 4 branch's copy of the part-model schema rejects unknown fields,
  so it cannot read part models with `basis` / `recesses` until these changes reach `dev`
  and `dev` is merged into Module 4 (only the copy database has such rows now).

### Automatic spans did not work (open)
The extraction prompt was given a span rule (v9) and then a shorter one (v10); 2 runs each.
| | v8 (Phase B) | v9 | v10 | 
|---|---|---|---|
| 5.jpeg spans | - | run 1 none; run 2: 3, two malformed | none in either run |
| 2.jpeg spans | - | run 1: 3 right (76, 8, 62); run 2 none | none in either run |
| 5.jpeg counterbore found | 2 of 2 (4 of 4 with v7) | 1 of 2 | 2 of 2 |
| 5.jpeg left OD Ø3.524 typed as outside diameter | 2 of 2 (4 of 4 with v7) | 0 of 2 | 1 of 2 |

v10 did not meet the bar set on 26 Dec (on 5.jpeg: the left OD read right and the counterbore
found in both runs, some correct spans, no wrong one), so the prompt stays at v8 and Gemini's
schema has no span fields: spans are typed by the reviewer. **Next to try: a separate second
read only for spans** (like the GD&T re-check), so the main extraction is not disturbed.

### Before and after (part model)
Baseline: today's code before Phase C, structuring the saved Phase B extractions in process
(nothing stored, no verification confirmed): 5.jpeg 0 of 6 turned features on the right
stretch in both runs (e.g. the left bore "through" over the whole length, the thread placed
by Gemini's guess); 2.jpeg 0 of 2 and 1 of 2 (its Ø51 bore typed as an outside diameter in
both runs). With the prompt back at v8 the extraction gives no spans, so a part model
generated now is placed as before; the difference is the basis shown on every position and
the warnings. No after-run was made for that reason. Replay without live calls of the saved
5.jpeg answer, with spans added by hand from the drawing: 5 of 6 stretches right (the left
bore 0-1.00 in, the thread 6.19-7.92 from the chain, the right bore, both outside diameters);
the sixth, the middle bore, is not a feature in that extraction. Without the spans the same
answer gives only warnings. Live requests: 22 of the 30 allowed (6 part-model baseline, 6
extraction v9, 4 re-check v9, 4 extraction v10 with 2 re-check, no failures).

Tests: span parsing and checks; positions, lengths, chains, `through`, the right end only
and no end reached; dimensions that do not add up; spans not used; the overlap gate (two
dimensioned positions block with both names and the stretch; reviewer positions block; a
model or unknown position warns; a thread and its tap-drill bore or outside diameter pass,
a different diameter blocks, an unknown pitch warns; inside and outside never clash);
recesses (found, open to an end, model positions, the opening through a thread); a position
sent back unchanged keeps its basis, a changed one is the reviewer's; spans editable in
verification and never in Gemini's schema; the external-thread extent. Full suite passing.

## Phase D, step 1A (27 Dec 2026): fields for a counterbored hole's own depth
A counterbored hole has two new params, `hole_depth` (the narrow hole, from the top surface;
`cbore_depth` stays the wider step's) and `through` (it goes right through, so there is no
depth to write down). Migration `0016` adds both to Module 3's `feature_types`; the seed CSV
and `generate_seed.py` have them too. Prompt `part-model-structure-v6`: its feature type table
is generated from the code, so it now lists the two params (not tried live). Confirmed part
models are not changed; their new fields read as empty.

Step 1B:
- **Filling.** `cbore_depth` and `hole_depth` come only from cited depth dimensions marked
  `hole_part` counterbore / hole (`enrich.fill_counterbore`), never from Gemini's reading.
  Unmarked, or two different values: left empty with a generation note (a Gemini value that is
  cleared also sets confidence low). A counterbore not shallower than its hole: low confidence.
  Depths a reviewer types are not touched.
- **Plan.** The drill is searched with `hole_depth` as its usable length. A counterbored hole
  with no `hole_depth` (and not `through`) or no `cbore_depth` gets a review item, also when
  an older part model is planned again.
- Not covered: the drill's diameter still comes from the thread's clearance table, not the
  drawn `hole_diameter`, and a counterbored hole still requires a thread (separate task).

Step 2A:
- **Hardness in the part model.** `material.heat_treatment` {`processes`, `hardness_min`,
  `hardness_max`, `hardness_unit`, `raw_text`} is copied from the verified material items
  (`material.heat_treatment`), in the drawing's own scale. Different values: hardness left
  empty with a generation note; so is a heat treatment without a number. A hardness written
  only in a general note, not as a material item, is not read. No migration (it is inside
  `features_json`); older rows read as null and are not changed.
- **Screen.** The material panel shows the hardness, or "not in this part model".

**Step 2B: the process plan uses the hardness** (`services/process_plan/hardness.py`).
- 45 HRC or more is planned as ISO group H; a range counts by its top value.
- HB and HV values are not converted. Surface-only hardening (case, induction, nitride) does
  not switch the group.
- A hardened part is planned as machined while hard. Each case that needs a person is a plan
  warning, so it is a review item.
- A saved plan keeps the group it was made with. No heat treatment in the part model: the
  plan is as before, and confirmed part models are not changed.
- On a hardened part an unrated tool never replaces the preferred tool type. A preferred tool
  with no rating is still planned (Module 4 "Open items").

## Build order (spec)
1. ~~Migration + seed for `stock_catalog`; `part_models` table.~~ Done.
2. ~~Pydantic models: Feature, Stock, PartModel (with enums).~~ Done.
3. ~~Stock suggestion service (pure function, unit tested first).~~ Done.
4. ~~Feature structuring service (Gemini call, `source_refs` validation, `unassigned_facts`).~~ Done.
5. ~~Confirm gate service + endpoints.~~ Done.
6. ~~Frontend review screen.~~ Done.
7. Tests: unit tests for services 3–5, one integration test per endpoint.
