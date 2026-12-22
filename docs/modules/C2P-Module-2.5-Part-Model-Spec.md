# C2P — Module 2.5: Part Model (Features + Stock)

Version 2 (17 Dec 2026). Replaces the original draft. Updated to match what was actually decided and built in Steps 1–4, then (Step 6 round, Part A) updated again so every section matches the code as built. Where this file and the code disagree, tell the user. Do not silently "fix" code back to an older rule.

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

Stored in `part_models.features_json`:

```json
{
  "material": {
    "material_code": "<tooling DB material_code, or null until the user picks it>",
    "raw_text": "AISI 4140",
    "source_refs": ["material[0]"]
  },
  "bounding_box": {
    "x": 60, "y": 40, "z": 20, "unit": "mm",
    "source_refs": ["dimensions[4]"],
    "turning_axis": null
  },
  "features": [
    {
      "id": "F1",
      "type": "<one of the 21 tooling feature codes>",
      "params": { "diameter": 10, "depth": 25, "it_grade": 7 },
      "tolerances": [
        { "source_ref": "tolerances[0]", "tol_type": "fit", "fit_code": "H7",
          "upper_mm": 0.015, "lower_mm": 0, "text": "Ø10 H7", "text_unit": "mm" }
      ],
      "surface_finishes": [
        { "source_ref": "surface_finish[0]", "parameter": "Ra", "value": 1.6, "unit": "um",
          "text": "Ra 1.6", "text_unit": "um" }
      ],
      "quantity": 1,
      "location": {
        "face": "top", "view": "TOP VIEW", "view_edge": null, "note": "20 mm from left edge",
        "position_refs": ["dimensions[4]"],
        "face_acknowledged": false, "axial_position": null
      },
      "source_refs": ["dimensions[0]", "dimensions[1]", "tolerances[0]", "surface_finish[0]"],
      "confidence": "high",
      "origin": "generated",
      "user_edited": false
    }
  ],
  "unassigned_facts": ["notes[2]"]
}
```

Rejected features are not part of the part model: they are stored with the generation record (`generation_json`, see Data Model) and returned at the top level of every part-model response as `rejected_features: [{ "feature": {...as Gemini wrote it}, "reasons": ["..."] }]`.

