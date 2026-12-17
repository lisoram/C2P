# C2P — Module 2.5: Part Model (Features + Stock)

Version 2 (17 Dec 2026). Replaces the original draft. Updated to match what was actually decided and built in Steps 1–4. Where this file and the code disagree, tell the user. Do not silently "fix" code back to an older rule.

Sits between Module 2 (Verification) and Module 4 (Process Plan). Module 3 (shop setup: owned and currently available tools and machines) is NOT modified by this module.

Follows all Cross-Cutting Standards from the main spec (/api/v1/, Pydantic, error envelope, JSON logs, IST timestamps, Alembic, .env, tests).

Branch: `feature/m2.5-part-model` (local commits, not pushed until the final check passes).

Build notes (what each step built, tests, live runs): `02-5-module-2-5-part-model.md`.

---

## Why this module exists

Module 1 extracts flat lists (dimensions, tolerances, threads...). The links between them are lost: nothing says which tolerance belongs to which dimension, or where a hole is. Process planning also needs the raw material (stock) size, which a drawing does not contain.

Process planning = turning STOCK into FINISHED PART. This module produces both ends:
- Finished part: a list of features (using the tooling DB feature codes) with all their facts attached and a location.
- Stock: the raw block or bar we start with.

## Purpose

From a confirmed verification, build a part model (material, bounding box, features) and a stock definition, let the user review and confirm both, and store the confirmed result as the single input Module 4 reads.

## Out of scope

- Choosing operations, tools, setups or sequence (Module 4).
- 3D geometry reconstruction. Features come from drawing data, not from a solid model.
- Changing Module 1, Module 2 or Module 3 code or schemas.

---

## Source of truth

- The tooling database is the vocabulary for this module. Feature types, param names and materials come from it, not from lists written in this spec.
- `part_model.py` (Pydantic models) holds the exact enums, param names, rotational type list and validators. Tests in `test_part_model_tables.py` keep the models in step with the tooling DB.

---

## Part model

```json
{
  "material_code": "<tooling DB material_code>",
  "material_source_refs": ["material[0]"],
  "bounding_box": { "x": 60, "y": 40, "z": 20, "unit": "mm", "source_refs": ["dimensions[4]"] },
  "features": [
    {
      "id": "F1",
      "type": "<one of the 21 tooling feature codes>",
      "params": { "diameter": 10, "depth": 25 },
      "tolerance": "...",
      "surface_finish": "...",
      "location": { "face": "top", "note": "20 mm from left edge" },
      "source_refs": ["dimensions[0]", "dimensions[1]", "tolerances[0]"],
      "origin": "gemini",
      "confidence": "high"
    }
  ],
  "unassigned_facts": ["notes[2]"],
  "rejected_features": [ { "feature": { }, "reasons": ["..."] } ]
}
```

Rules:
- `type`: one of the 21 tooling DB feature codes (e.g. `OD_CYLINDER`, `GROOVE_OD`, ...).
- `params`: only the 23 tooling DB attribute names (`diameter`, `depth`, `thread_designation`, `it_grade`, `ra`, ...), each typed and range-checked. Unknown keys are refused.
- Required params per feature type come from the tooling DB. A missing required param is reported by `missing_params()`, and the feature is still stored so the user can complete it. The confirm gate blocks it.
- `origin`: `gemini` or `user`. Gemini features need at least one `source_ref`. User-added features may have none.
- `source_refs` use the `dimensions[0]` form. Ids and refs cannot repeat. A fact can be shared by two features, but cannot be both used and listed in `unassigned_facts`.
- Location:
  - Non-rotational features: `location.face` is `top | bottom | front | back | left | right | unknown`. Never guess: `unknown` if it cannot be read.
  - Rotational (turned) feature types, from the rotational type list in `part_model.py`: no face. They record an axial position instead: the distance in mm from a named end of the part.
  - **Decided (Step 5 fix 2): holes, chamfers and other non-rotational features on a turned part.** A part is round (turned) if it has a turned-only feature (same rule as the stock suggestion, `is_round_part`). On a round part, a non-rotational feature (`HOLE`, `CHAMFER_EDGE`, ...) may be placed by an axial position instead of a face: the confirm gate accepts either a face or an axial position for it (or an acknowledged unknown face). Non-round parts are unchanged: a face, or an acknowledged unknown face.
  - **Decided (Step 5 fix 1): location note.** The note is free text, not a value. If it contains a number that is not in the facts the feature cites, the feature is kept: the note is cleared, the feature's confidence is set to `low`, and the generation report (`generation_notes`) records why, with the original note text.
