# Updating an older copy: projects

For you if you already run C2P and are pulling the change that puts drawings into projects.
If your copy is from before per-user data, do
[upgrade-to-per-user-data.md](upgrade-to-per-user-data.md) first, but stop after its step 3
(sign up): the commands below upgrade the database once, and its step 4 comes last.

What changes for you:

- After logging in you see your projects. Drawings are uploaded into a project.
- Your existing drawings are moved into a project named "Earlier drawings". Nothing is
  deleted.

## 1. Stop C2P and back up

Stop the backend and frontend (Ctrl+C). Keep Docker running. From the repository root:

```bash
docker compose exec -T postgres pg_dump -U c2p c2p_db > c2p_db_backup.sql
```

Leave the backup file out of git.

## 2. Pull and migrate

```bash
git fetch origin
git checkout dev        # until this is merged: git checkout feature/projects
git pull

cd backend
uv sync --extra dev
uv run alembic upgrade head
uv run alembic current      # should print: 0012 (head)
```

If some drawings still have no owner (from before logins), give them to your account now:

```bash
uv run python scripts/assign_existing_data.py you@example.com --dry-run
uv run python scripts/assign_existing_data.py you@example.com
```

## 3. Check

Start the backend and frontend and log in. "Earlier drawings" holds your old drawings.
Create a second project: it opens empty.

## Going back

Undo the migration **before** you check out an older branch. Drawings stay; the projects
and their names are lost.

```bash
cd backend
uv run alembic downgrade 0011
```
