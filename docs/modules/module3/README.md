# C2P — Module 3 Tooling Reference Database

This is the knowledge base Module 3 (CNC tool selection) runs on, and Module 4 (process planning) reuses.
It answers three questions for every verified drawing feature:

1. **What operations does this feature need?** (an H7 hole needs a spot drill, a drill and a reamer)
2. **Which tool does each operation need, for this material?** (Ø9.8 drill, then a Ø10 H7 reamer, suitable for ISO P steel)
3. **Does the shop have it?** It's either `available`, `purchase_required`, a `catalog_gap`, or the operation itself has to be outsourced.

Think of it as three layers stacked on top of each other:

```
 ┌──────────────────────────────────────────────────────────────┐
 │  SHOP        shop_tool_inventory, shop_machines (owned + free│  "what this shop owns and  (Module 3; free
 │              now), starter kits, inventory_events            │   what is free right now"   counts change daily)
 ├──────────────────────────────────────────────────────────────┤
 │  KNOWLEDGE   feature_types → feature_operation_rules →       │  "how a process engineer   (changes rarely,
 │              rule_operations → operation_tool_types,         │   thinks"                   reviewed by humans)
 │              process_capability, cutting_data                │
 ├──────────────────────────────────────────────────────────────┤
 │  CATALOGUE   materials (+aliases), tools, tool_types,        │  "what exists in the       (changes when you
 │              suitability, threads, fastener holes, ISO 13399 │   world"                    add vendors/standards)
 └──────────────────────────────────────────────────────────────┘
```

