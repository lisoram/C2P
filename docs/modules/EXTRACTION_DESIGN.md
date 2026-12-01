# C2P Module 1 — Extraction design (v2, 28 Nov 2026)

## Decisions
1. Drawings follow the ISO standard (default unit mm, first-angle projection, general tolerance usually ISO 2768, all 14 GD&T symbols incl. concentricity and symmetry).
2. Two groups:
   - Group 1, drawing features: features, dimensions, tolerances, gdt, threads, surface finish on a specific surface.
   - Group 2, material & part info: material (incl. heat treatment), notes (manufacturing, coating, marking), general surface finish, metadata.
3. Extraction route: Group 2 (title block and notes) first, then Group 1, then a final check. The schema key order follows this route.
4. The output has exactly 11 top-level keys, in this order: metadata, material, notes, features, dimensions, tolerances, gdt, threads, surface_finish, unclassified, p1_check. There is NO separate heat_treatment list: heat treatment and hardness are `material` items with `item_kind: "heat_treatment"`.
5. Surface finish is split by `scope`: `surface` (Group 1, linked to a feature) or `general` (Group 2).
6. Heat treatment and hardness are P1. They decide tooling as much as the material grade does.
7. `features` acts as a folder: dimensions, gdt, threads and surface finish point to a feature (`feature_ref`); tolerances point to a dimension (`dimension_ref`).
8. `metadata` = title block details (part name, drawing no., revision, scale, projection, quantity, units). It no longer means "combination of all saved data".
9. An `unclassified` list catches anything Gemini can't place, so nothing is silently dropped.
10. P3 items (metadata, marking, general notes) are stored as original text only, to save output tokens.
11. Gemini only reads and sorts. Priority and missing-data detection are done by code, using the tables below.
12. Production quantity is not extracted. "Quantity" in metadata is the title-block QTY (usually per assembly), not batch size.
13. Checks are flags only in Module 1. No extra Gemini re-check call is made. The re-check will be built later inside the extraction service (not the Module 2 bot), once real drawings show how often it is needed.
14. Tolerance values: for `plus_minus`, upper/lower are signed deviations; for `limits`, they are absolute sizes. Fits (H7) store only `fit_code`; converting fits to numbers (ISO 286) is left to code later.

## Priority table (applied by code after extraction)

| Priority | Group 1: Drawing features | Group 2: Material & part info |
|---|---|---|
| P1 | features; dimensions (diameter, length, depth, and `other`); tolerances (incl. general); threads; gdt (frames + datums) | material (base_material and heat_treatment); notes of type manufacturing or coating |
| P2 | dimensions (chamfer, radius, angle, location); surface_finish scope=surface | surface_finish scope=general |
| P3 | none | metadata; notes of type marking or general |

Unclassified items have no priority. They are shown to the user for review.

## Checks (flags only, rules_version "2")

| # | Flag code | When | Priority |
|---|---|---|---|
| 1 | MATERIAL_MISSING | No `base_material` item | P1 |
| 2 | MATERIAL_GRADE_MISSING | `base_material` has no `grade`, **or (v2) the grade is only a family word**: STEEL, ALUMINIUM/ALUMINUM, BRASS, BRONZE, COPPER, CAST IRON, TITANIUM, PLASTIC (case and spacing ignored) | P1 |
| 3 | DIMENSIONS_MISSING | No dimensions at all | P1 |
| 4 | TOLERANCE_MISSING | A dimension that is not `is_basic` and not `is_reference` has no tolerance pointing to it, AND there is no general tolerance. (If a general tolerance exists, the dimension is covered: no flag.) | P1 |
| 5 | HEAT_TREATMENT_UNCONFIRMED | `base_material` family is `steel` or `tool_steel` and there is no `heat_treatment` item | P1 |
| 6 | DATUM_REFERENCE_MISSING | A gdt frame lists a datum letter with no matching `kind: datum` item | P1 |
| 7 | GDT_UNREADABLE | A gdt frame has symbol `unknown`, or no symbol, or no value | P1 |
| 8 | THREAD_PITCH_ASSUMED | Metric thread with no `pitch`: assume coarse pitch, ask to confirm | P1 |
| 9 | THREAD_PARSE_MISMATCH | `nominal_diameter` disagrees with code's own regex parse of `raw_text`. Trust the regex. (Guards the "M10 lost its 10" bug.) | P1 |
| 10 | DIMENSION_IN_TITLE_BLOCK | A dimension has `source: title_block`. Exclude it. (Guards the "title-block size code as dimension" bug.) | P1 |
| 11 | BROKEN_REFERENCE | A `feature_ref` or `dimension_ref` points to an id that doesn't exist | P1 |
| 12 | CATEGORY_UNREADABLE | `p1_check` says `unreadable` for a category (put the category name in the message) | P1 |
| 13 | UNITS_ASSUMED_MM | No `units` item in metadata: assume mm (ISO) | P1 |
| 14 | TOLERANCE_UNLINKED (v2) | A dimension's `raw_text` contains a tolerance (limits like `a-b`, `±`, `+x/-y`, or an ISO 286 fit code such as H7/g6 right after the size) but no tolerance item points to it. **Fires even when a general tolerance exists**: otherwise the general tolerance would silently replace a tighter one. Takes the place of check 4 for that dimension (no double flag). | P1 |

