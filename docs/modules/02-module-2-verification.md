# Module 2: Verification (human in the loop)

**Status:** Phase A (backend) and Phase B (interim frontend) built.
**Branch:** `feature/m2-verification`

## Flow
```
drawing 'extracted' ──► GET verification (draft = copy of extractions.raw_json)
        │                    ▲
        │   PATCH (JSON Patch) ── manual edits and accepted assistant proposals
        │                    │
        │   POST assistant ──► answer, perhaps a proposal; nothing written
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
| `POST /drawings/{id}/verification/assistant` `{message, revision, history}` | 200 `{status, reply, note, looked_up, facts, short, code_lines, proposal}` | + 409 `STALE_REVISION`, 422 `VALIDATION_ERROR` |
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
called first). The assistant never creates or changes anything.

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

## Drawing assistant
One assistant for this page and the Part model page: `backend/app/services/drawing_assistant/`,
on the shared core `backend/app/services/assistant/` (at most 3 model calls a message and 4
lookups a call). The process plan chat is separate. It replaced the LangGraph verification bot
(`POST .../verification/bot`) in Dec 2026.

- **Lookups** read the data on screen (`verification.py`, `part_model.py`); the model states
  only what they returned. A model that cannot be reached gives a `status`, not an error.
- **Checks** (`checks.py`): every number and id in a reply must come from that message's
  lookups, a number must belong to the item it is put on, and no change may be worded as made.
  A reply that fails is not shown; the looked-up facts are. Signs, units and statements without
  a number or id are **not** checked.
- **Proposals** (`propose.py`, `part_model.py`) name targets by section, item id and field;
  `convert.py` turns them into JSON Patch. Nothing is saved until the user presses Accept.
  `raw_text` is changed only if the message mentions "raw text", "text" or "wording", except in
  `metadata`, `notes` and `unclassified`, where it is the item's content.
- **Prompts:** `prompt.md` plus `prompt_verification.md` or `prompt_part_model.md`. Bump
  `PROMPT_VERSION` in `assistant.py` when one changes. Terms explained: `terms.py`.
- **On the Part model page** a proposal also carries the version, so it cannot land on a newer
  one. A wrong drawing value is fixed on the Verify page, confirmed, and the part model
  generated again; when a reply sends the user that way, code adds what was done by hand and
  would be lost.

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
| `/upload?project=` | Upload into that project with the limits from `GET /upload-config`, poll until extraction ends, link to verify. |
| `/drawings/{id}` | The 10 sections as tables, with an editor per item (add, edit, delete) built from the schema; live checks on the items they concern (red = must fix, amber = check); a "must be fixed" list; dangling-reference warnings; the assistant panel; Confirm (disabled while anything blocks). Once confirmed: read-only, with "Edit verified data" (reopen), then "Confirm as version n+1" or "Discard changes"; the version list opens any version read-only. |
| `/verified` | The shelf: every verification with filters (verified, being edited, not yet verified, all) and search by file name. |

- Field order, types, enum options and required fields come from `frontend/lib/api/openapi.json`
  (`lib/fields.ts`), and the TypeScript types from `lib/api/schema.d.ts`, generated by
  `npm run gen:api`. After a backend schema change: `scripts/export_openapi.py`, then `npm run gen:api`.
- The editor sends only the fields that changed. Clearing an optional field sends `null`
  (unset); a required field can't be cleared.
- Assistant proposals show the old and new value of each change and highlight the affected
  rows. Accept sends the proposal's operations as a PATCH with `expected_revision =
  based_on_revision`, so a proposal made on an older draft is refused (409 `STALE_REVISION`)
  instead of applied to the wrong item.
- The checks shown are re-run on the current draft by the backend (`checks`), not taken from the
  extraction.

## Setup
- `cd backend && uv sync --extra dev && uv run alembic upgrade head` (migrations `0003`, `0004`).
- New settings: `REQUIRED_FIELDS`, `GEMINI_EMBEDDING_MODEL`, `CORS_ORIGINS`.
- After changing a route or schema: `uv run python scripts/export_openapi.py`, then
  `cd frontend && npm run gen:api`.
- Frontend: `cd frontend && npm install && npm run dev`, open http://localhost:3000, create a project and upload into it
  (use `localhost`, not `127.0.0.1`: that origin is the one allowed by `CORS_ORIGINS`).

## Tests
`uv run pytest` mocks everything. Two opt-in tests need the docker services:
```
RUN_LIVE_QDRANT=1 RUN_LIVE_POSTGRES=1 LIVE_POSTGRES_PORT=5433 uv run pytest
```
They use a temporary collection and a temporary database and delete both.
