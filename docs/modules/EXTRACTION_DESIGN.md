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
13. Checks are flags only in Module 1; the main checks never call Gemini. **Changed 1 Dec 2026:** the earlier decision "no re-check call in Module 1" no longer holds for GD&T symbols. Sample tests showed Gemini reads numbers and datum letters reliably but misreads symbols (◎ and ↗ as ⊥, cylindricity as circularity, symmetry as parallelism). An experimental, off-by-default re-check (see "GD&T symbol re-check" below) now sends a focused second read of each frame on a cropped, enlarged image. It lives inside the extraction service, not the Module 2 bot. It stays off until measurement shows it helps.
14. Tolerance values: for `plus_minus`, upper/lower are signed deviations; for `limits`, they are absolute sizes. Fits (H7) store only `fit_code`; converting fits to numbers (ISO 286) is left to code later.

## Priority table (applied by code after extraction)

| Priority | Group 1: Drawing features | Group 2: Material & part info |
|---|---|---|
| P1 | features; dimensions (diameter, length, depth, and `other`); tolerances (incl. general); threads; gdt (frames + datums) | material (base_material and heat_treatment); notes of type manufacturing or coating |
| P2 | dimensions (chamfer, radius, angle, location); surface_finish scope=surface | surface_finish scope=general |
| P3 | none | metadata; notes of type marking or general |

Unclassified items have no priority. They are shown to the user for review.

## Checks (rules_version "4")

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

| 15 | GDT_FORM_WITH_DATUM (v3) | A gdt frame whose symbol is a form tolerance (flatness, straightness, circularity, cylindricity) lists a datum. Form tolerances take no datum: the drawing is wrong or the symbol was misread. When the GD&T re-check ran, a frame is judged on its re-checked symbol ("unknown" does not count), otherwise on the first-pass symbol, so a corrected misread raises no false alarm. | P1 |
| 16 | TEXT_CORRUPTED (v3) | Any text in an item contains control characters (Gemini lost a symbol such as Ø, ± or µ). Nothing is guessed or edited. | P1 |
| 17 | GDT_DUPLICATE_FRAME (v3) | Two frames with the same symbol, value, diameter zone, modifier and datums AND overlapping boxes: probably one frame listed twice. Identical callouts in different views (no overlap) are real and not flagged. Nothing is removed. A phantom frame placed elsewhere is not caught. | P1 |
| 18 | VALUE_NOT_IN_TEXT (v4) | A stored number that its own `raw_text` does not show: a dimension's `value` / `secondary_value`, a surface finish's `value`, a GD&T frame's `value`. A converted value still matches: inch ↔ mm (× / ÷ 25.4, rounded, at most 0.5 % off), a fraction or mixed number (`3/8` = 0.375, `2-7/8` = 2.875, `1 1/2` = 1.5), µin ↔ µm (the standard Ra series, 63 µin = 1.6 µm, or × 0.0254 rounded), an N grade (`N8` = Ra 3.2 µm = 125 µin). Numbers are also read without a leading zero (`.38`) and with a decimal comma (`0,5`). A decimal as written is never rounded (3.0 does not match "2.766"); angles are compared as written. Skipped when the text has no number. Catches a value edited in review whose text was left as read (sample 5.jpeg: d3 read 2.766, its value edited to 3.0). Nothing is edited. | the item's own |
| 19 | VALUE_OUTSIDE_TOLERANCE (v4) | A dimension's `value` is outside the limits of the `limits` tolerance linked to it (`dimension_ref`), also allowing the value in the other unit (inch ↔ mm, rounded). Limits that look like deviations (a limit at or below zero, or both under 10 % of the size) are skipped: Module 2.5 flags those (TOLERANCE_TYPE_SUSPECT). | the item's own |

Note: `not_present` in `p1_check` is fine for threads and gdt (many parts have none). Missing material and dimensions are caught by checks 1 and 3; missing tolerances by checks 4 and 14.

### Rules version history
- **"1"** (28 Nov 2026): checks 1–13.
- **"2"** (30 Nov 2026): check 14 added; check 2 also treats a family word as a missing grade. Found on sample 5.jpeg, where Gemini dropped six limit tolerances (`Ø3.524-3.525` and so on) without any flag because a general tolerance existed, and stored "STEEL" as the grade. Extractions stored earlier keep `rules_version: "1"` in their `checks_json`.

- **"3"** (1-2 Dec 2026): checks 15 (GDT_FORM_WITH_DATUM), 16 (TEXT_CORRUPTED) and 17 (GDT_DUPLICATE_FRAME) added. Results may also carry the re-check flags `GDT_SYMBOL_MISMATCH`, `GDT_BOX_INVALID` and `GDT_RECHECK_FAILED` and a `gdt_recheck` block. Extractions stored earlier keep their old `rules_version`.
- **"4"** (24 Dec 2026): checks 18 (VALUE_NOT_IN_TEXT) and 19 (VALUE_OUTSIDE_TOLERANCE) added; both block confirmation in Module 2. Found on sample 5.jpeg, where a bore read as 2.766 in (limits 2.766-2.770) had its value edited to 3.0 in review with the text and the tolerance left as read; Module 2.5 then built a Ø76.2 bore that is not on the drawing. Their flags take the item's own priority (a chamfer's angle: P2). The unit tables (inch, µin, Ra series, N grades) are shared with Module 2.5 in `app/core/units.py`. Extractions stored earlier keep their old `rules_version`.