- `confidence`: `high | medium | low`, shown in the review screen.
- Units: all stored numbers in mm, except angles in degrees. Inch drawings are converted to mm before Gemini sees the facts. Tolerance units must never be ambiguous.
  - **Decided (Step 5 Part A): conversion + `text_unit`.** Every stored tolerance number is mm (`upper_mm`, `lower_mm`), every surface-finish value µm (`unit: "um"`). The drawing's own text is kept next to them (`text`) with the unit its numbers are in (`text_unit`: `mm | inch` for tolerances, `um | uin` for finishes), so the user can compare with the drawing. Inch → mm at 4 decimals (exact for values given to 0.001"); µin → µm by the standard Ra series (63 µin = 1.6 µm). Tolerances and finishes are not written by Gemini: they are built from the tolerance / finish facts the feature cites.

## Stock

```json
{
  "shape": "block",
  "dimensions": { "x": 75, "y": 50, "z": 30, "unit": "mm" },
  "material_code": "<tooling DB material_code>",
  "source": "suggested",
  "allowance_per_side_mm": 3,
  "catalog_id": "<stock_catalog row id>"
}
```

- `shape`: `block | plate` use x/y/z. `round_bar` uses `diameter` and `length`.
- `source`: `suggested` or `user`. A suggested stock must record its allowance and its catalog row.

---

## Data Model (Postgres)

```
stock_catalog
  id UUID PK
  shape TEXT
  material_code TEXT        -- tooling DB material_code
  dimensions JSONB          -- {x,y,z} or {diameter,length}
  available BOOLEAN

part_models
  id UUID PK
  drawing_id UUID FK -> drawings.id
  verification_id UUID FK -> verifications.id
  version INTEGER           -- increments per drawing_id; never reused or renumbered
  features_json JSONB       -- material, bounding box, features, unassigned, rejected
  stock_json JSONB
  status TEXT               -- 'draft' | 'blocked_missing_fields' | 'confirmed'
  generated_by TEXT         -- Gemini model name used
  raw_llm_response JSONB    -- kept for "why did it call this X?" questions
  created_at TIMESTAMPTZ
  confirmed_at TIMESTAMPTZ
```

The seeded `stock_catalog` is sample data. Replace it with the shop's real stock sizes before real use.

---

## Feature structuring (Step 4, built)