Rules:
- `type`: one of the 21 tooling DB feature codes (e.g. `OD_CYLINDER`, `GROOVE_OD`, ...).
- `params`: only the 23 tooling DB attribute names (`diameter`, `depth`, `thread_designation`, `it_grade`, `ra`, ...), each typed and range-checked. Unknown keys are refused.
- Required params per feature type come from the tooling DB. A missing required param is reported by `missing_params()`, and the feature is still stored so the user can complete it. The confirm gate blocks it.
- **Decided (final-check round): params per type.** A feature may only have its type's required + optional params (tooling DB). New data is checked like an unknown key: a PATCH that leaves a param the type does not have is refused (422 `SCHEMA_VALIDATION_FAILED`, the path and "flatness not a param of ID_BORE (its params: ...)"); changing a feature's type means removing the params the new type does not have (the review editor does it on save and shows them first). Gemini's params the type does not have are dropped, as its unknown keys are, and a generation note names them (the feature is kept; the value stays in its source facts). Rows stored before this rule stay readable (reads, responses, Module 4); the confirm gate blocks them with `PARAM_NOT_ALLOWED` until the param is removed.
- Material is one object: `material.material_code` (resolved from the tooling DB, `null` until resolved or picked), `material.raw_text` (as on the drawing), `material.source_refs` and `material.candidates` (the tooling materials that match when more than one does; the user picks one).
- `quantity`: how many of the feature (a pattern of identical holes is one feature, `4X` → 4). Default 1; set from the `count` of the verified Module 1 feature it cites; editable in review (1–10 000).
- Tolerances and surface finishes are lists (`tolerances[]`, `surface_finishes[]`), one entry per cited tolerance / finish fact, never free strings (see Units).
- `origin`: `generated` (made by generation) or `user` (added by hand in review). Generated features need at least one `source_ref`; user-added features may have none. `user_edited: true` marks a generated feature the user changed in review: its values are the user's, no longer only what the facts say. The server sets `id`, `origin` and `user_edited`; a PATCH cannot.
- `source_refs` use the `dimensions[0]` form. Ids and refs cannot repeat. A fact can be shared by two features, but cannot be both used and listed in `unassigned_facts`.
- Location:
  - Non-rotational features: `location.face` is `top | bottom | front | back | left | right | unknown`. Never guess: `unknown` if it cannot be read.
  - Rotational (turned) feature types, from the rotational type list in `part_model.py`: placed by an axial position instead of a face (`location.axial_position: { from_end: left | right, distance_mm }`). Every feature has a `location.face` field (one shape for all features); on a turned feature it is normally `unknown` and the confirm gate ignores it.
  - **Decided (Step 5 fix 2): holes, chamfers and other non-rotational features on a turned part.** A part is round (turned) if it has a turned-only feature (same rule as the stock suggestion, `is_round_part`). On a round part, a non-rotational feature (`HOLE`, `CHAMFER_EDGE`, ...) may be placed by an axial position instead of a face: the confirm gate accepts either a face or an axial position for it (or an acknowledged unknown face). Non-round parts are unchanged: a face, or an acknowledged unknown face.
  - **Decided (Step 5 fix 1): location note.** The note is free text, not a value. If it contains a number that is not in the facts the feature cites, the feature is kept: the note is cleared, the feature's confidence is set to `low`, and the generation report (`generation_notes`) records why, with the original note text.
  - **Decided (milled drawing round, corrected in the second round): face = where the tool enters.** The face is the feature's open side, not the view its outline appears in. Gemini names the view it read the face from (`face_view` → `location.view`) and, for a feature cut into an edge of that view's outline (a slot seen as a notch in the bottom edge of the FRONT VIEW), that edge (`face_view_edge` → `location.view_edge`: top / bottom / left / right as drawn). Looking straight into the feature (a hole drawn as a circle) gives the face the view shows; an edge gives the face at that edge as drawn (front view bottom edge → bottom; top view bottom edge → front; right view left edge → front).
  - **Decided (third round): projection.** The projection comes from the verified title-block metadata (`projection`: "THIRD ANGLE", "1st angle", "ISO E"...; both named or none → unknown) and is given to Gemini with where each view sits. It decides where views are placed and so which edge is nearest the front view: third angle, the top view is above the front view and its nearest edge is the front face; first angle, it is below and its nearest edge is the back face; side views flip the same way. Projection unknown: an edge of a top / bottom / side / rear view is not used to infer or check a face (confidence at most `medium`, note); the front view's edges and views looked straight into are still checked. The code checks the face against that: no named view caps confidence at `medium`; a face that does not match sets it to `low` with a generation note. The face itself is not changed by code. When the user changes the face, `view` and `view_edge` are cleared.
  - **Decided (end-to-end round): the view is required.** `face_view` and `face_view_edge` are required (nullable) fields of Gemini's structured-output schema, so Gemini answers them for every feature: null only when the face is unknown or no view shows it. (Before, they were optional and flash-lite named no view for any feature of the mounting block, so no face was checked.) An answer stored before this change is still read: a missing key counts as null.
  - **Decided (second round): tap drills.** A drill in the same callout as a thread ("2X M6x1.0-6H x 12 DEEP, DRILL Ø5 x 15 DEEP") is the thread's tap drill, not a feature. The tooling has no tap-drill param, so its facts are kept as source refs of the `THREADED_HOLE` and a generation note says so. Same callout: both cite, or are linked to, the same Module 1 feature / thread fact; a hole with no callout fact of its own also matches when the thread's callout text says "DRILL Ø<its diameter>". The drill must be smaller than the thread's nominal size, and match exactly one thread; otherwise it stays a HOLE. The thread's depth stays the thread depth.
  - **Decided (milled drawing round): position dimensions.** `location.position_refs` are the dimensions that locate a feature (edge or datum to its centre, hole spacing). They may trace numbers in the location note, never params. They count as used, so they are not in `unassigned_facts`; a ref that does not exist is dropped with a note (on PATCH: 422 `UNKNOWN_SOURCE_REF`).
  - **Decided (Step 6 round, A3): axial position.** Same as the note: an axial distance that is not a number of the cited facts (0 = "at that end" always passes) does not reject the feature. The axial position is cleared, confidence set to `low`, and `generation_notes` records it with the original value. The confirm gate then blocks until the user enters it (`AXIAL_POSITION_MISSING` on a turned feature; on a round part a hole/chamfer needs a face or an axial position). An unknown end (not `left`/`right`) still rejects the feature.
