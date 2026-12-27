# C2P – Computer-Aided Process Planning

An AI-powered platform for engineering drawing intelligence.

## Quick start

See [docs/runbooks/local-dev-setup.md](docs/runbooks/local-dev-setup.md) for the full setup and run guide.
Updating an older copy? See [docs/runbooks/upgrade-to-logins.md](docs/runbooks/upgrade-to-logins.md), then
[docs/runbooks/upgrade-to-per-user-data.md](docs/runbooks/upgrade-to-per-user-data.md), then
[docs/runbooks/upgrade-to-projects.md](docs/runbooks/upgrade-to-projects.md).

**TL;DR:**

```bash
# 1. Fill in .env files
cp backend/.env.example backend/.env       # add your GEMINI_API_KEY
cp frontend/.env.local.example frontend/.env.local

# 2. Start infrastructure
docker compose up -d

# 3. Backend
cd backend
uv sync
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000

# 4. Frontend (new terminal)
cd frontend
npm install
npm run dev
```

Then open http://localhost:3000.

## Project structure

```
C2P/
├── backend/          # FastAPI + Python 3.12
├── frontend/         # Next.js 15, App Router
├── docs/             # Architecture, module notes, decisions, runbooks
└── docker-compose.yml
```

## Documentation

- [Local dev setup](docs/runbooks/local-dev-setup.md)
- [Updating an older copy (logins)](docs/runbooks/upgrade-to-logins.md)
- [Updating an older copy (your own data)](docs/runbooks/upgrade-to-per-user-data.md)
- [Updating an older copy (projects)](docs/runbooks/upgrade-to-projects.md)
- [Updating an older copy (Module 4 + 2.5 fixes)](docs/runbooks/upgrade-to-m4-m2.5.md)
- [Put it on Railway (demo)](docs/runbooks/deploy-railway.md)
- [Architecture overview](docs/architecture/00-overview.md)
- [Module 0 notes](docs/modules/00-module-0-skeleton.md)
- [Tech stack decision](docs/decisions/001-tech-stack.md)
- [AI Assistant context](docs/C2P_AI_Assistant_Context.md)