- Gemini gets the original drawing plus the verified facts, one line per ref. The call reuses Module 1's helper (retries, fallback model, usage logging).
- Gemini model is a config setting (`PART_MODEL_GEMINI_MODEL`). Temperature 0. Timeout `PART_MODEL_TIMEOUT_S` = 180 s.
  - **Decided: Gemini model.** Default `gemini-3.5-flash-lite` (`PART_MODEL_GEMINI_MODEL` empty = Module 1's `GEMINI_MODEL`). It is configurable: set `PART_MODEL_GEMINI_MODEL` to use another model for this module only. Locknut comparison (17 Dec 2026): flash-lite 8 features / 1 rejected / 42 unassigned in 6 s; flash 5 / 5 / 46 in 56 s (4 of its 5 rejections were location notes, which no longer reject). A rerun after fix 1: flash-lite 9 / 2 / 37 in 11 s; flash failed with 503 (not retried).
- Material does not come from Gemini. It is resolved from the tooling DB aliases by exact match. Unmatched means the user picks it.
- A Gemini feature is rejected (not stored; returned in `rejected_features` with every reason; logged) when:
  - a `source_ref` is missing, repeated or does not exist;
  - any number in it (params, tolerance, finish, thread size) is not one of the numbers in the facts it cites;
  - it fails the Pydantic model.
  One bad feature never fails the whole run. A number in the location note that is not in the cited facts does not reject the feature (see Location: the note is cleared and confidence set to `low`).
- `unassigned_facts` is computed in code: every verified fact the part model does not use.
- Gemini is told to return `unknown` for a face it cannot read, and never to output a value that is not in the facts.

## Stock suggestion (Step 3, built)

- Needed size = bounding box + allowance on every side (`STOCK_ALLOWANCE_PER_SIDE_MM`, default 3 mm).
- Smallest available catalog size by volume wins. The part may be turned 90°. Ties are broken by shape, then size, then id. The result is deterministic.
- A part with any turned-only feature gets round bar; otherwise block or plate. Holes and chamfers do not decide this.
- Turning axis rule for round parts: MUST be written down and tested (which bounding-box axis is the bar length). Record the rule here once fixed.
  - **Decided (Step 5 fix 3): turning axis rule** (`stock.turning_axis`, tested in `test_stock_suggestion.py` and `test_part_model_gate.py`):
    1. If the user has set `bounding_box.turning_axis` (`x | y | z`), it is used as given. The bar length is that side; the diameter is the larger of the other two.
    2. Otherwise, if exactly two sides are equal (compared to 0.001 mm), those two are the diameter and the third side is the length, in whichever order they were written (Gemini wrote the locknut as 216.9 × 89.5 × 89.5, length first).
    3. Otherwise nothing is guessed: (a) all three sides equal, or (b) no two sides exactly equal (e.g. 89.5 vs 89.49). The part is flagged: the confirm gate reports `TURNING_AXIS_UNCLEAR` (with the sizes and why), the stock suggestion returns `missing_input` with the same reason, and the stock-fits check is not run. The user picks the turning axis (PATCH `/bounding_box/turning_axis`).
    Prismatic parts have no turning axis; the rule does not apply to them.
- Stock must be strictly larger than the part on every axis, even at 0 mm allowance.
- `stock_fits()` checks any stock, including user-entered. A non-round part in round bar needs its cross-section diagonal to fit inside the bar diameter.
- When nothing is suggested, each case has its own status and a reason that includes the needed size: `missing_input`, `no_stock_fits`, `not_available`.

---

## API Endpoints (Step 5)

- `POST /api/v1/drawings/{id}/part-model`: generate. 409 if verification is not confirmed. 409 if a generation for this drawing is already running. Runs synchronously (up to 180 s). Any server or proxy timeout must be set above 180 s.
- `GET /api/v1/drawings/{id}/part-model`: current model + gate issues + `rejected_features` + `unassigned_facts`.
- `PATCH /api/v1/drawings/{id}/part-model`: add, update or delete features, change type, set location, edit stock, acknowledge an unknown face. A user-added feature gets `origin: "user"`. Behaviour on an already-confirmed model: decided in Step 5 (reject with 409, or create a new draft version). Record the decision here.
  - **Decided: PATCH on a confirmed model is rejected with 409 `PART_MODEL_CONFIRMED`.** A confirmed part model never changes (a database trigger also refuses any update of a confirmed row). To change it, generate a new version, which starts as a new draft; the confirmed version is kept. The stock-suggestion endpoint answers the same 409 on a confirmed model.
- `POST /api/v1/drawings/{id}/part-model/stock-suggestion`: optional `allowance_per_side_mm`.
- `POST /api/v1/drawings/{id}/part-model/confirm`: 409 with the full issue list. Idempotent if already confirmed.
- `GET /api/v1/stock`: list the stock catalog.

## Confirm gate

The 409 lists every failed condition at once (not only the first), with the feature id, type and param where relevant, e.g. "F3 (POCKET): depth missing".

Cannot confirm unless:
- `material_code` is resolved.
- The bounding box is present.
- Round part: the turning axis is known (see the turning axis rule; `TURNING_AXIS_UNCLEAR` otherwise).
- There is at least 1 feature.
- No feature is missing a required param.
- Non-rotational features: `location.face` is not `unknown`, unless the user acknowledged that feature. On a round part, an axial position also places a non-rotational feature.
- Rotational features: axial position is present.
- Stock is present, and stock `material_code` equals part `material_code`.
- `stock_fits()` passes (same function as Step 3, not rewritten).

## Error / Edge Cases

- Verification not confirmed: 409, generation does not run.
- Generation already running for this drawing: 409.
- Generation failure (timeout, 503, rate limit): status stays `draft`, previous part model untouched, nothing stored.
- Regenerating creates a new version. Old versions are kept.
- Re-confirming is idempotent.

---

## Review screen (Step 6)

Interim frontend, same approach as Module 2 (easy to replace later). Must show:
- Loading state during generation (up to 180 s); the generate button is disabled while running.
- Feature table: type, params, tolerance, finish, location, confidence badge, origin. Low-confidence rows first or highlighted. Type editable from the tooling feature list.
- Each tolerance's original drawing text, with its `text_unit`, next to the feature (and each finish's text likewise). Wrong tolerance matching (e.g. the locknut's 76.2 mm bore paired with the 2.766–2.770" limits by both models) can only be caught by the user comparing this text with the drawing.
- Missing params shown on the feature row.
- Location: face picker for non-rotational features; axial position input for rotational ones (and, on a turned part, for holes and chamfers too); "acknowledge unknown face" action.
- Turning axis picker (x / y / z) when the gate reports `TURNING_AXIS_UNCLEAR`.
- Generation notes, including location notes that were cleared (the feature id and the original note).
- Rejected features with their reasons, and an action to add a feature by hand.
- Unassigned facts list, with an action to attach a fact to a feature.
- Material: resolved code, or a picker when unresolved.
- Stock panel: suggested stock and its status/reason (`no_stock_fits` etc.), option to override with user stock, fit result.
- Gate issues listed next to the feature or field they belong to, and the confirm button showing why it is blocked.
- Note shown on inch drawings: check numbers taken from free text.

---

## Acceptance Criteria

- Every verified fact ends up inside a feature or in `unassigned_facts`. Nothing silently disappears.
- No Gemini feature value exists that is not traceable to a cited verified fact.
- No stored number has an ambiguous unit.
- Rejected features are visible to the user with reasons, and the user can add the feature by hand.
- Stock suggestion is deterministic for the same bounding box, allowance and catalog.
- Cannot confirm with a missing or invalid stock, material or feature, and the response names exactly what is wrong.
- Two quick generate clicks never create two versions.
- Module 1, 2 and 3 work unchanged on the same drawings.
- Module 4 can read the confirmed part model without touching Module 1 or Module 2 tables.

## Final check before merging (definition of done)

1. Steps 5 and 6 complete, full suite passing.
2. End-to-end run, by hand, on at least three real drawings: one turned part, one milled part (holes/pockets on different faces), one inch drawing. Flow: upload, verify, generate part model, fix in the review screen, confirm.
3. Go through every acceptance criterion above and record pass/fail.
4. Open decisions recorded in this file: tolerance units, turning axis rule, PATCH on confirmed model, chosen Gemini model.
5. Push `feature/m2.5-part-model` and open a PR into dev.

## Build order and status

1. Tables, migration, stock seed: done.
2. Pydantic models: done (`82e7117`).
3. Stock suggestion: done (`b8d0703`).
4. Feature structuring: done (`880eb6b`).
5. Part A fixes (inch tolerances, model as config, milled drawing run) + confirm gate and endpoints: done (`da564c4`, `28ad4d9`, Step 5 fixes in the next commit). No confirmed milled drawing exists yet, so the milled run is still open.
6. Review screen: to do.
7. Final check (above): to do.

## Prompt for the coding assistant

> Read "C2P Module 2.5 Part Model Spec" (version 2). It replaces the earlier draft. Implement step {N} of the Build order only. Follow the same folder structure, error envelope, logging and test conventions as Module 2. Do not modify Module 1, 2 or 3 code. If the code already built disagrees with this spec, stop and tell me; do not change it on your own. Report the files created or changed, decisions you made yourself, and the test count.
