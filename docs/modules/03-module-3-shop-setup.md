# Module 3: Shop setup (what we own, what's free now)

**Status:** Phase 0 (tooling database) and Phase A (catalogue API) done. Phases B–E not started.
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
| Delivered scripts (generate, load, validate, resolver, demo) | `tools/tooling_db/` (unchanged) |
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
- `load --reset` reloads everything and refuses when `DEV-SHARED` holds user data.
  **Never add `--force` on a database the team shares**: it deletes every shop's selections.
- To change catalogue data: edit `tools/tooling_db/generate_seed.py`, regenerate into
  `data/tooling/seed/`, reload. Seed files are kept byte-exact by `.gitattributes`
  (no CRLF conversion on Windows).

## Catalogue API (Phase A, read-only, under /api/v1)
| Method & path | Returns |
|---|---|
| `GET /catalog/tool-categories` | `[{category, label, tool_types: [{tool_type, name, is_insert, is_holder, machine_kind, count_generic, count_vendor}]}]`; empty categories left out |
| `GET /catalog/tools` | `{items, total, page, page_size}`. Filters: `category`, `tool_type`, `origin` (`generic_standard` default \| `vendor` \| `all`), `dc_min`, `dc_max`, `thread` (exact, any case), `iso_group` (tools rated first or good choice), `q` (code, name or vendor ordering code; any case; `%` and `_` taken literally), `shop_code` (for `owned_qty`; default shop if omitted, 404 `SHOP_NOT_FOUND` if unknown), `page` (≥ 1), `page_size` (1–200, default 50). Inactive tools are never listed. |
| `GET /catalog/tools/{tool_code}` | every column + `tool_type_name`, `category`, `is_insert`, `is_holder`, `machine_kind`, `suitability`, `operations`, `compatible_partners` (same `insert_interface`, generic first, max 50), `source`; 404 `TOOL_NOT_FOUND` |
| `GET /catalog/machine-types` | machine types with their operations |
| `GET /catalog/machines?machine_type=` | machines (unknown type: empty list) |
| `GET /catalog/starter-kits` · `/{kit_code}` | kits with counts; one kit with its tools and machines; 404 `KIT_NOT_FOUND` |

Code: `app/api/v1/catalog.py` → `app/services/shop/catalog.py`, queries on the Core
descriptions in `app/db/tooling_tables.py`. Sessions come from the dependency
`get_tooling_sessions` (`app/services/shop/common.py`), which tests override.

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

## Tests
`tests/integration/test_tooling_tables.py`: every Core description matches the real table
(column names in order, primary keys). `tests/integration/test_catalog_endpoints.py`: every
catalogue endpoint, filters, pagination, errors, acceptance criterion 2.
`tests/integration/test_tooling_db.py`: seed counts (5,413 tools, 9 machines, 2 shops,
1 kit, `DEV-SHARED` default and empty), `validate_db.py` exits 0, `demo_scenarios.py --check`
24/24, and autogenerate proposes no tooling-table drops.
