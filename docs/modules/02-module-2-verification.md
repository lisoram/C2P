# Module 2: Verification (human in the loop)

**Status:** Phase A (backend) and Phase B (interim frontend) built.
**Branch:** `feature/m2-verification`

## Flow
```
drawing 'extracted' ──► GET verification (draft = copy of extractions.raw_json)
        │                    ▲
        │   PATCH (JSON Patch) ── manual edits and accepted bot proposals
        │                    │
        │   POST bot ──► proposal only, nothing written
        ▼
POST confirm ──► gate ──► embed + Qdrant upsert ──► commit: 'confirmed' (version n), drawing 'verified'
        │
        └─ POST reopen ──► editable again (version n stays valid) ──► confirm = version n+1
                                                                  └─► discard = back to version n
```
`extractions.raw_json` is never modified.

## API (under /api/v1)
| Method & path | Success | Errors |
|---|---|---|
| `GET /drawings/{id}/verification` | 200 state | 404 `DRAWING_NOT_FOUND`, 409 `DRAWING_NOT_EXTRACTED` |
| `PATCH /drawings/{id}/verification` `{expected_revision, operations}` | 200 state | + 409 `STALE_REVISION` (`details.current`), 409 `VERIFICATION_ALREADY_CONFIRMED`, 422 `INVALID_PATCH` / `SCHEMA_VALIDATION_FAILED` / `VALIDATION_ERROR` |
| `POST /drawings/{id}/verification/bot` `{instruction, revision}` | 200 `proposed` or `clarification_needed` | + 409 `STALE_REVISION`, 409 `VERIFICATION_ALREADY_CONFIRMED`, 503 `AI_UNAVAILABLE` |
| `POST /drawings/{id}/verification/confirm` `{expected_revision?}` | 200 state (idempotent) | + 409 `MISSING_REQUIRED_FIELDS` (`details.missing_fields`), 409 `P1_DATA_MISSING` (`details.checks`), 409 `STALE_REVISION`, 503 `KNOWLEDGE_BASE_UNAVAILABLE` |
| `POST /drawings/{id}/verification/reopen` `{expected_revision?}` | 200 state | + 409 `VERIFICATION_NOT_CONFIRMED`, 409 `STALE_REVISION` |
| `POST /drawings/{id}/verification/discard` `{expected_revision?}` | 200 state (back to the latest version) | + 409 `NOTHING_TO_DISCARD`, 409 `STALE_REVISION` |
| `GET /drawings/{id}/verification/versions` | 200 `[{version, verified_by, verified_at}]`, newest first | + 409 `VERIFICATION_NOT_CONFIRMED` |
| `GET /drawings/{id}/verification/versions/{n}` | 200 `{version, verified_by, verified_at, verified_json}` | + 404 `VERSION_NOT_FOUND` |
| `GET /verifications` | 200 every verification with its drawing (`editing`, `confirmed_version`), newest change first | |
| `GET /upload-config` | 200 `{max_upload_mb, accepted_extensions}` | |

The state is: `verification_id, drawing_id, extraction_id, status, revision, verified_json,
missing_fields, can_confirm, warnings, checks, confirmed_version, verified_by, verified_at,
created_at, updated_at`.
The verification row is created by the first GET (PATCH and confirm also create it if
called first). The bot never creates or changes anything.

## Editing rules
- Operations: `add`, `replace`, `remove`. Paths start with one of the 10 list sections;
  `p1_check` is read-only. A section can't be removed: replace it with `[]`.
- Operations apply in order, all or nothing.
- The result must match the extraction schema exactly: unknown keys, values of the wrong
  type and silently altered values are rejected. An explicit `null` unsets an optional field.
- New items added without an `id` get one from the backend. New duplicate ids are rejected.
- Dangling `feature_ref` / `dimension_ref` are allowed and returned in `warnings`.

## Gate (decided 7 Dec 2026: missing P1 data blocks confirmation)
Confirm needs both:
1. `REQUIRED_FIELDS` (default `dimensions,material`). A section needs a non-empty list, except:
   `material` needs a `base_material` item, and dimensions whose current `source` is
   `title_block` don't count.
2. **No missing P1 data.** Module 1's checks are re-run on the current draft on every read and
   write (`checks` in the state), so a fix clears its check at once. Checks meaning "P1 data is
   missing or unreadable" block (`blocking: true`); the rest (possible misreads, consistency) are
   warnings. Each blocking check can be cleared by an edit:

| Blocking check | Cleared by |
|---|---|
| `MATERIAL_MISSING` | adding a base_material item |
| `MATERIAL_GRADE_MISSING` | entering the grade (a family word such as STEEL is not a grade) |
| `DIMENSIONS_MISSING` | adding a dimension |
| `TOLERANCE_MISSING` | linking a tolerance, adding a general tolerance, or marking the dimension basic / reference |
| `TOLERANCE_UNLINKED` | linking a tolerance item (`dimension_ref`) |
| `HEAT_TREATMENT_UNCONFIRMED` | adding a heat_treatment item, or filling the base material's `condition` (e.g. "as rolled, not heat treated") |
| `THREAD_PITCH_ASSUMED` | entering the pitch |
| `DATUM_REFERENCE_MISSING` | adding the datum, or correcting the frame's datums |
| `GDT_UNREADABLE` | entering symbol and value, or deleting the frame |
| `CATEGORY_UNREADABLE` | adding data to that section (`p1_check` itself stays as the extractor wrote it) |
| `UNITS_ASSUMED_MM` | adding a metadata item with key `units` |
| `VALUE_NOT_IN_TEXT` (24 Dec 2026) | correcting the value, or the raw text, so they agree. A value converted inch ↔ mm, µin ↔ µm, from a fraction or from an N grade agrees (Module 1 check 18) |
| `VALUE_OUTSIDE_TOLERANCE` (24 Dec 2026) | correcting the dimension's value or its tolerance limits (Module 1 check 19) |

