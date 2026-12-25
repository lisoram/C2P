# Module 3: Shop setup (what we own, what's free now)

**Status:** Phase 0 (tooling database), A (catalogue API), B (Step 1: owned), C (Step 2:
free now), D (interim frontend, `/shop`) and E (test hardening) done; one open decision
(concurrent writes, below).
**Branch:** `feature/m3-shop-setup`
**Spec:** [module3/C2P-Module-3-Spec.md](module3/C2P-Module-3-Spec.md). Tooling database
docs: [module3/README.md](module3/README.md), [DATA_DICTIONARY](module3/DATA_DICTIONARY.md),
[SOURCES_AND_CONFIDENCE](module3/SOURCES_AND_CONFIDENCE.md).

## Where things are
| What | Where |
|---|---|
| Schema (32 tables + view `shop_inventory_warnings`) | `backend/app/db/sql/001_tooling_reference.sql` |
| Migration that runs it | `backend/alembic/versions/0005_m3_tooling_reference.py` |
| Seed CSVs (generated, never hand-edited) | `data/tooling/seed/` |
| Raw Sandvik extraction, ISO 13399 glossary | `data/tooling/reference/` |
| Delivered scripts (generate, load, validate, resolver, demo) | `tools/tooling_db/` (unchanged except `generate_seed.py`: data change C1, below) |
| Wrapper that runs them against the database in `.env` | `backend/scripts/tooling_db.py` |

## Setup (once per database)
```
cd backend
uv sync --extra dev                    # adds psycopg[binary], used by the scripts
uv run alembic upgrade head            # migration 0005 creates the tooling tables
uv run python scripts/tooling_db.py load        # load the seed (first time only)
uv run python scripts/tooling_db.py validate    # data checks: exit 0 = OK (WARN lines are known limits)
uv run python scripts/tooling_db.py demo --check  # 24/24 resolver scenarios
```
- The seed is **not** part of the migration. A deployed database (Render / Railway) needs
  `scripts/tooling_db.py load` run once after its first `alembic upgrade head`.
- `load --reset` reloads everything and refuses (unless `--force`) while any non-sample shop
  has tools or machines, or any machine has `origin='user_entered'`.
  **Never add `--force` on a database the team shares**: it deletes every shop's selections.
- To change catalogue data: edit `tools/tooling_db/generate_seed.py`, regenerate into
  `data/tooling/seed/`, reload. Seed files are kept byte-exact by `.gitattributes`
  (no CRLF conversion on Windows).
- **Data change of 23 Dec 2026 (Module 4, C1):** `CHAMFER_EDGE` can be done on a lathe
  (machine kind `both`; tool types chamfer mill 1, `TURN_INSERT_POS` 2, `TURN_INSERT_NEG` 3,
  countersink 4; `CNC_LATHE_2AX` does it; the description names the lathe), made in
  `generate_seed.py` and regenerated (`PYTHONUTF8=1` on Windows); databases loaded before it
  are updated by migration `0009`.

## Catalogue API (Phase A, read-only, under /api/v1)
| Method & path | Returns |
|---|---|
| `GET /catalog/tool-categories` | `[{category, label, tool_types: [{tool_type, name, is_insert, is_holder, machine_kind, count_generic, count_vendor}]}]`; empty categories left out |
| `GET /catalog/tools` | `{items, total, page, page_size}`. Filters: `category`, `tool_type`, `origin` (`generic_standard` default \| `vendor` \| `all`), `dc_min`, `dc_max`, `thread` (exact, any case), `iso_group` (tools rated first or good choice), `q` (code, name or vendor ordering code; any case; `%` and `_` taken literally), `shop_code` (for `owned_qty`; default shop if omitted, 404 `SHOP_NOT_FOUND` if unknown), `page` (≥ 1), `page_size` (1–200, default 50). Inactive tools are never listed. |
| `GET /catalog/tools/{tool_code}` | (codes may contain `/`, e.g. inch taps) every column + `tool_type_name`, `category`, `is_insert`, `is_holder`, `machine_kind`, `suitability`, `operations`, `compatible_partners` (same `insert_interface`, generic first, max 50), `source`; 404 `TOOL_NOT_FOUND` |
| `GET /catalog/machine-types` | machine types with their operations |
| `GET /catalog/machines?machine_type=` | machines (unknown type: empty list) |
| `GET /catalog/starter-kits` · `/{kit_code}` | kits with counts; one kit with its tools and machines; 404 `KIT_NOT_FOUND` |

Code: `app/api/v1/catalog.py` → `app/services/shop/catalog.py`, queries on the Core
descriptions in `app/db/tooling_tables.py`. Sessions come from the dependency
`get_tooling_sessions` (`app/services/shop/common.py`), which tests override.