- `confidence`: `high | medium | low`, shown in the review screen.
- Units: all stored lengths in mm, angles in degrees, surface roughness (`params.ra`, `params.floor_ra`, finish `value`) in µm, `it_grade` a plain grade number.
  - **Decided (end-to-end round): N grades.** An N roughness grade (`N8`, ISO 1302) is a lookup, not a value in µm: N1 = 0.025, N2 = 0.05, N3 = 0.1, N4 = 0.2, N5 = 0.4, N6 = 0.8, N7 = 1.6, N8 = 3.2, N9 = 6.3, N10 = 12.5, N11 = 25, N12 = 50 µm Ra. A surface-finish fact whose text is `N<1-12>`, or whose parameter is `N_grade` with a whole-number value, is converted before Gemini sees it (parameter `Ra`, the table's value, `converted_from: "N_grade"`). The finish is stored as `Ra` with that value, unit `um`, and the drawing's text kept (`text: "N8"`, `text_unit` null: the 8 is a grade, not a unit). A number outside 1-12 is left as written. Inch drawings are converted to mm (µin → µm) before Gemini sees the facts. Tolerance units must never be ambiguous.
  - **Decided (Step 5 Part A): conversion + `text_unit`.** Every stored tolerance number is mm (`upper_mm`, `lower_mm`), every surface-finish value µm (`unit: "um"`). The drawing's own text is kept next to them (`text`) with the unit its numbers are in (`text_unit`: `mm | inch` for tolerances, `um | uin` for finishes), so the user can compare with the drawing. A tolerance without limits (a fit code such as `H7`, or a general standard) has no unit: `text_unit` is `null`. Inch → mm at 4 decimals (exact for values given to 0.001"); µin → µm by the standard Ra series (63 µin = 1.6 µm). Tolerances and finishes are not written by Gemini: they are built from the tolerance / finish facts the feature cites.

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
  drawing_id UUID FK -> drawings.id (ON DELETE CASCADE)
  verification_id UUID      -- (verification_id, verification_version) FK ->
  verification_version INT  --   verification_versions: the confirmed snapshot it was built from
  version INTEGER           -- increments per drawing_id; never reused or renumbered
  features_json JSONB       -- material, bounding box, features, unassigned facts
  stock_json JSONB          -- NULL allowed until confirmed
  status TEXT               -- 'draft' | 'blocked_missing_fields' | 'confirmed'
  generated_by TEXT         -- 'gemini' (the model name is generation_json.model)
  generation_json JSONB     -- how it was generated, see below (migration 0007)
  revision INTEGER          -- optimistic lock for PATCH/confirm; continues per drawing
  created_at TIMESTAMPTZ
  updated_at TIMESTAMPTZ
  confirmed_at TIMESTAMPTZ  -- set iff status = 'confirmed'
  confirmed_by TEXT
  UNIQUE (drawing_id, version); a trigger refuses any UPDATE of a confirmed row
```

`generation_json`:
- `model`: the Gemini model that answered (the fallback model if it was used); `prompt_version`; `temperature` (0).
- `rejected_features`: Gemini features not stored, with every reason.
- `notes`: the generation notes (`generation_notes` in responses): cleared notes / axial positions, unmatched material, missing bounding box, inch drawing, stock not suggested.
- `raw_output`: Gemini's response text exactly as returned, before any check or rejection. Kept for "why did it call this X?" questions; not sent in API responses.

The seeded `stock_catalog` is sample data. Replace it with the shop's real stock sizes before real use.

---

## Feature structuring (Step 4, built)

- Gemini gets the original drawing plus the verified facts, one line per ref. The call reuses Module 1's helper (retries, fallback model, usage logging).
- Gemini model is a config setting (`PART_MODEL_GEMINI_MODEL`). Temperature 0 (Step 6 round, A2: Module 1's helper got an optional `temperature`, default unchanged; only this module passes 0). Timeout `PART_MODEL_TIMEOUT_S` = 180 s.
  - **Decided: Gemini model.** Default `gemini-3.5-flash-lite` (`PART_MODEL_GEMINI_MODEL` empty = Module 1's `GEMINI_MODEL`). It is configurable: set `PART_MODEL_GEMINI_MODEL` to use another model for this module only. Locknut comparison (17 Dec 2026): flash-lite 8 features / 1 rejected / 42 unassigned in 6 s; flash 5 / 5 / 46 in 56 s (4 of its 5 rejections were location notes, which no longer reject). A rerun after fix 1: flash-lite 9 / 2 / 37 in 11 s; flash failed with 503 (not retried). At temperature 0 (Step 6 round): flash-lite 10 / 0 / 35 in 5 s, 1 location note cleared.
- Material does not come from Gemini. **Decided (milled drawing round):** it is resolved from the verified material's structured fields (`family`, `grade`, `condition`, `raw_text`), normalised (case, spaces, hyphens, dots, slashes ignored), against the tooling aliases and the materials' own names (`material_code`, `common_name`, AISI/SAE, EN name/number, UNS). The family narrows the match to its tooling categories (aluminium → `aluminium_wrought`/`aluminium_cast`, ...). If nothing matches, the grade is tried without its temper (`6061-T6` → `6061`, with a note to check the temper). Exactly one material → used. Several → listed in `material.candidates` with a note, the user picks; the code never picks between several. Only a family and no grade → every material of that family is a candidate, unless the shop's own alias for that word exists (e.g. `STEEL` → `GENERIC_STEEL`). Nothing → the user picks from the whole list.
- A Gemini feature is rejected (not stored; returned in `rejected_features` with every reason; logged) when:
  - a `source_ref` is missing, repeated or does not exist;
  - a number in its params or thread size is in no verified fact of the drawing at all (an invented value; tolerances and finishes cannot fail this: they are built in code from the cited facts, not written by Gemini);
  - it fails the Pydantic model.
  - **Decided (end-to-end round): a number from a fact the feature does not cite clears the param.** When a param's number is in none of the facts the feature cites but is in another verified fact of the drawing, Gemini took it from the wrong fact (the locknut's OD and bore were given the overall length 216.916, its grooves the other OD 88.8746). The feature is kept, that param cleared, confidence set to `low`, and the generation note names the facts that state the number. A required param left empty is asked for by the confirm gate (`PARAM_MISSING`). Every value kept is still a number of a fact the feature cites. Module 1's link ids (`feature_ref: "f3"`, `dimension_ref: "d8"`) are not numbers of the drawing (before, `d8` made an 8 traceable).
  One bad feature never fails the whole run. A number in the location note or the axial position that is not in the cited facts does not reject the feature (see Location: that field is cleared and confidence set to `low`).
- `unassigned_facts` is computed in code: every verified fact the part model does not use.
- **Decided (milled drawing round): completed from the verified data, in code, each step a generation note.**
  - Facts the verified data links (Module 1 `feature_ref` / `dimension_ref`, followed through: feature → dimension → its tolerance) to a fact the feature cites are attached to its `source_refs`, but only when no other feature cites that fact (a link is never split).
  - A depth a cited fact gives — the thread's depth for `THREADED_HOLE` / `THREAD_ID` first, otherwise a dimension with `dim_type` `depth` — fills an empty `depth` param. Several different depths → not filled, the note asks the user. A depth Gemini gave is kept.
  - `quantity` from the counts the feature's facts state. **Decided (end-to-end round):** the `count` of a Module 1 feature it cites, and "NX" written in any feature, thread or note it cites or is linked to (Module 1 links followed upward: tolerance → dimension → feature). "NX" is a whole number then X: `19X GROOVES`, `4 x Ø6.6`, `3 X 3/8-16 UNC`. A size pair (`40 x 20`), a chamfer (`0.5 x 45°`, `2 x 45°`) or a thread pitch (`M6x1.0`) is not a count. A count of 1 is Module 1's default, so a count above 1 wins over it. Different counts above 1 → left at 1 with a note naming the facts.
  - **Decided (end-to-end round): impossible geometry is a warning.** After the features are built: two outside diameters (`OD_CYLINDER`) over the same axial zone with different diameters; a bore (`ID_BORE`, `AXIAL_HOLE`, `GROOVE_ID`) not smaller than the outside diameter in the same zone, or than the part's diameter; a feature whose length / depth / width is longer than the part (round part: the length along the turning axis; its axial zone must also lie inside the part) or larger than the box's longest side; a diameter larger than the part. Each one → confidence `low` on the features involved and a note; nothing is changed, and the confirm gate does not block on it. A zone is the axial position plus the feature's extent (OD_CYLINDER `length`, bores / threads `depth`, grooves `width`); a position from the right end is converted with the part length. Features without a position are not compared. (The bush's v3 answer, Ø51 and Ø55 both 76 long from the left over Ø64: caught.)
  - The face check above.
- Gemini is told to return `unknown` for a face it cannot read, and never to output a value that is not in the facts.
- **Decided (end-to-end round, prompt `part-model-structure-v5`): one callout → one feature.** A callout (a Module 1 feature, a thread, a note with its own text) gives the values and the count of one feature only; Gemini must never copy a value, a thread size or a count from another feature's callout (the locknut's counterbore took the tapped hole's 3/8-16 and 3X). This is a prompt rule; the code does not detect it.

## Stock suggestion (Step 3, built)

- Needed size = bounding box + allowance on every side (`STOCK_ALLOWANCE_PER_SIDE_MM`, default 3 mm).
- **Decided (end-to-end round): the bounding box is at the upper limit.** Each side of the generated box is set to the largest size its tolerance allows, so the stock holds every part the drawing accepts: `limits` → the upper size (8.54-8.56" → 8.56" = 217.424 mm); `plus_minus` → nominal + the plus deviation (Ø51 +0.1 → 51.1; a minus-only tolerance adds nothing); `limits` values that look like deviations (zero / negative, or under 10 % of the nominal) are read as deviations. A fit code or a general tolerance gives no limit (nominal kept). A side's tolerance is one linked (`dimension_ref`) to a cited dimension of that value, or a cited `limits` tolerance with that value as a limit; its ref is added to the box's `source_refs` and a note gives the change. Feature params stay at the nominal size. Note: the locknut's dual dimension shows `[216.8-217.2]` mm, rounded by the drawing; the box uses the exact conversion of the inch limit (217.424).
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
  - Generation needs the drawing's verification to be confirmed now (a reopened verification gives 409 `VERIFICATION_NOT_CONFIRMED`); it uses the latest confirmed snapshot.
  - Overlapping clicks: while one generation runs, a second gets 409 `GENERATION_IN_PROGRESS` (database advisory lock). A second click after the first has finished is a new request and creates the next version, by design.
- `GET /api/v1/drawings/{id}/part-model`: the latest version + gate issues (`missing_fields`, `can_confirm`) + `rejected_features` + `generation_notes`. 404 `PART_MODEL_NOT_FOUND` when the drawing has no part model yet.
- `PATCH /api/v1/drawings/{id}/part-model`: JSON-patch operations (Module 2 style, with `expected_revision`) on `/material`, `/bounding_box`, `/features`, `/stock`: add, update or delete features, change type, set location, edit stock, acknowledge an unknown face, set the turning axis. Features are edited one at a time (`/features/-`, `/features/2/...`); replacing the whole `/features` list is refused. A user-added feature gets `origin: "user"` and the next free id. Behaviour on an already-confirmed model: decided in Step 5 (reject with 409, or create a new draft version). Record the decision here.
  - **Decided: PATCH on a confirmed model is rejected with 409 `PART_MODEL_CONFIRMED`.** A confirmed part model never changes (a database trigger also refuses any update of a confirmed row). To change it, generate a new version, which starts as a new draft; the confirmed version is kept. The stock-suggestion endpoint answers the same 409 on a confirmed model.
- `POST /api/v1/drawings/{id}/part-model/stock-suggestion`: optional `allowance_per_side_mm`.
- `POST /api/v1/drawings/{id}/part-model/confirm`: 409 with the full issue list. Idempotent if already confirmed.
- `GET /api/v1/stock`: list the stock catalog.
- `GET /api/v1/part-model/vocabulary` (added in Step 6): feature types (code, name, rotational, required and optional params), faces and tooling materials, for the review screen's pickers. Read-only; the lists come from `part_model.py` and the tooling `materials` table.

## Confirm gate

The 409 lists every failed condition at once (not only the first), with the feature id, type and param where relevant, e.g. "F3 (POCKET): depth missing".

Cannot confirm unless:
- `material_code` is resolved.
- The bounding box is present.
- Round part: the turning axis is known (see the turning axis rule; `TURNING_AXIS_UNCLEAR` otherwise).
- There is at least 1 feature.
- No feature is missing a required param.
- No feature has a param its type does not have (`PARAM_NOT_ALLOWED`; only rows stored before the rule can).
- **Decided (final-check round): limits that look like deviations.** No tolerance typed `limits` (upper / lower size) whose values look like deviations: zero or negative, or under 10 % of the nominal size (`TOLERANCE_TYPE_SUSPECT`, naming the feature and the tolerance; the bush's Ø60 "0 / -0.030"). The nominal is the tolerance's linked dimension (`nominal_mm`, set at generation from `dimension_ref`), else the feature's smallest size param. Nothing is converted: the message says to fix the tolerance type in verification and generate again.
- Non-rotational features: `location.face` is not `unknown`, unless the user acknowledged that feature. On a round part, an axial position also places a non-rotational feature.
- Rotational features: axial position is present.
- Stock is present, and stock `material_code` equals part `material_code`.
- **Decided (final-check round): stock shape.** Round bar for a round part, block or plate for any other (`STOCK_SHAPE_MISMATCH`), unless the user acknowledged the shape (`stock.shape_acknowledged`; a new stock starts unacknowledged).
- `stock_fits()` passes (same function as Step 3, not rewritten).

## Error / Edge Cases

- Verification not confirmed: 409, generation does not run.
- Generation already running for this drawing: 409.
- Generation failure (timeout, 503, rate limit, unusable answer): 503 `AI_UNAVAILABLE`, nothing is stored. A previous version (if any) is untouched and keeps its own status; with no previous version there is still no part model (GET returns 404).
  - **Decided (end-to-end round): the log says why.** The API answer is the same for every failure (503 `AI_UNAVAILABLE`, empty `details`). The error log record "Part-model generation failed" carries `failure`: `kind` (`overload` 503 / UNAVAILABLE, `quota` 429 / RESOURCE_EXHAUSTED, `auth` 401 / 403 / an invalid API key, `timeout` 408 / 504 / DEADLINE_EXCEEDED / a client timeout / the time budget used up, `bad_request` other 4xx, `server_error` other 5xx, `network`, `empty_response`, `bad_output` for an answer that is not JSON in the expected shape, `other`), the underlying `error_type` and `message` (500 characters at most), Gemini's `http_code` and `status`, and the `model`. Nothing about a failure is stored in the database (no row is written).
- Regenerating creates a new version. Old versions are kept.
- Re-confirming is idempotent.

---

## Review screen (Step 6)

Interim frontend, same approach as Module 2 (easy to replace later). Must show:
- Loading state during generation (up to 180 s); the generate button is disabled while running.
- Feature table: type, quantity (`4×`, editable), params, tolerance, finish, location (face, the view it was read from, the dimensions that place it), confidence badge, origin. Low-confidence rows first or highlighted. Type editable from the tooling feature list.
- Each tolerance's original drawing text, with its `text_unit`, next to the feature (and each finish's text likewise). Wrong tolerance matching (e.g. the locknut's 76.2 mm bore paired with the 2.766–2.770" limits by both models) can only be caught by the user comparing this text with the drawing.
- Missing params shown on the feature row.
- Location: face picker for non-rotational features; axial position input for rotational ones (and, on a turned part, for holes and chamfers too); "acknowledge unknown face" action.
- Turning axis picker (x / y / z) when the gate reports `TURNING_AXIS_UNCLEAR`.
- Material: when several tooling materials match, each candidate is a one-click choice.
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
- Two overlapping generate clicks never create two versions (the second gets 409 while the first runs).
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
6. Review screen: done (Part A fixes `f975f63`; screen in the next commit). Interim UI at `/part-models` and `/drawings/{id}/part-model`.
7. Final check (above): done. The results are in the build notes (`02-5-module-2-5-part-model.md`, "End-to-end round"), and the Module 1 issues found are in `module-1-extraction-findings.md`. Still to do: push and the PR.

## Prompt for the coding assistant

> Read "C2P Module 2.5 Part Model Spec" (version 2). It replaces the earlier draft. Implement step {N} of the Build order only. Follow the same folder structure, error envelope, logging and test conventions as Module 2. Do not modify Module 1, 2 or 3 code. If the code already built disagrees with this spec, stop and tell me; do not change it on your own. Report the files created or changed, decisions you made yourself, and the test count.
