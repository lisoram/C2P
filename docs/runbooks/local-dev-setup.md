# C2P – Local Development Setup

Already have an older copy? See [upgrade-to-m4-m2.5.md](upgrade-to-m4-m2.5.md).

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
# docker compose publishes Postgres on 5433 and MongoDB on 27018: set POSTGRES_PORT and the
# port in MONGODB_URI to match (the example says 5432 and 27017).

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

## 4. Verify the health endpoint

```bash
curl http://localhost:8000/api/v1/health
```

Expected response (all services up):

```json
{
  "status": "ok",
  "services": {
    "postgres": "ok",
    "mongodb": "ok",
    "qdrant": "ok",
    "gemini": "ok"
  }
}
```

If a service is down, its value will be `"error"` and `status` will be `"degraded"`.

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

Open http://localhost:3000. You should see live per-service status.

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