## Step 1 API: what the shop owns (Phase B, under /api/v1)
| Method & path | Body → result |
|---|---|
| `GET /shops` · `/shops/default` | shops (default first) · the shared `DEV-SHARED` shop |
| `GET /shops/{shop}/summary` | `{tool_types_owned, tools_owned_qty, tools_available_qty, machines_owned, machines_available, warnings_count, last_availability_update: {at, by} \| null}` |
| `GET /shops/{shop}/tools` | `{items, total, page, page_size}`; filters `category`, `tool_type`, `q` (code or name), `only_available`, `page`, `page_size` (1–200) |
| `PUT /shops/{shop}/tools/{tool_code}` | `{qty_owned, location?, note?, updated_by?}` → the row + `clamped`. Adds the tool if new. `location`/`note` left out = unchanged, `null` = cleared. Codes may contain `/` |
| `DELETE /shops/{shop}/tools/{tool_code}?updated_by=` | 204; 404 `NOT_OWNED` |
| `POST /shops/{shop}/tools/bulk` | `{items: [{tool_code, qty_owned}], updated_by?}` (1–1000 items) → `{added, updated}` |
| `POST /shops/{shop}/apply-kit` | `{kit_code, updated_by?}` → `{tools_added, tools_updated, machines_added, machines_updated}` |
| `GET /shops/{shop}/machines` | owned machines with type, kind, origin |
| `PUT` / `DELETE /shops/{shop}/machines/{machine_code}` | `{qty_owned, note?, updated_by?}`, same rules as tools |
| `POST /shops/{shop}/machines/custom` | `{machine_type, make?, model, specs, qty_owned, updated_by?}` → 201; creates `machines` row `USR-<MODEL-SLUG>-<6 hex>`, `origin='user_entered'`, `source_id='USER-ENTERED'`, then owns it. `specs` = the optional `machines` columns, unknown keys rejected |
| `GET /shops/{shop}/warnings` | the view `shop_inventory_warnings` |
| `GET /shops/{shop}/events?limit=` | change log, newest first, `limit` 1–200 (default 50) |

Errors: 404 `SHOP_NOT_FOUND`, `TOOL_NOT_FOUND`, `MACHINE_NOT_FOUND`, `KIT_NOT_FOUND`,
`NOT_OWNED`; 422 `INVALID_QTY`, `UNKNOWN_CODES`, `DUPLICATE_CODES`, `UNKNOWN_MACHINE_TYPE`
(`details.allowed` lists the types), `VALIDATION_ERROR` (bad body, unknown fields).

Rules (`app/services/shop/rules.py` pure functions, applied in `app/services/shop/inventory.py`):
- R1 new item: free = owned. R2 owned +N: free +N. R3 owned below free: free = owned,
  `clamped: true`. R4 owned 1–9999 (0 is a DELETE). R6 free = owned → no reason; lower with
  no reason → `other`.
