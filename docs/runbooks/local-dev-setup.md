# C2P – Local Development Setup

Already have an older copy? See [upgrade-to-logins.md](upgrade-to-logins.md) (and, if yours is
from before process plans, [upgrade-to-m4-m2.5.md](upgrade-to-m4-m2.5.md) first), then
[upgrade-to-per-user-data.md](upgrade-to-per-user-data.md), and
[upgrade-to-projects.md](upgrade-to-projects.md).

## Prerequisites

| Tool | Version | Install |
|---|---|---|
| Docker Desktop | Latest | https://www.docker.com/products/docker-desktop/ |
| Python | 3.12 | https://www.python.org/downloads/ |
| uv | Latest | `pip install uv` or https://docs.astral.sh/uv/getting-started/installation/ |
| Node.js | 24 LTS | https://nodejs.org/ |
| npm | Bundled with Node | — |

---

## 1. Clone and configure environment

```bash
git clone <repo-url>
cd C2P

# Backend env
cp backend/.env.example backend/.env
# Edit backend/.env and fill in your GEMINI_API_KEY.
# The other values match the docker compose ports (Postgres 5433, MongoDB 27018).

# Frontend env
cp frontend/.env.local.example frontend/.env.local
# NEXT_PUBLIC_API_URL is already set to http://localhost:8000
```

---

## 2. Start the infrastructure

```bash
docker compose up -d
```

This starts Postgres 16, MongoDB 7, and Qdrant. Wait until all three are healthy:

```bash
docker compose ps
```

All three should show `healthy`.

---

## 3. Run the backend

```bash
cd backend

# Create virtual environment and install dependencies (--extra dev: pytest and other test tools)
uv sync --extra dev

# Apply the Alembic migrations (creates all tables), then load the tooling catalogue once
uv run alembic upgrade head
uv run python scripts/tooling_db.py load

# Start the server
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

The API is now at http://localhost:8000.

---

## 4. Check that the API is up

```bash
curl -i http://localhost:8000/api/v1/health
```

Expected: `401`. That is correct: everything except sign-up and log in needs a login. The
service status is on the app's **System status** page (`/status`) once you have logged in (step 6).

---

## 5. Run the tests

```bash
cd backend
uv run pytest -v
```

All unit and integration tests use mocked external clients — no infrastructure needed.

---

## 6. Run the frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000. You should see the landing page. Click **Get started** and make
your account (password of 8 to 128 characters); it is stored in your own database. The
**System status** page (http://localhost:3000/status) then shows each service as `ok` or
`error` (each visit makes one Gemini call).

Use `localhost` for both the site and the API. `127.0.0.1` for one of them breaks the login.

Forgot your password? `cd backend && uv run python scripts/reset_password.py <email>`.

The API's own `/docs` page works for reading once you are logged in on the site. Saving from
it is refused unless `CORS_ORIGINS` also lists `http://localhost:8000`.

---

## 7. Confirm the drawings table exists (optional)

```bash
docker compose exec postgres psql -U c2p -d c2p_db -c "\dt drawings"
```

Expected output: a row for the `drawings` table.

---

## Stopping everything

```bash
docker compose down
```

Add `-v` to also delete the data volumes: `docker compose down -v`
