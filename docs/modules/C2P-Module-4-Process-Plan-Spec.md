# C2P Module 4: Process Plan (v1 spec)

Build notes (what each phase built, decisions, tests, open items): `04-module-4-process-plan.md`.

## 1. Goal
Take the confirmed part model (Module 2.5) and the shop's owned and available tools (Module 3), and produce an ordered, editable, approvable list of machining steps.

## 2. Terms
- **Operation:** one cutting step, such as drilling or tapping.
- **Setup:** one clamping of the part. Turning it over or moving it to another machine starts a new setup.
- **Tolerance:** how much size error is allowed.

## 3. Decisions
- Fixed rules choose operations, order and tools, using the feature-to-operation data in the tooling database. The AI model only explains the plan and runs the chat.
- Milled and turned parts are both supported, chosen from the design.
- Parts needing both: turning setups first, then milling, with a "please review" warning.
- Tool status per step: `ready` (owned and available), `waiting` (owned, busy), `outsource` (not owned).
- The user can change a tool, reorder or delete steps. Risky edits warn and never block.
- An approved plan is locked. A change creates a new version.
- Output: on screen, plus a PDF process sheet after approval.
- Not in v1: machine selection, RPM/feed, cost, machining time, similar-plan search (Qdrant), Excel export.

## 4. Process sheet columns
Step no. (10, 20, 30...), setup, operation, feature, tool, tolerance to check, status, notes.

## 5. Plan data (new design, to be agreed in Phase D)
The Module 2.5 spec has no `plan_json` and no Module 4 input contract beyond "Module 4 reads only confirmed part models" (a confirmed row never changes). The plan data below is therefore a new design, not an alignment with Module 2.5. It is a starting point, to be agreed in Phase D.
- Plan: part model id and version, plan version, state (draft / approved), warnings
- Setup: number, type (turning / milling)
- Step: step no., setup, feature_ids, operation, tool, status, tolerance, notes

## 6. Build phases
| Phase | Scope | Done when |
|---|---|---|
| A | Features to operations | A tapped hole gives its drilling and tapping steps in the right order |
| B | Tool matching and status | Marking a tool busy or removing it changes the status |
| C | Sequencing and setups | No step comes before one it depends on |
| D | Edit, warnings, approve, versions | Editing an approved plan creates v2 and leaves v1 unchanged |
| E | Screen and PDF | One turned and one milled drawing run end to end |
| F | Constraints chat | It only suggests tools that exist in the catalogue |

## 7. Open question
Module 4 does not choose machines. If the shop has no machine able to do an operation (for example, a turned part and no lathe), should the plan warn? Decide before Phase B.

## 8. Phase A prompt (paste into the coding assistant)

```
We are starting C2P Module 4 (process plan), Phase A only.

Working rules: do not assume or invent anything. Ask me before every design
decision. Plan first and wait for my approval before writing code. Check your
work before replying.

First, read:
1. "C2P Module 4 Process Plan Spec.md"
2. "C2P Module 2.5 Part Model Spec.md" (Module 4 input contract and plan_json)
3. The Module 2.5 part model code
4. The tooling database schema and seed files, especially the
   feature-to-operation rules
If any of these is missing, stop and tell me.
Confirm that Module 2.5 is merged into dev, then branch from dev as
feature/m4-process-plan. If it is not merged, stop and tell me.

Phase A scope: a service that takes a confirmed part model and returns the
list of operations needed for each feature.
- Rules only. No AI model calls.
- Take operations from the tooling database rules. Do not hardcode them.
- Each operation records its feature_ids and its order within that feature.
- A feature with no matching rule must appear as "needs review". Never drop it.
- No tool matching, setups, editing or UI yet.

Before coding, report:
- which of the 21 feature codes have a rule and which do not
- any mismatch between the part model, the database and the spec
- the files you will add or change, and the tests you will write

Tests: at least a tapped hole, a turned feature, a feature with no rule, and
the same input giving the same output twice.
```