## GD&T symbol re-check (experimental, 1 Dec 2026)
Branch `feature/m1-gdt-recheck`. Off unless `GDT_RECHECK_ENABLED=true`. Which read wins (first pass or re-check) is **not decided**: it will be decided after measuring on real drawings.

**First pass (prompt_version "4" onwards).** Each gdt item of kind `frame` gets an optional `box_2d`: the box around the whole feature control frame, `[ymin, xmin, ymax, xmax]` normalized to 0-1000 (Gemini's documented format, y first, origin top-left). The prompt gets one new rule for it; nothing else in the prompt changed. The Gemini schema is just `list[int]`. Parsing is lenient so a bad box can never fail the first pass: floats are rounded, anything that is not a list of numbers becomes null, and the length (exactly 4) and range are checked in Python by the re-check.

**Re-check (after the first pass; images and single-page PDFs only).**
- Skipped for DXF/DWG/DWT/STEP (no image). Multi-page PDFs are skipped with `recheck_skipped: "multi_page"` (v1 does not know which page a box belongs to). PDFs are rendered with pypdfium2 (BSD/Apache; PyMuPDF is AGPL and is not used); crops are cut with Pillow.
- A box is unusable if it is not 4 numbers, is outside 0-1000, has min >= max, is tiny (< 1% of the width or < 0.4% of the height), or covers more than half the sheet. Such a frame (or one with no box) gets `GDT_BOX_INVALID`, for that frame only, and is not re-checked. JPEG EXIF rotation is applied before cropping.
- Crop = box + 15% on each side (clamped to the image), upscaled to at least `GDT_RECHECK_MIN_HEIGHT_PX` (default 300) tall, sent at high media resolution whatever `GEMINI_MEDIA_RESOLUTION` is.
- ALL crops go in ONE Gemini call (label "Frame g3:" before each image) with its own small prompt (`prompts/gdt_recheck_prompt.md`, `recheck_prompt_version` "1") and schema. Output: `{frames: [{frame_id, symbol}]}`, same 15-value symbol enum.
- Same model, same retry/fallback code, same 7-minute Gemini budget as the first pass. If under 60 s of the budget is left, the re-check is skipped and flagged instead of started. Token usage is logged separately (`purpose: gdt_recheck`, text vs image tokens), and so is the latency of each re-check call together with the budget left when it started ("GD&T re-check call finished"), to tune the 60 s threshold.
- Safety: any error (Gemini, bad image, timeout, bug) is logged and flagged `GDT_RECHECK_FAILED`; the first-pass result is stored as usual. `raw_json` is never changed.

**Stored in `checks_json`:**
```json
"gdt_recheck": {
  "recheck_prompt_version": "1",
  "model": "gemini-3.5-flash-lite",
  "results": [{"frame_id": "g3", "first_read": "perpendicularity", "recheck": "circular_runout", "agree": false}],
  "recheck_skipped": "multi_page"
}
```
`recheck` and `agree` are null when a frame is missing from the reply; that raises `GDT_RECHECK_FAILED` for that frame. `recheck_skipped` appears only when the re-check did not run (`multi_page`, `budget`).

| Flag | When | Priority |
|---|---|---|
| GDT_SYMBOL_MISMATCH | first read and re-check differ; the message and the `gdt_recheck` block keep both readings (item = the frame) | P1 |
| GDT_BOX_INVALID | the frame has no usable box, so it was not re-checked (item = the frame) | P1 |
| GDT_RECHECK_FAILED | the re-check did not run or failed: error, timeout, no budget, multi-page PDF (drawing level, no item); or one frame is missing from the reply (item = that frame) | P2 |

## Storage of check results
`raw_json` stores Gemini's output unchanged. `checks_json` (new JSONB column on `extractions`) stores code's judgement:

```json
{
  "rules_version": "3",
  "prompt_version": "6",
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

## GD&T table rows are not frames (prompt_version "5", 1 Dec 2026)
Found on `5.png` while measuring the re-check: Gemini turned the four rows of the "GEOMETRIC TOLERANCES (GD&T)" table (feature / tolerance / datum, no drawn symbols) into `frame` items, guessed a symbol for each from the row name, and gave them boxes. The prompt now says only frames drawn on the views are gdt items; table rows go to `unclassified` (so nothing is silently dropped). This is independent of the re-check.

## Lost symbols and repeated frames (prompt_version "6", 2 Dec 2026)
- **Control characters instead of Ø, ± and µ** (only on `2.jpeg`, in all four runs). The parser rejects a literal control byte, so these arrived from Gemini as `\u00XX` escapes in its response; the code stored them unchanged. The raw response text was not saved, so this is by elimination. The codes differ between runs, so they cannot be mapped back. Fix: a prompt line asking for the characters themselves, plus check 16 as the safety net.
- **Repeated frames dropped** (`2.jpeg`: 2 of 4 frames). No result listed any callout twice although the drawing repeats many, so Gemini merges identical callouts across views. The prompt now asks for every drawn frame. Dimensions were left as they are.

## Future item: a dedicated `gdt_table_rows` field
Since prompt "5", rows of a GD&T table go to `unclassified` instead of becoming frames. They are deliberately kept: on some drawings (`5.png`) the tolerances exist only in the table. `unclassified` is noisy as a result (Gemini also puts other tables there). Later: give GD&T table rows their own field (feature, tolerance, datums, raw_text), separate from frames and from `unclassified`.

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
