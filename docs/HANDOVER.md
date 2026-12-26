# Handover: Rocetri (C2P), where things stand and the next tasks

For the next developer and their AI assistant, starting with no earlier context. Read this
file, then `C2P_AI_Assistant_Context.md` (repository root: the team's working rules for AI
assistants), then the doc for whatever you are about to change.

## 1. The project in two lines

C2P (Computer-Aided Process Planning) turns an engineering drawing into a machining process
plan, with a person checking every step: upload → AI extraction → human verification → part
model (features + stock) → shop setup (tools and machines) → process plan → report (PDF).
The app shows the name **Rocetri** to users; the code, repository and docs still say C2P.

- Backend: FastAPI, Python 3.12, `backend/` (Postgres, MongoDB, Qdrant, Gemini).
- Frontend: Next.js 15 (App Router, 15.5 installed), React 19, Tailwind 3.4, TypeScript,
  `frontend/`.
- Repository: GitHub `lisoram/C2P`.

## 2. Branch to use

- The frontend redesign is in `dev` (PR #7).
- **`feature/auth-login`** adds sign-up, log in and log out. It was cut from `dev` at
  `515a17f`.
- **`feature/per-user-data`** separates the data per user. It was cut from
  `feature/auth-login`.
- **`feature/projects`** puts drawings into projects. It was cut from
  `feature/per-user-data`. Until all three are merged, cut new branches from it; after, from
  `dev`.
- Start each new task on a **new branch**.
- Flow: feature branch → pull request into `dev` (reviewed) → the team lead promotes `dev`
  to `main`. Never push to `main` or `dev` directly.

## 3. How to run it

Full guide: `docs/runbooks/local-dev-setup.md`. Updating an older copy:
`docs/runbooks/upgrade-to-logins.md`, `docs/runbooks/upgrade-to-per-user-data.md`, then
`docs/runbooks/upgrade-to-projects.md`.
In short:

```bash
# once
cp backend/.env.example backend/.env              # put your own GEMINI_API_KEY in it
cp frontend/.env.local.example frontend/.env.local

docker compose up -d                               # Postgres 16 (5433), MongoDB 7 (27018), Qdrant (6333)

cd backend
uv sync --extra dev
uv run alembic upgrade head
uv run python scripts/tooling_db.py load           # tooling catalogue, once per database
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

cd frontend                                        # second terminal
npm install
npm run dev                                        # http://localhost:3000
```

Things to know:

- `frontend/.env.local` sets `NEXT_PUBLIC_API_URL` (the example: `http://localhost:8000`).
  For `npm run build` / `next start` it is fixed into the build, so rebuild after changing it.
- **Open the site with the same host name as the API** (`localhost` with `localhost`, or one
  LAN IP for both), or the login cookie is not sent.
- The backend only accepts browser calls from the origins in `CORS_ORIGINS`
  (`backend/.env`, default `http://localhost:3000`). Add your frontend's origin if you run it
  on another port. A request that changes data from any other origin gets 403.
- Checks: backend `uv run pytest -v` (external clients are mocked); frontend
  `npm run type-check` and `npm run build`. Building may rewrite `frontend/tsconfig.tsbuildinfo`;
  don't commit that change (`git checkout -- frontend/tsconfig.tsbuildinfo`).
- **One test already fails**, from the redesign and not from logins:
  `tests/unit/test_process_plan_sheet.py::test_the_short_name_and_the_shown_note_are_the_same_on_the_screen`
  looks for wording the process plan page no longer has.
- **Opening System status (`/`) costs one Gemini call** each time: the backend's
  `GET /api/v1/health` sends a short prompt to prove the key works
  (`backend/app/core/gemini.py`).
- **Which steps call a model:** extraction (upload, plus the GD&T re-check), the verification
  bot, confirming a verification (one embedding for the knowledge base), part model
  generation, the plan chat and the health check. Creating, editing and approving a plan, the
  shop and the PDF make no model calls.

### Testing on a copy of the data

Test on copies, never on the shared databases. The backend reads the names from its
environment (`backend/app/core/config.py`): `POSTGRES_DB`, `MONGODB_DB`, `QDRANT_COLLECTION`.
Run a second backend with those three pointed at copies (and its own port and
`CORS_ORIGINS`), for example `POSTGRES_DB=c2p_db_copy MONGODB_DB=c2p_db_copy
QDRANT_COLLECTION=drawings_copy`.

- Postgres copy: `CREATE DATABASE c2p_db_copy TEMPLATE c2p_db;` (nothing may be connected to
  `c2p_db` while it runs).
- MongoDB copy: `mongodump` / `mongorestore` with `--nsFrom 'c2p_db.*' --nsTo 'c2p_db_copy.*'`.
- Qdrant: a new collection name is enough; the backend creates it on first use. Confirming a
  verification writes that drawing into the Qdrant collection, the shared knowledge base
  (`backend/app/services/verification/knowledge_base.py`), so a copy must never use the
  shared collection name.

## 4. What is done

### Backend (modules; each has a doc in `docs/modules/`)

| Module | What it does | Doc |
|---|---|---|
| 0 | Skeleton, health check | `00-module-0-skeleton.md` |
| 1 | Upload and Gemini extraction (images, PDF, DXF/DWG, STEP), GD&T re-check | `01-module-1-extraction.md` |
| 2 | Verification: draft, edits, gate, versions, LangGraph bot, Qdrant knowledge base | `02-module-2-verification.md` |
| 2.5 | Part model: features + stock, confirm gate; Phases A, B and C built | `02-5-module-2-5-part-model.md` |
| 3 | Tooling database, shop: owned tools and machines, what is free now | `03-module-3-shop-setup.md`, `module3/README.md` |
| 4 | Process plan: operations, tools, setups, saved versions, approval, PDF, constraints chat (F1–F4, F5a–F5c) | `04-module-4-process-plan.md` |

### Logins

- Sign up (name 1-50, email, password 8-128), log in, log out. One account per email,
  ignoring case. No Google sign-in, forgotten password, email check or roles.
- **Every API endpoint except sign-up and log in needs a login**, `/health` included. The lock
  is one dependency on the whole `/api/v1` router (`backend/app/api/v1/guard.py`), so a new
  endpoint is locked without doing anything; a test walks every route.
- The session is a random token in an `HttpOnly`, `SameSite=Lax` cookie (`c2p_session`,
  7 days). The database holds only its hash. Passwords are Argon2id.
- 5 wrong passwords for one email in 15 minutes: 429. Kept in Postgres.
- **The name saved with a change comes from the session.** A new endpoint that records who
  did something takes `user: User = Depends(require_user)`, never a name from the request.
- Who may sign up: `SIGNUP_ALLOWED` (`backend/.env`). Empty means anyone in development and
  nobody otherwise.
- Reset a password: `backend/scripts/reset_password.py <email>`.
- Tests are logged in by a fixture in `backend/tests/conftest.py`; `tests/logins.py`
  `act_as(name)` changes who; mark a test `real_auth` to get the real lock.
- Code: `app/services/auth/`, `app/api/v1/auth.py`, `app/schemas/auth.py`,
  `app/models/user.py`; frontend `lib/api/request.ts` (every API call goes through it),
  `components/auth/`, `app/login/`, `app/signup/`.

**Before putting it on a server:** the site and API must share a parent domain (for example
`app.example.com` and `api.example.com`), or the cookie is not sent; set `APP_ENV` to
something other than `development` (the cookie then needs https, and `/docs` is off), set
`SIGNUP_ALLOWED`, and set `CORS_ORIGINS` to the site's address.

### Frontend: every page is on the dark Figma design

| Page | Route | File | Figma |
|---|---|---|---|
| Log in, Sign up | `/login`, `/signup` | `frontend/components/auth/AuthScreen.tsx`, `AuthForm.tsx` | `5:150`, `5:172` |
| App header and left icon bar | all other pages | `frontend/components/shell/AppShell.tsx`, `steps.ts` | `5:63`, app rail |
| Projects, New project | `/projects`, `/projects/new` | `frontend/app/projects/` | `5:198`, `5:230` |
| A project's drawings, or the empty folder | `/projects/[projectId]` | `frontend/app/projects/[projectId]/page.tsx` | `5:255`, `48:1285` |
| Upload | `/upload?project=` | `frontend/app/upload/page.tsx` | `5:321` |
| Verify | `/drawings/[id]` | `frontend/app/drawings/[id]/page.tsx` | `5:357` |
| Part model | `/drawings/[id]/part-model` | `frontend/app/drawings/[id]/part-model/page.tsx` | `5:496` |
| Shop setup | `/shop` (`?drawing=` when opened from a drawing) | `frontend/app/shop/page.tsx` | `5:572` |
| Process plan | `/drawings/[id]/process-plan` (`?version=N` opens one version) | `frontend/app/drawings/[id]/process-plan/page.tsx` | `5:670` |
| Report history | `/drawings/[id]/report`; `/reports` with no drawing | `frontend/app/drawings/[id]/report/page.tsx`, `frontend/app/reports/page.tsx` | `5:757` |
| Verified drawings, Part models, Process plans | `/verified`, `/part-models`, `/process-plans`, each with `?project=` | `frontend/app/<route>/page.tsx` | none (styled like `5:255`) |
| System status | `/` | `frontend/app/page.tsx` | none |

The icon bar's six steps open that step's page for the drawing on screen, or the project's
list page when no drawing is chosen (`steps.ts`). With no project either, the list page
shows an empty state; Shop setup is the user's own shop and always works. The design's Profile button is replaced by a System
status link, as there are no profiles yet. Every difference from the design, page by page,
is listed in `docs/design/figma-design-notes.md`.

### Drawing panel

The Verify and Part model pages can show the uploaded drawing beside the data (images and
PDF; CAD files have no preview). Endpoints: `GET /drawings/{id}/preview` and
`.../preview/pages/{page}`, both under the drawing ownership check. PDFium is not
thread-safe: hold `app/core/pdfium.py`'s lock around any new use of `pypdfium2` in the app.
See "Drawing panel" in `docs/design/figma-design-notes.md`. Branch: `feature/drawing-panel`,
cut from `feature/projects`.

### Data per user

- A drawing belongs to whoever uploaded it; extractions, verifications, part models and
  plans follow their drawing. Every account has its own shop, empty at sign-up. The tool,
  machine and stock catalogues and the starter kit are shared; a machine you enter yourself
  is yours only.
- Someone else's drawing or shop answers 404, like one that does not exist.
- **Projects** (migration 0012): a project is one user's folder of drawings. A drawing with
  an owner is always in one of that owner's projects (the database enforces it), and an
  upload must name one. Projects can be renamed, not deleted; names need not be unique.
  Someone else's project answers 404. A description is saved but no screen shows it.
  A drawing's status and next step are worked out in `backend/app/api/v1/projects.py`.
- **One ownership check** (`backend/app/api/v1/ownership.py`) covers the whole `/api/v1`
  router: any path with `{drawing_id}`, `{shop_code}` or `{project_id}` is checked without doing anything.
  A shop code in a query or body goes through `UserShops`. A new list must filter by the
  user, and `tests/integration/test_ownership_db.py` fails until a new route that is not
  under a drawing or a shop is listed there.
- Knowledge-base entries carry `owner_id`, and `KnowledgeBase.search()` requires one.
- Rows with no owner (from before migration 0011) are seen by nobody until
  `backend/scripts/assign_existing_data.py <email>` gives them to an account.

## 5. What is not done

- **Figma screens not built:** Home (landing, `2:37`), Profile (`5:817`).
- **Named reports:** the design names each report ("Report 3 · Fewer setups"); plan versions
  have no name, so the Report page shows "Version N". Needs backend work (see the design
  notes, "Needs backend work").
- **Part model page has no assistant**; the verification page has the LangGraph bot
  (`backend/app/agents/verification_bot/`, panel `frontend/components/verify/BotPanel.tsx`).

## 6. Where the design lives

- **Figma:** file "C2P-Design", https://www.figma.com/design/BXo2GVkChoEwOEaf5SJCPa/C2P-Design
  (key `BXo2GVkChoEwOEaf5SJCPa`). Screen node ids are in the design notes.
- **Design notes:** `docs/design/figma-design-notes.md`: colours, fonts, spacing,
  components, what each page matches and where it differs, and the backend items the design
  needs.
- **Colours:** `frontend/tailwind.config.js` (`canvas`, `surface`, `line`, `ink`, `muted`,
  `accent` / `accent-light`, `rail-*`; and the state colours not in the design: `caution`,
  `info`, `ok`, `error`). Use these names, never raw hex values in pages.
- **Fonts:** Inter (`font-sans`) and Space Grotesk Bold (`font-display`), stored in
  `frontend/app/fonts/` and declared in `frontend/app/globals.css`; no network needed.
- **Shared building blocks** (`frontend/components/ui/`):
  - `design.ts`: class names for page, content, title, buttons (`primary`, `secondary`,
    `small`), inputs, cards, dialogs, tables, list tables, pills, chips;
  - `Callout.tsx`: message boxes (warning, note, done, error), always icon + word;
  - `icons.tsx`: the state icons.
  - Also `frontend/components/StatusBadge.tsx` (status pills).
- **Animation:** page and panel fade (0.25 s) and hover (0.2 s) in `tailwind.config.js`;
  turned off for reduced motion in `globals.css`.
- **States are never shown by colour alone:** always an icon and a word.

## 7. Remaining tasks, in order

Each needs a plan approved before building (see the working rules).

1. ~~Separate data per user.~~ Done: see "Data per user" in section 4. The latest Alembic
   migration is `0012` (`backend/alembic/versions/`).
2. **Named reports and landing page.** (Projects, the other part of this task, is done.)
   Named reports: see the design notes, "Needs backend work". Landing page: Home `2:37` (its
   hero is the only light part of the design).
3. **One assistant shared by the verification and part model pages.** It explains, edits and
   fixes features; nothing changes until the user accepts; a large side panel; typing only;
   the drawing shown beside it, with zoom (the
   panel exists: `frontend/components/drawing/DrawingPanel.tsx`). Reuse `backend/app/services/assistant/`: the core
   written for the plan chat and meant for these two assistants (at most 3 model calls per
   message and 4 lookups per call, replies checked against the lookups' facts, proposals
   never applied without Accept; see `04-module-4-process-plan.md`, "F5"). The process-plan
   version is `backend/app/services/process_plan/assistant.py`. Today's verification bot is
   separate (LangGraph, `backend/app/agents/verification_bot/`).
4. **Smaller items:**
   - **Module 2.5 Phase D:** give `COUNTERBORED_HOLE` a field for the hole's own depth (it
     has `cbore_diameter`, `cbore_depth`, `hole_diameter` only; e.g. 5.jpeg's Ø.25 to .19
     deep). Its params come from Module 3's `feature_types`, so it is a Module 3 data change
     through Alembic. The doc planned it for after Module 4 reached `dev`, which it has.
     Storing GD&T datums is also listed for Phase D.
   - **F5d, the chat accuracy test:** about 40 live conversations on a copy, with its own
     approval (it costs model calls).
   - **Automatic spans:** two prompt attempts (v9, v10) failed, so the prompt stays at v8 and
     reviewers type spans by hand. Next to try: a separate second read only for spans, like
     the GD&T re-check (`02-5-module-2-5-part-model.md`, "Automatic spans did not work").
   - **More frontend transitions** (the design's prototype animations), with the existing
     reduced-motion rule.
   - **Known issues into the docs:** they are spread over several files today. Gather them in
     one place:
     - `04-module-4-process-plan.md`: "Open items", "Later items", "Module 2.5 errors seen on
       the two drawings";
     - `02-5-module-2-5-part-model.md`: finish linking (open), "Automatic spans did not
       work";
     - `module3/README.md`: "Known limitations";
     - `module-1-extraction-findings.md`: "Suggested Module 1 fixes (not done)";
     - out of date: `01-module-1-extraction.md` still lists "a frontend upload page" as not
       done, and `README.md` links `docs/C2P_AI_Assistant_Context.md`, but the file is at the
       repository root.

## 8. Working rules

- **Plan first and wait for approval** before building anything.
- **A new branch for new work.** No merge into `dev` without review.
- **Don't invent data.** Every fact in code, docs or answers must be checked.
- **No fixes hardcoded to the test drawings** (5.jpeg, 2.jpeg, the mounting block, ...).
- **Test on copy databases** (section 3), never on the shared ones.
- **Don't confirm test verifications into the shared knowledge base** (the Qdrant
  collection).
- **No keys in the repository:** only `.env.example` files with placeholders are committed;
  `backend/.env` and `frontend/.env.local` are ignored by git.
- The full rules for AI assistants are in `C2P_AI_Assistant_Context.md` (ask before
  decisions, with 2-3 options and a recommendation; schema changes only through Alembic; no
  force push, `reset --hard` or branch deletion unless asked).
