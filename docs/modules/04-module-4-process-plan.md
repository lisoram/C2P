# Module 4 — Process Plan (build notes)

Spec: `C2P-Module-4-Process-Plan-Spec.md`. Reads only confirmed part models (Module 2.5)
and the tooling database (Module 3). Module 1, 2, 2.5 and 3 code is not changed.

Branch `feature/m4-process-plan`, from `dev` after Module 2.5 was merged (`9b52f00`).

## Open items
- **Hardness is missing from the part model**, so hardened parts may be planned as soft. The
  tooling rules for hardened material (`THR-010` thread milling, `OD-018` CBN hard turning)
  only fire when the material itself is ISO H. Two of the 24 Module 3 reference scenarios
  (EN24 at 50 HRC, EN31 at 60 HRC) therefore pick `THR-050` / `OD-020`; a test records it.
  Fixing it needs a hardness field in Module 2.5.
- **Lathe chamfers would create a milling setup (Phase C).** Features that can be milled or
  turned (`HOLE`, `THREADED_HOLE`, `CHAMFER_EDGE`, ...) only have milling operations in the
  rules (`CH-010` → `CHAMFER_EDGE` with a chamfer mill, machine kind `milling`). A chamfer on
  a turned part (the bush) would need a milling setup.
- **Status words differ from Module 3 (before Phase B).** The spec has `ready / waiting /
  outsource`; Module 3's reference resolver has `available / purchase_required / catalog_gap /
  outsource_operation / manual_review`, and its `purchase_required` covers both "not owned"
  and "owned but busy".
- **Whether to warn when no owned machine can do an operation (before Phase B)**, spec §7. The
  Module 3 reference resolver turns such a step into `outsource_operation`.

## Later items
- **Say which part-model version the plan uses (screen, Phase E).** When a drawing has a
  draft newer than its confirmed part model, the plan uses the older confirmed version
  (Phase A decision). The screen must say so (e.g. "Planned from part model v2 (confirmed);
  v3 is a draft and is not used").

## Phase A — features to operations (built)

A service that takes a confirmed part model and returns, for every feature, the tooling rule
it matched and that rule's operations. Rules only; no AI call; no tool matching, sizing,
setups, editing, endpoint or UI.

### Files
- `backend/app/schemas/process_plan.py`: `OperationsResult`, `FeatureOperations`,
  `PlannedOperation`, `RuleInputs`, `ThreadInputs`.
- `backend/app/services/process_plan/rulebook.py`: the rule book (rules, steps, operation
  types, metric threads, indexed) and how a rule is chosen.
- `backend/app/services/process_plan/inputs.py`: the values the conditions read from a feature
  (diameter, depth ratio, IT grade, Ra, thread, ...).
- `backend/app/services/process_plan/operations.py`: feature → operations; part model → result.
  Pure functions.
- `backend/app/services/process_plan/repository.py`: reads the rule book, a material's ISO
  group and the latest confirmed part model (plain SQL for the tooling tables, as Module 2.5
  reads `materials`; Module 3's `app/db/tooling_tables.py` is unchanged).
- `backend/app/services/process_plan/service.py`: `operations_for_drawing(repo, drawing_id)`.

### How a rule is chosen
Rules of the feature's type are tried in priority order; the first whose conditions all hold
wins (tooling schema). Rules and steps come from the database rows only; their order comes
from `priority` (then `rule_id`) and `seq`, so the row order of the tables does not matter.
Every condition gives the same answer as the Module 3 reference resolver
(`tools/tooling_db/resolve_feature.py`), including for an unknown value.

### Decisions (agreed 22 Dec 2026)
- **Unknown values (decision 1B).** The rule choice is the reference resolver's. When a rule's
  outcome depended on an unknown value (all its known conditions hold and one could not be
  checked), the feature is marked "needs review" with the reason, e.g. "THR-020 (Large thread
  (> M24)...): thread size not known, so the rule was not applied". The operations are kept.
  - Unknown (flagged): diameter / thread size, depth (so the depth ratio), through or blind,
    width, thread pitch and series, material group, material hardness.
  - Not unknown: a missing Ra or flatness means no such requirement (as a missing tolerance
    means IT 12). The rule needing it does not apply and nothing is flagged.
- **IT grade (decision 2B).** The tightest of `it_grade` and the IT number of the feature's
  fit codes (`H7` → 7, `js6` → 6). Thread classes (`6H`, `6g`, `2B`) are never read as IT
  grades. Sources that disagree → needs review (the tightest is used). A fit code that cannot
  be read (`H7/g6`) → needs review. A `plus_minus` or `limits` tolerance with no `it_grade`
  and no fit code → IT 12 and needs review, showing the tolerance. A `general` tolerance → IT
  12, no review.
- **Ra (decision 2B).** The smallest of `ra`, `floor_ra` and the feature's Ra finish values.
  Sources that disagree → needs review (the smallest is used). A finish that is not Ra (`Rz`,
  an N grade left as written) is not read → needs review. (This also makes a pocket's
  `floor_ra` count for `PK-010`.)
- **Threads.** `thread_designation` matches a `metric_threads` row only when its diameter and
  pitch both match (`M6x1.0-6H` → `M6`, pitch 1.0). A designation without a pitch matches the
  row of exactly that name (`M8`, the coarse thread). Anything else (inch threads, a pitch the
  table does not have, text that is not a designation) is an unknown thread. The class suffix
  is not read. D for a threaded feature is the thread's nominal diameter; otherwise
  `diameter`, else `width` (as the reference resolver).
- **Material.** The ISO group comes from `materials` through the part's `material_code`. Not
  found → unknown group (flagged where a rule depends on it).
- **No rule.** A feature no rule matches is kept with no operations and needs review, never
  dropped. A rule step `MANUAL_REVIEW` (`HOLE-999`, "no rule matched") also marks it. With the
  current seed every type ends with a catch-all rule, so this only happens through
  `HOLE-999` or a rule set missing a type.
- **Optional steps** (spot drill, countersink, ...) are kept and marked `optional: true`.
- **Quantity.** A `4X` feature has one set of operations and `quantity: 4`.
- **Which part model.** The drawing's highest confirmed version; a newer draft is not used.
  No confirmed version: 409 `PART_MODEL_NOT_CONFIRMED` if the drawing has a part model, else
  404 `PART_MODEL_NOT_FOUND` (for the endpoint in a later phase).

Not discussed with the team, chosen to stay safe (say if you disagree):
- A rule with a condition key the service does not know (none in the seed) is skipped, and the
  feature needs review naming the key.
- The IT and Ra checks apply to every feature type, also where no rule of that type reads them
  (a ± on a pocket is still flagged).

### Feature-code coverage
All 21 feature codes have rules (63 rules, 147 steps). Every type ends with a catch-all rule
(`{}` conditions); for `HOLE` that is `HOLE-999` → `MANUAL_REVIEW`.

Small gaps in the HOLE rule ranges fall through to `HOLE-999`: Ø25–25.01, Ø20–20.01,
Ø40–40.01 and depth ratio 5–5.01 (a test uses Ø25.005 IT7). Not likely on real drawings.

### Tests
- `tests/unit/test_process_plan_operations.py` (85): the rule book is read from the seed CSVs
  (`tests/process_plan_seed.py`), so these run without Postgres. Tapped hole, turned diameter,
  feature with no rule, `HOLE-999`, same output twice, shuffled table rows, the 22 Module 3
  reference scenarios without hardness (same rule as the reference) and the 2 with hardness
  (the known gap), unknown values, threads, IT grade, Ra, every feature type, quantity.
- `tests/integration/test_process_plan_db.py` (6): the rule book read from the database equals
  the seed CSVs; material ISO group; a confirmed part model with a tapped hole gives its
  operations; a newer draft is not used; draft only → 409; none → 404.