Warnings only: `THREAD_PARSE_MISMATCH`, `BROKEN_REFERENCE`, `DIMENSION_IN_TITLE_BLOCK`,
`GDT_FORM_WITH_DATUM`, `TEXT_CORRUPTED`, `GDT_DUPLICATE_FRAME`. The GD&T re-check flags are not
re-run on the draft (they need the image).

## Versions and editing after confirmation
- Every confirm stores an unchangeable snapshot in `verification_versions` (1, 2, ...);
  `confirmed_version` is the latest. Verifications confirmed before migration `0004` became
  version 1.
- `reopen` makes a confirmed verification editable. The drawing stays `verified`, and the latest
  version stays valid (in Postgres and in Qdrant) while it is edited. Later modules should read
  the latest version (`versions/{confirmed_version}`), not the draft.
- `confirm` after reopening runs the same gate, stores version n+1 and overwrites the Qdrant point
  (payload `version`; a point without it is version 1). `discard` restores version n; Qdrant is
  not touched.

## Bot
`backend/app/agents/verification_bot/`: LangGraph, stateless, one run per request:
`load_draft → interpret_instruction → validate_ops → build_diff`.

Gemini returns structured output naming targets as `{op, section, item_id, field, value}`;
the value sits in a typed slot chosen by `value_kind` (`number`, `string`, `boolean`, `null`,
`json`). It never writes a JSON Patch path or list index: `convert.py` looks them up in the
current draft. `metadata` and `unclassified` items have no id in the schema, so the bot sees
handles such as `metadata-1`.

`raw_text` is changed only if the instruction mentions "raw text", "text" or "wording",
except in `metadata`, `notes` and `unclassified`, where it is the item's content. Otherwise
the backend drops that operation. A value edit therefore leaves the original callout as read.

An unknown `item_id` or field, an unreadable value or a proposal that doesn't validate
becomes `clarification_needed` with a specific question, and the raw model output is logged
(`raw_output`).

## Knowledge base
- Qdrant collection `QDRANT_COLLECTION` (`drawings`), cosine, 768 dimensions.
- Each point's payload has its drawing owner's `owner_id`; `search()` requires one and returns
  only that owner's points.
- Point id = verification id.
- Embedding: `gemini-embedding-2`. Text: `title: {file name} | text: {sections}`; search
  queries use `task: search result | query: {question}`. See `services/verification/serialize.py`.
- Payload: `kind: "verified_drawing"`, `drawing_id`, `verification_id`, `file_name`,
  `file_type`, `verified_at`, `embedding_model`, `embedding_dims`, `verified_json`.
- Changing the embedding model means re-embedding every point: vectors of different models
  can't be compared.
- Qdrant is written before Postgres commits. If the commit itself then failed, the point
  would remain; confirming again overwrites it.

## Frontend (Phase B, interim)
Next.js pages in `frontend/`, calling the API from the browser (CORS: `CORS_ORIGINS`).

| Page | What it does |
|---|---|
| `/upload` | Upload with the limits from `GET /upload-config`, poll until extraction ends, link to verify. Lists your own drawings (`GET /drawings`); a drawing can also be opened by ID. |
| `/drawings/{id}` | The 10 sections as tables, with an editor per item (add, edit, delete) built from the schema; live checks on the items they concern (red = must fix, amber = check); a "must be fixed" list; dangling-reference warnings; the assistant panel; Confirm (disabled while anything blocks). Once confirmed: read-only, with "Edit verified data" (reopen), then "Confirm as version n+1" or "Discard changes"; the version list opens any version read-only. |
| `/verified` | The shelf: every verification with filters (verified, being edited, not yet verified, all) and search by file name. |

- Field order, types, enum options and required fields come from `frontend/lib/api/openapi.json`
  (`lib/fields.ts`), and the TypeScript types from `lib/api/schema.d.ts`, generated by
  `npm run gen:api`. After a backend schema change: `scripts/export_openapi.py`, then `npm run gen:api`.
- The editor sends only the fields that changed. Clearing an optional field sends `null`
  (unset); a required field can't be cleared.
- Bot proposals show before → after per change and highlight the affected rows. Accept sends
  the proposal's operations as a PATCH with `expected_revision = based_on_revision`, so a
  proposal made on an older draft is refused (409 `STALE_REVISION`) instead of applied to the
  wrong item. On `STALE_REVISION` the page loads `details.current` and asks the reviewer to redo
  the change.
- The checks shown are re-run on the current draft by the backend (`checks`), not taken from the
  extraction.

## Setup
- `cd backend && uv sync --extra dev && uv run alembic upgrade head` (migrations `0003`, `0004`).
- New settings: `REQUIRED_FIELDS`, `GEMINI_EMBEDDING_MODEL`, `BOT_TIMEOUT_S`, `CORS_ORIGINS`.
- After changing a route or schema: `uv run python scripts/export_openapi.py`, then
  `cd frontend && npm run gen:api`.
- Frontend: `cd frontend && npm install && npm run dev`, open http://localhost:3000/upload
  (use `localhost`, not `127.0.0.1`: that origin is the one allowed by `CORS_ORIGINS`).

## Tests
`uv run pytest` mocks everything. Two opt-in tests need the docker services:
```
RUN_LIVE_QDRANT=1 RUN_LIVE_POSTGRES=1 LIVE_POSTGRES_PORT=5433 uv run pytest
```
They use a temporary collection and a temporary database and delete both.