Note: `not_present` in `p1_check` is fine for threads and gdt (many parts have none). Missing material and dimensions are caught by checks 1 and 3; missing tolerances by checks 4 and 14.

### Rules version history
- **"1"** (28 Nov 2026): checks 1–13.
- **"2"** (30 Nov 2026): check 14 added; check 2 also treats a family word as a missing grade. Found on sample 5.jpeg, where Gemini dropped six limit tolerances (`Ø3.524-3.525` and so on) without any flag because a general tolerance existed, and stored "STEEL" as the grade. Extractions stored earlier keep `rules_version: "1"` in their `checks_json`.

## Storage of check results
`raw_json` stores Gemini's output unchanged. `checks_json` (new JSONB column on `extractions`) stores code's judgement:

```json
{
  "rules_version": "2",
  "prompt_version": "3",
  "model": "gemini-3.5-flash-lite",
  "priorities": {"d1": "P1", "d2": "P2", "m1": "P1"},
  "flags": [
    {"code": "TOLERANCE_MISSING", "priority": "P1", "item_id": "d2", "message": "Dimension 50 has no tolerance and no general tolerance is given."}
  ],
  "excluded_items": ["d7"]
}
```
- `prompt_version` and `model` record which system prompt and which Gemini model produced `raw_json` (the fallback model if it was used). `PROMPT_VERSION` in `gemini_extractor.py` must be bumped whenever the prompt changes.
- `item_id` is null for drawing-level flags (e.g. MATERIAL_MISSING, UNITS_ASSUMED_MM).
- `excluded_items` lists ids removed by a check (e.g. DIMENSION_IN_TITLE_BLOCK). They stay in `raw_json`.
- Items without an `id` (metadata, unclassified) don't appear in `priorities`. Their priority is fixed by the table above.

## Changes from sample-drawing tests (29–30 Nov 2026)
Found by running real drawings (samples 1–5); the full prompt is in [extraction_system_prompt.md](extraction_system_prompt.md).
- `feature_type` gains `external_diameter` and `external_thread`.
- Feature rules: each turned diameter step is one feature; a repeated pattern (4X, 3 PLACES) is one feature with `count`; a thread is one feature; chamfers, edge breaks and fillets are dimensions, not features.
- Material only from a field labelled MATERIAL / MATL / Werkstoff / Materiale / Made of (or a note stating it). Without one, `base_material` is left out, so check 1 fires. Before this rule, the pump type, model code or similar fields were stored as the grade.
- Quantity only from a field labelled QTY / Quantity / Menge / Stück. Part numbers are never quantity.
- A value in square brackets next to another value is the same dimension in the alternate unit: one dimension in the primary unit. Round brackets still mean reference.
- Never convert units or angles ("±10′" stays as written).
- General tolerance tables: if a standard is named (ISO 2768 / DIN ISO 2768), one general item with the standard. Rows are listed only when no standard is named (e.g. ASME ".XX = ±.01").
- GD&T symbol list in the prompt, general surface-finish recognition, surface-symbol numbers are Ra unless N1–N12.

## Related Module 1 build decisions (28 Nov 2026)
- Extraction runs as a FastAPI background task. The upload returns `drawing_id` with status `uploaded`; the client checks status via GET.
- On startup, drawings stuck in `uploaded` for more than 10 minutes are marked `failed` with `error_code: "INTERRUPTED"`.
- Failure details are stored on `drawings` in `error_code` and `error_detail`. DWG/DWT conversion failures use `DWG_CONVERSION_FAILED`, separate from extraction failures.
- STEP files are read with `cadquery-ocp-novtk` (pip-installable OpenCascade, no visualisation part), not pythonocc-core (conda only).
- Default upload limit: `MAX_UPLOAD_MB=25`, set in `.env`.
- Deploy target not final (likely Render or Railway via Docker). Use a Debian-based `python:3.12-slim` image, never Alpine.

## Notes for the coding assistant
- Rebuild this schema as Pydantic models in the Module 1 schemas file, keeping the key order. Optional fields are left out instead of set to null. In Step 0, confirm with one test call that Gemini accepts the schema.
- Store the system prompt as a file in the extraction service and load it at runtime. Send the system prompt and schema first and unchanged on every call, so Gemini's implicit caching can apply.
- This changes the original Module 1 spec: the output has `features`, `unclassified` and `p1_check` in addition to the original 8 lists, and `metadata` has a new meaning.
