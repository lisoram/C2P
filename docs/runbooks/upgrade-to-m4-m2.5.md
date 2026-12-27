# Updating an older copy: Module 4 and the Module 2.5 fixes

> The app has since gained logins. After these steps, also do
> [upgrade-to-logins.md](upgrade-to-logins.md); where the two differ, follow that one.

This is for you if you already have C2P on your laptop from before Module 4 (process plans)
and the Module 2.5 part-model fixes. It takes about 20 minutes, plus a 5-minute test at
the end. If you are setting up C2P for the first time, follow
[local-dev-setup.md](local-dev-setup.md) first, then do steps 3 to 6 here.

Run the commands from the repo root unless a step says `cd backend` or `cd frontend`.
They work in Git Bash. In PowerShell they are the same except where noted.

## 1. Stop C2P and back up your data

Stop your backend and frontend (Ctrl+C in their terminals). Keep Docker running.

Your drawings and part models are kept, but take a backup before you migrate:

```bash
docker compose exec -T postgres pg_dump -U c2p c2p_db > c2p_db_backup.sql
```

Leave the backup file out of git.

## 2. Pull and install

Pull into the folder you already use. Docker Compose names the containers and data volumes
after the folder, so a new clone in another folder starts with empty databases (and its
containers clash with the old ones on the same ports).

```bash
git fetch origin
git checkout dev          # until the merge: git checkout feature/m4-m2.5-integration
git pull

docker compose up -d      # Postgres 16, MongoDB 7, Qdrant v1.13.6
docker compose ps         # wait until all three show "healthy"

cd backend
uv sync --extra dev       # new package: reportlab (process sheet PDF); --extra dev installs pytest
cd ../frontend
npm install
```

## 3. Settings (.env)

Compare your `backend/.env` with `backend/.env.example`. This lists the names your file
is missing (Git Bash):

```bash
grep -oE "^[A-Z_]+=" backend/.env.example | while read n; do grep -q "^$n" backend/.env || echo "missing: ${n%=}"; done
```

Add each missing name with the value from `.env.example`. Settings that are new or
changed in this update:

| Name | What it is |
|---|---|
| `PLAN_CHAT_GEMINI_MODEL` | New (Module 4). The model the process-plan chat uses. Empty means `GEMINI_MODEL`. |
| `GDT_RECHECK_ENABLED` | Now `true` in the example. It makes a second read of every GD&T frame on image and PDF drawings, which is one more model call per drawing. |

If your copy is older than Module 2.5, the missing list will also show
`STOCK_ALLOWANCE_PER_SIDE_MM`, `PART_MODEL_TIMEOUT_S` and `PART_MODEL_GEMINI_MODEL`, and
maybe older names too. Add them the same way.

Check these as well:

- **Ports.** `docker compose` publishes Postgres on port 5433 and MongoDB on 27018, and
  `.env.example` now says the same. Older copies of the example said 5432 and 27017, so if
  your `.env` came from one, set `POSTGRES_PORT` and the port inside `MONGODB_URI` to match.
- **`GEMINI_API_KEY`.** Keep your own key. Ask the team lead if you don't have one. Never
  commit `.env`.
- **`CORS_ORIGINS`.** It must include the address you open the frontend on (for example
  `http://localhost:3000`).
- **Frontend.** `frontend/.env.local` needs `NEXT_PUBLIC_API_URL`, the backend's address.
  If you don't have the file, copy it from `frontend/.env.local.example`.

## 4. Database: migrations and seed data

```bash
cd backend
uv run alembic upgrade head
uv run alembic current        # should print: 0009 (head)
```

This adds the process plan tables (0008). It also updates the tooling data so edge
chamfers can be done on a lathe (0009). On a database that is already up to date, the
command changes nothing.

**Tooling catalogue (seed data).** The migrations create its tables but don't fill them.
First check whether your catalogue is loaded:

```bash
docker compose exec -T postgres psql -U c2p -d c2p_db -c "select count(*) from operation_types"
```

- **0:** load it once with `uv run python scripts/tooling_db.py load`.
- **More than 0:** it is already loaded. Don't load it again; migration 0009 has already
  updated it.

Then check it:

```bash
uv run python scripts/tooling_db.py validate      # exit 0; a few WARN lines are normal
uv run python scripts/tooling_db.py demo --check  # 24/24 scenarios
```

Never run `load --reset --force`. It deletes every shop's tool selections. The stock
catalogue needs no step, because a migration fills it.

**Your shop.** (Since per-user data, plans use your own account's shop instead; see
[upgrade-to-per-user-data.md](upgrade-to-per-user-data.md).) Process plans pick machines and tools from the default shop, `DEV-SHARED`.
On a freshly loaded catalogue that shop is empty, and every step of a plan then says "No
machine owned in shop DEV-SHARED…". After you start C2P (step 5), open **Shop setup**. If
the shop has no machines or tools, click **Apply starter kit: Typical small CNC job shop
(milling + turning)**. That adds 2 VMCs, 2 CNC lathes and 214 tools. If your shop is
already set up, leave it as it is.

## 5. Start it

Two terminals:

```bash
cd backend
uv run uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend
npm run dev
```

Check `http://localhost:8000/api/v1/health`. Every service should say `"ok"`. Then
open `http://localhost:3000`.

## 6. Five-minute test: upload to process plan

Use any part drawing (JPEG, PNG or PDF). The sample drawings are not in the repo. This
test makes about 5 to 7 model calls, plus one each time you open System status (`/status`)
or the health address (the status check asks the model a one-word question).

1. **Upload.** Click **Upload**, choose the file, then **Upload and extract**. It takes
   about a minute. When it is done, click **Verify the extraction →**.
2. **Verify.** On the drawing page, fix anything listed as missing or flagged. If a GD&T
   symbol is flagged because the re-check read it differently, take the re-check's read,
   or choose **Keep … (checked on the drawing)** after you have checked the drawing. Until
   every flag is resolved, **Confirm drawing** stays disabled. Then click **Confirm
   drawing**.
3. **Part model.** Go to **Part models**, open the drawing and click **Generate part
   model**. Fill in what it lists as missing, and correct anything it read wrong. In the
   stock panel, click **Suggest stock** and use the bar it suggests. If it says no stock
   fits, enter the stock by hand, using the size it says is needed. Then click
   **Confirm part model**.
4. **Process plan.** Check that your shop has machines (see "Your shop" in step 4).
   Click **Process plan →**. The first time, it asks for your name; it is saved with
   your changes. Click **Create plan** and check the setups and steps.
5. **Chat.** Open the plan assistant (the round speech-bubble button at the bottom
   right) and ask a question, for example "Which tool is used for the 10 mm H7 hole?".
   It answers from the plan and changes nothing unless you accept a proposal. Click
   **Close** when you are done: on screens narrower than about 1780 px the panel covers
   the **Approve** button.
6. **Approve.** Click **Approve v1…**, tick every review item, enter your name and
   approve.
7. **Process sheet.** Click **Download process sheet (PDF)**. The test passes if the PDF
   opens and shows the setups and steps.

If something fails, check the backend terminal for the error, and System status
(`/status`) for a service that is down.

To undo the update, check out your old branch and restore the backup into an empty
database. Don't run `alembic downgrade` on data you want to keep.
