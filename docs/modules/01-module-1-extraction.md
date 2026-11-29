# Module 1: Upload & Data Extraction

Design decisions, priority table and checks: [EXTRACTION_DESIGN.md](EXTRACTION_DESIGN.md).
Output schema: [extraction_schema.json](extraction_schema.json). Gemini prompt: [extraction_system_prompt.md](extraction_system_prompt.md).

## Changes from the original Module 1 spec
- The output has 11 top-level keys: `features`, `unclassified` and `p1_check` were added. Heat treatment is part of `material`, and `metadata` now means title-block details only.
- `.dwt` goes through the ODA converter like `.dwg`, because a DWT file uses the binary DWG format and ezdxf can't read it.
- `.jpg` and `.stp` are accepted as other spellings of `.jpeg` and `.step`.
- STEP files are read with `cadquery-ocp-novtk` instead of `pythonocc-core`, which is only available through conda.

## Flow
```
POST /api/v1/drawings ──► GridFS (raw file) + drawings row (status=uploaded) ──► 202
        │
        └─ background task: route by type
             jpeg/png/pdf ─────────────────────────────► Gemini (vision)
             dxf ─────────────── ezdxf summary (JSON) ─► Gemini (text)
             dwg/dwt ─ ODA ─► dxf ─ ezdxf summary ─────► Gemini (text)
             step ────────── OpenCascade summary ──────► Gemini (text)
           ─► validate against schema ─► code checks ─► extractions row ─► status=extracted
           any error ─► status=failed + error_code (file kept)
```

## API
| Method & path | Success | Errors |
|---|---|---|
| `POST /api/v1/drawings` (multipart `file`) | 202 + drawing | 400 `UNSUPPORTED_FILE_TYPE`, 400 `EMPTY_FILE`, 413 `FILE_TOO_LARGE`, 422 `VALIDATION_ERROR` |
| `GET /api/v1/drawings/{id}` | 200 + drawing | 404 `DRAWING_NOT_FOUND` |
| `GET /api/v1/drawings/{id}/extraction` | 200 (only when an extraction exists) | 404 `DRAWING_NOT_FOUND`, 409 `EXTRACTION_NOT_READY` `{status}`, 409 `EXTRACTION_FAILED` `{status, error_code, error_detail}` |

Failure `error_code` values: `DWG_CONVERSION_FAILED`, `CAD_PARSE_FAILED`, `EXTRACTION_FAILED`, `INTERRUPTED`.

## Stuck uploads
A background job doesn't survive a server restart. These rules keep a drawing from staying `uploaded` forever:
- An extraction times out after 8 minutes.
- On startup, drawings that have been `uploaded` for more than 10 minutes are marked `failed` / `INTERRUPTED`.
- The GET endpoints apply the same 10-minute rule. This covers a restart that happens less than 10 minutes after an upload.
- A result that arrives after a drawing was marked `INTERRUPTED` is discarded. The status only changes while the drawing is still `uploaded`.

## Code layout (backend/app)
- `api/v1/drawings.py`: the endpoints
- `schemas/extraction.py`: Pydantic version of the output schema, sent to Gemini as `response_schema`. A test checks it still matches the JSON file.
- `services/extraction/`
  - `service.py`: the pipeline
  - `gemini_extractor.py`: the Gemini call
  - `checks.py`: the 13 checks
  - `file_types.py`: routing by file type
  - `parsers/`: dxf, dwg, step
  - `prompts/system_prompt.md`: loaded at runtime. A test checks it matches the copy in docs.
- `services/drawing_repository.py`: Postgres access
- `services/storage.py`: GridFS access
- `core/errors.py`: the error format
- `core/timeutils.py`: IST timestamps
- Migration: `alembic/versions/0002_upload_and_extraction.py`

## Setup
- `cd backend && pip install -e ".[dev]"`, then `alembic upgrade head`.
- For `.dwg`/`.dwt`: install the ODA File Converter (free, from opendesign.com) and set `ODA_CONVERTER_PATH` in `.env`. Without it, those uploads fail with `DWG_CONVERSION_FAILED`; the server does not crash.
- Tests: `pytest`. Gemini, Postgres, GridFS and the ODA converter are all mocked. The DXF and STEP parsers run for real.

## Not done in Module 1
- Re-checking the flagged categories with an extra Gemini call. The checks only record flags for now.
- A frontend upload page.