- R7 `availability_updated_at/_by` change only when the free count or reason changes
  (a note-only edit doesn't touch them). New rows get the writer and time.
- R8 kits: owned = max(existing, kit qty), decided under the row lock; a second apply changes
  nothing and logs nothing.
- R9 bulk: every item is checked before anything is written; `details` lists all
  `unknown_codes`, `invalid_qty` and `duplicate_codes`. The code is `UNKNOWN_CODES` if any code
  is unknown, else `INVALID_QTY`, else `DUPLICATE_CODES`.
- R10 every write and its `inventory_events` rows commit in one transaction. Changed rows are
  locked (`SELECT … FOR UPDATE`), new ones use `INSERT … ON CONFLICT DO NOTHING`, so two people
  on `DEV-SHARED` can't break free ≤ owned; otherwise the last write wins.
- R11 `updated_by` 1–50 characters (trimmed), `anonymous` when left out. R12 IST timestamps.

Event payloads: `added` new = `{qty_owned, qty_available, location?, note?}` (+ `custom, model`
for custom machines); `removed` old = the row's counts and text fields; `qty_owned_changed`
old/new = counts, reason and changed text fields (+ `clamped`); `kit_applied` = like added or
changed, + `kit_code`. A PUT that changes nothing writes nothing.

## Step 2 API: what's free now (Phase C, under /api/v1)
| Method & path | Body → result |
|---|---|
| `PATCH /shops/{shop}/availability` | `{tools: [{tool_code, qty_available, unavailable_reason?}], machines: [{machine_code, qty_available, unavailable_reason?}], updated_by?}` (at least one item) → `{tools_changed, machines_changed, updated_at}` |
| `POST /shops/{shop}/availability/reset` | `{updated_by?}` or no body → same result; free = owned and no reason on every row that differs ("mark everything free") |

- Reasons: tools `in_use`, `worn`, `regrind`, `lost`, `other`; machines `running_job`,
  `maintenance`, `breakdown`, `other`. Anything else (or a machine reason on a tool) is a
  `VALIDATION_ERROR`.
- All-or-nothing (R9): every requested row is locked and checked first. Errors list every bad
  row in `details: {not_owned: [{item_kind, code}], out_of_range: [{item_kind, code,
  qty_available, qty_owned}]}`; the code is `NOT_OWNED` (404) if any item isn't owned
  (unknown codes included), else `QTY_AVAILABLE_OUT_OF_RANGE` (422). The same item twice is
  `DUPLICATE_CODES`.
- R6 per request row: free = owned → reason dropped; lower and no reason → `other` (a reason
  set earlier is not carried over; the editor sends it each time).
- R7: only rows whose free count or reason changes are written, stamped and logged
  (`availability_changed`, old/new `{qty_owned, qty_available, unavailable_reason}`).
  `*_changed` counts those rows; `updated_at` is the save time, `null` when nothing changed.

## Interim frontend (Phase D): `/shop`
Disposable, like Module 2's: delete `frontend/app/shop/`, `frontend/components/shop/`,
`frontend/lib/api/shop.ts` and the nav link in `app/layout.tsx`, and nothing else breaks.

```
npm run dev   (frontend)  →  http://localhost:3000/shop   ("Shop setup" in the nav)
```
- **Your name**: asked once (`NamePrompt`), kept in `localStorage` (`c2p.userName`), sent as
  `updated_by` on every write. "Continue without a name" sends `anonymous`. Change it from
  the "Editing as …" pill.
- **Header**: shop name, `LastUpdated` ("Availability last updated 9 Dec, 10:30 pm by Prags",
  IST), five counts from `/summary`, `WarningsBanner` (each tool opens its detail panel).
- **1 · What we own**: "Apply starter kit" (confirm dialog, then what changed); **Tools**:
  "+ Add tools from the catalogue" opens `CatalogueBrowser` (category tree, search, Ø from/to,
  thread, ISO material group, "Show Sandvik products", 25 per page, qty box + Add; Add on an
  owned row buys more), then the owned list (search, category, owned qty commits on Enter or
  leaving the box, Remove with confirm; a clamped write says the free count was lowered);
  **Machines**: owned machines, "Add a machine" from the catalogue list, "My machine isn't in
  the list" → `CustomMachineForm` (type, make, model, qty, key specs for milling / turning).
- **2 · What's free now** (`AvailabilityEditor`): every owned machine and tool with a
  "free X of Y" stepper and a reason when X < Y (empty = `other`). Edits stay on screen
  (highlighted) until **Save changes (n)**, one PATCH; on an error nothing is saved and every
  bad row is listed. **Discard**, **Mark everything free** (confirm), search, "only items not
  fully free".
- **Tool detail panel** (`ToolDetailPanel`, extra to the spec): dimensions, ISO 513 ratings,
  operations, and the holders (for an insert) or inserts (for a holder) that fit, each with
  "+ Add 1". This is where a warning like "insert with no holder" gets fixed.
- All calls are in `lib/api/shop.ts` (its own small fetch helper: `DELETE` answers 204 with no
  body); types come from `lib/api/schema.d.ts`. No rules in the UI: clamping, ranges and
  reasons come from the backend's answers.

## Decisions (9 Dec 2026)
- Migration id `0005` (continues the project's numbering), file `0005_m3_tooling_reference.py`.
- The tooling tables are not SQLAlchemy models (the SQL file is the source of truth).
  `app/db/tooling.py` lists them from the SQL file, and `alembic/env.py` uses its
  `include_object` so `alembic revision --autogenerate` never proposes dropping them.
- Tests run against a real Postgres: the session fixture `tooling_db` (`tests/conftest.py`)
  creates a temporary database, migrates and seeds it once per run, and drops it. It uses
  `LIVE_POSTGRES_PORT`, else `POSTGRES_PORT` from `backend/.env`; without a reachable Postgres
  the Module 3 tests are skipped with the reason.

- The page envelope of `GET /catalog/tools` is `{items, total, page, page_size}` (the spec gives
  only the item shape).
- `q` also searches `vendor_ordering_code`, so Sandvik tools are found by the code on the box.
- `iso_group` keeps tools rated `first_choice` or `good_choice` for that group.
- Phase B: a note/location-only edit is logged as `qty_owned_changed` (the event table allows
  no other fitting action); duplicate codes in one bulk request are rejected
  (`DUPLICATE_CODES`); `DELETE` returns 204 with no body (the OpenAPI test accepts 204 without
  content); custom machines answer 201.
- Phase D: `main.py` (Module 0) changed twice, both agreed: CORS now allows `PUT` and `DELETE`
  (the browser blocked the shop's writes), and the 422 handler sends a validator's
  `ValueError` as its message instead of failing to serialise it (it answered 500).
  Tests: `tests/unit/test_validation_handler.py`, the CORS preflight test in
  `test_shop_endpoints.py`.

## Concurrent writes
Writes lock the rows they change (`SELECT … FOR UPDATE`), so when one writer finishes first the
other works on the new state and answers cleanly (tested: free checked against an owned count
just lowered, a tool just removed, clamping against a free count just changed, two writers
adding the same tool).

Phase E found that bulk adds locked in Python sort order while kits, availability and reset
locked in database order (`en_US.utf8`); 14 pairs of kit codes sort differently (e.g.
`TH-PCLNL2525M12` / `THB-SNR0016Q11`), so two writers could deadlock and the API answered a
plain-text 500. Fixed in three parts (agreed):
1. **One lock order.** Every locking query orders by `lock_order(column)` (`COLLATE "C"`,
   byte order, `app/services/shop/common.py`), which equals Python's `sorted()` on strings;
   tools are always locked before machines.
2. **Conflicts → 409.** `write_transaction()` wraps every Module 3 write; Postgres deadlock,
   serialization and lock-timeout errors (`40P01`, `40001`, `55P03`) become
   `409 CONCURRENT_UPDATE` — "Someone changed the same items at the same moment. Nothing was
   saved - please try again." The transaction is rolled back; there is no automatic retry.
   Scoped to Module 3, whose writes are database-only, so "nothing was saved" is true.
3. **Catch-all 500.** `main.py` turns any unhandled exception into `500 INTERNAL_ERROR` in the
   envelope with only the request ID in `details`; the exception and stack trace go to the log
   with that request ID, never into the response. The handler sets `X-Request-Id` and the CORS
   header itself (it runs outside those middlewares).

Tests: `test_shop_concurrency.py` (forced deadlock → 409 envelope; every tool code's byte order
equals Python order; bulk, availability, reset and kit each lock in byte order, checked with
a probe transaction; kit and bulk on the same rows both succeed),
`test_shop_rules_db.py` (R10 failures answer the 500 envelope with no exception text),
`tests/unit/test_internal_error_handler.py`.

## Tests
`tests/integration/test_tooling_tables.py`: every Core description matches the real table
(column names in order, primary keys). `tests/integration/test_catalog_endpoints.py`: every
catalogue endpoint, filters, pagination, errors, acceptance criterion 2.
`tests/unit/test_shop_rules.py`: R1–R8. `tests/integration/test_shop_endpoints.py`:
every Step 1 endpoint on a fresh temporary shop per test, R7/R9/R10/R11, acceptance criteria
3, 4, 6 (kit: 214 tools + 4 machines, zero warnings, second apply changes nothing) and 7
(insert alone → `insert_without_holder` + `no_machine_for_tool`; holder + lathe clear both).
`tests/integration/test_shop_availability.py`: Step 2, acceptance criteria 4 (clamping after
marking items busy), 5 (one bad row: nothing written, every bad row listed) and 8 (every kind of
write is in `/events` with `changed_by` and an IST time). Shared fixtures `db` and `shop` are in
`tests/integration/conftest.py`, helpers in `tests/integration/shop_helpers.py`.
`tests/integration/test_shop_rules_db.py`: R9–R12 on the test database (R10 rollbacks forced
with a temporary trigger that fails half-way through a kit, an availability save, a delete).
`tests/integration/test_shop_concurrency.py`: two writers at once, deterministic (a second
transaction holds the lock; the test waits until Postgres shows the API request blocked).
`tests/integration/test_module3_audit.py` (ordered last): criterion 9 over the whole run —
all 23 endpoints called, every 4xx in the envelope, every endpoint that can fail has an error
case. `tests/integration/test_tooling_db.py` also checks `tool_requests` (as the SQL defines
it, empty, unused by app code) and that `load --reset` refuses while user data exists (a shop
with tools, a shop with machines only, a user-entered machine).
`tests/integration/test_tooling_db.py`: seed counts (5,413 tools, 9 machines, 2 shops,
1 kit, `DEV-SHARED` default and empty), `validate_db.py` exits 0, `demo_scenarios.py --check`
24/24, and autogenerate proposes no tooling-table drops.
