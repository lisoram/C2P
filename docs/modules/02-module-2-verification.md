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
POST confirm ──► gate ──► embed + Qdrant upsert ──► commit: 'confirmed', drawing 'verified'
```
`extractions.raw_json` is never modified.

## API (under /api/v1)
| Method & path | Success | Errors |
|---|---|---|
| `GET /drawings/{id}/verification` | 200 state | 404 `DRAWING_NOT_FOUND`, 409 `DRAWING_NOT_EXTRACTED` |
| `PATCH /drawings/{id}/verification` `{expected_revision, operations}` | 200 state | + 409 `STALE_REVISION` (`details.current`), 409 `VERIFICATION_ALREADY_CONFIRMED`, 422 `INVALID_PATCH` / `SCHEMA_VALIDATION_FAILED` / `VALIDATION_ERROR` |
| `POST /drawings/{id}/verification/bot` `{instruction, revision}` | 200 `proposed` or `clarification_needed` | + 409 `STALE_REVISION`, 409 `VERIFICATION_ALREADY_CONFIRMED`, 503 `AI_UNAVAILABLE` |
| `POST /drawings/{id}/verification/confirm` `{expected_revision?}` | 200 state (idempotent) | + 409 `MISSING_REQUIRED_FIELDS` (`details.missing_fields`), 409 `STALE_REVISION`, 503 `KNOWLEDGE_BASE_UNAVAILABLE` |
| `GET /upload-config` | 200 `{max_upload_mb, accepted_extensions}` | |

The state is: `verification_id, drawing_id, extraction_id, status, revision, verified_json,
missing_fields, can_confirm, warnings, verified_by, verified_at, created_at, updated_at`.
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

## Gate
`REQUIRED_FIELDS` (default `dimensions,material`). A section needs a non-empty list, except:
`material` needs a `base_material` item, and dimensions whose current `source` is
`title_block` don't count.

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
| `/upload` | Upload with the limits from `GET /upload-config`, poll until extraction ends, link to verify. Recent uploads are kept in the browser's localStorage (there is no list endpoint); a drawing can also be opened by ID. |
| `/drawings/{id}` | The 10 sections as tables, with an editor per item (add, edit, delete) built from the schema; Module 1 check flags on the items they concern; dangling-reference warnings; missing required fields; the assistant panel; Confirm. Read-only once confirmed. |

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
- The check flags are those of the original extraction; they are not re-run after edits.

## Setup
- `cd backend && uv sync --extra dev && uv run alembic upgrade head` (migration `0003`).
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