Everything is traceable. Every row has a `source_id` pointing to `data_sources`, so C2P can explain *why* it picked a tool (the PRD's "explainable" requirement).

## What's inside (counts from the current seed)

| Area | Rows | Notes |
|---|---|---|
| Materials | 54 grades, 401 aliases | Indian (IS / BS970 "EN" numbers), EN, AISI, JIS, UNS names → ISO 513 group + VDI 3323 sub-group |
| Tools | 5,413 total: 641 generic (standards-based), 4,772 Sandvik Coromant | 46 tool types: drills, taps, reamers, end mills, inserts, holders and more |
| Tool ↔ material suitability | ~19,600 | first choice / good choice / not recommended per ISO group |
| Feature → operation rules | 21 feature types, 63 rules, 147 steps | deterministic, first matching rule wins |
| Process capability | 28 operations | IT grade and Ra each operation can hold |
| Cutting data | 730 rows, 14 material classes | starting values for Module 4 time estimates |
| Machines | 9 (3 LMW models, 1 typical VMC, 5 generic profiles covering every machine type) | user can also add their own (`origin = 'user_entered'`) |
| Shops (Module 3) | `DEV-SHARED` (empty, the shared default everyone uses) + `DEMO-BLR-01` (sample, used by tests) | owned count + free-now count per tool and machine |
| Starter kit | `TYPICAL-JOB-SHOP`: 214 tools + 4 machines | one-click setup; every insert in it has a holder and vice versa |

## Quick start

```bash
pip install "psycopg[binary]"

# 1. create tables + load data (fresh database)
python scripts/load_seed.py --dsn "postgresql://user:pass@localhost:5432/c2p" --schema-file schema/001_tooling_reference.sql

#    ...or, if Alembic already created the tables:
python scripts/load_seed.py --dsn "..." --reset

# 2. check the data makes sense (all ERROR checks must pass)
python scripts/validate_db.py --dsn "..."

# 3. see Module 3 logic working end to end (24 realistic features)
python scripts/demo_scenarios.py --dsn "..." --check
python scripts/resolve_feature.py --dsn "..." --material "EN8" \
    --feature '{"type":"HOLE","diameter":10,"depth":20,"through":true,"it_grade":7}'
```

Sample output is in `docs/example_resolver_output.txt`.

## How Module 3 should use it (the flow)

```
verified_json (Module 2)
   │
   ├─ material text  ──► material_aliases ──► materials (iso_group P/M/K/N/S/H, vdi_group)
   │                      (hardness ≥ 45 HRC on the drawing ⇒ treat as ISO H)
   │
   └─ features[]  (HOLE Ø10 H7, THREADED_HOLE M8 blind, OD_CYLINDER Ø40 h6 ...)
         │
         ▼
   feature_operation_rules  (ordered by priority; first rule whose conditions hold)
         │
         ▼
   rule_operations  (SPOT_DRILL → DRILL size REAM_PREDRILL → REAM size D)
         │  size_rule turns the feature into a tool size (9.8 mm, tap drill 6.8 mm ...)
         ▼
   tools  filtered by tool_type, size, suitability for the ISO group (never 'not_recommended')
         │  inserts must have a holder with the same insert_interface (and vice versa)
         ▼
   shop_tool_inventory + shop_machines
         │
         ▼
   status per step:  available | purchase_required | catalog_gap | outsource_operation | manual_review
```

`scripts/resolve_feature.py` is a ~250-line **reference implementation** of exactly this flow. It isn't the production service. Use it as the spec and the test oracle when you prompt your coding assistant for the real Module 3 service.

### Status vocabulary (maps to the PRD)

| Status | Meaning | PRD wording |
|---|---|---|
| `available` | a suitable tool (and its holder / insert partner) is in stock | "available" |
| `purchase_required` | a suitable tool exists in the catalogue, the shop doesn't have it | "outsource" (buy the tool) |
| `catalog_gap` | nothing in the catalogue can do it, so the catalogue needs a new entry | the spec's "catalog gap ≠ sourcing gap" |
| `outsource_operation` | the operation itself isn't done in-house (grinding, honing, gun drilling), or no shop machine can do it | "outsource" (the job) |
| `manual_review` | no rule matched, so a person decides | — |

## Folder structure

```
schema/001_tooling_reference.sql        all tables, constraints, comments (PostgreSQL 14+)
schema/alembic_m3_tooling_reference.py  Alembic wrapper for the project's migration rule
seed/NN_<table>.csv                     the data, numbered in foreign-key load order
seed/_summary.json                      row counts + generator diagnostics
scripts/generate_seed.py                rebuilds every CSV (deterministic, reviewable in git diffs)
scripts/extract_sandvik.py              PDF → raw JSONL extractor for the Sandvik catalogue
scripts/load_seed.py                    COPY loader
scripts/validate_db.py                  logic checks (beyond what FKs enforce)
scripts/resolve_feature.py              reference Module 3 matcher
scripts/demo_scenarios.py               24 scenarios, doubles as regression test (--check)
reference/                              raw Sandvik extraction (gzipped) + ISO 13399 glossary text
docs/DATA_DICTIONARY.md                 table-by-table explanation
docs/SOURCES_AND_CONFIDENCE.md          where every number came from, and how much to trust it
docs/example_resolver_output.txt        what the demo prints
```

## How to extend it

Edit `scripts/generate_seed.py`, rerun it, reload. Don't hand-edit the CSVs, because the generator would overwrite them.

| You want to… | Edit in `generate_seed.py` |
|---|---|
| add a material grade or a shop-floor name for one | `MATERIALS` list (last field = extra aliases) |
| add generic tools / sizes | the `add_tool(...)` loops in section D |
| add another vendor catalogue | write an extractor like `extract_sandvik.py`, reuse the vendor block (section D2) |
| change process logic | `rule(...)` calls in section E (priority = order tried) |
| tune speeds / feeds | the dictionaries in section F |
| model a real shop | section G: `SHM` (machines) and `inv(...)` (stock). In production this comes from the UI, not the generator |

The shop tables are **user data**, maintained through Module 3 ("set up your shop"):

- **Step 1, owned:** `shop_tool_inventory.qty_owned` and `shop_machines.qty_owned`. Set once, changed rarely.
- **Step 2, free now:** `qty_available` (≤ owned, enforced by the database), with an optional `unavailable_reason` and `availability_updated_at/_by`.
- **`inventory_events`**: an append-only log of every change, so everyone sharing `DEV-SHARED` can see who changed what.
- **`shop_inventory_warnings`** (a view): "insert without holder", "holder without insert", "lathe tool but no lathe".
- **`tool_requests`**: reserved for the future "my tool isn't in the catalogue" ticket and AI lookup. Nothing writes to it yet.

The seed leaves `DEV-SHARED` empty. The user fills it with the UI or by applying the starter kit.

## Decisions taken for you (change them if the team disagrees)

1. **Text primary keys for reference data** (`tool_code`, `material_code`), UUID only for shop data. Seeds stay readable, and an AI assistant can refer to `DRL-HM-5XD-06.80` without UUID lookups.
2. **One `tools` table for every tool type**: typed columns for anything used in matching (DC, LU, pitch, interface…) plus a `params` JSONB holding all other ISO 13399 values as published.
3. **ISO 13399 symbols as column names** (`dc_mm`, `lu_mm`, `apmx_mm`, `dcon_mm`…), so any future vendor data maps in directly.
4. **VDI 3323 groups** (1–41) under the six ISO letters. Tool makers use them for cutting data, and they separate "EN8 annealed" from "EN19 hardened & tempered".
5. **No tolerance on a feature ⇒ IT 12** (general tolerance ISO 2768-m).
6. **Common Indian names default to their usual supply condition**: "EN19" and "4140" resolve to the hardened-and-tempered (T) version, while "EN19 ANNEALED" gets the annealed one.
7. **Insert ↔ holder matching by `insert_interface`** (e.g. `C-N-12` = 80° rhombic, negative, 12 mm). It's simple and covers ISO 1832/5608 tooling. Vendor-specific systems get their own keys (`SV-MS20-10`).

## Known limitations

- **Cutting data are starting values, not guarantees.** 220 rows are cross-checked against published Iscar / Haas tables. The other 510 are engineering estimates derived from them. They're good enough for Module 4 time *estimates*, not for running a machine blind.
- **18 material equivalents are marked `needs_verification`**, mostly Indian IS designations for EN19/EN24/EN31/EN353 and the IS 733 aluminium numbers. Check them against BIS documents before the competition demo.
- **335 generic tools have `dimension_basis = 'nominal_rule'`**: their lengths come from rules such as "5xD drill ⇒ LU = 5 × D", not from a standard table. The diameters are exact, and the lengths are close enough for "can this tool reach the bottom of the hole?".
- **Sandvik's "Latest cutting tools" is a highlights catalogue.** It has no reamers, centre drills or countersinks; the generic layer fills those. About 60 of 4,772 vendor rows came from garbled table cells and are missing a size or an ISO rating. `validate_db.py` lists them.
- **Vendor inserts aren't linked to generic holders** (Sandvik uses its own seat systems). Their `generic_equivalent` column links them to the nearest generic insert instead.
- **Rules cover the common 80 %**: 21 feature types. Cross holes, angled holes, 5-axis undercuts, knurling, splines and gears end in `manual_review`.
- **Machine checks are basic**: the operation type, plus shank size and boring-bar size on lathes. Spindle power, travel limits and part size against the machine aren't checked yet (the columns exist).
