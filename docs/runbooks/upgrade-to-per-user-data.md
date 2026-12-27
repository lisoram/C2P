# Updating an older copy: your own data

For you if you already run C2P and are pulling the change that separates the data per user.
If your copy is from before logins, do [upgrade-to-logins.md](upgrade-to-logins.md) first,
then come back. About 5 minutes.

What changes for you:

- You see only your own drawings and your own shop. A new account starts empty.
- Your old drawings, and the `DEV-SHARED` shop with its tools, go to **one account that you
  name**. Until you do step 4, nobody sees them. Nothing is deleted.

Run the commands from `backend/` unless a step says otherwise.

## 1. Stop C2P and back up

Stop the backend and frontend (Ctrl+C). Keep Docker running. From the repository root:

```bash
docker compose exec -T postgres pg_dump -U c2p c2p_db > c2p_db_backup.sql
```

Leave the backup file out of git.

## 2. Pull and migrate

```bash
git fetch origin
git checkout dev        # until this is merged: git checkout feature/per-user-data
git pull

cd backend
uv sync --extra dev
uv run alembic upgrade head
uv run alembic current      # should print: 0011 (head)
```

## 3. Sign up

Start the backend and frontend, and sign up the account that should receive the old data.
If you already have it, skip this. **Don't set up its shop yet**: the command in step 4
replaces it, and refuses if anything was ever put in it.

## 4. Give the old data to that account

```bash
uv run python scripts/assign_existing_data.py you@example.com --dry-run   # only shows
uv run python scripts/assign_existing_data.py you@example.com             # does it
```

Check the database name it prints first. It is safe to run again for the same account.

## 5. Check

1. Log in as that account: the Upload page lists your old drawings, and Shop setup shows
   your tools.
2. Sign up a second account in a private window: the pages are empty, and the address of one
   of the first account's drawings says it does not exist.

## If something goes wrong

| You see | Cause and fix |
|---|---|
| "No account has the email" | Sign up first (step 3), or check the database name printed. |
| "already in use ... Nothing was changed" | That account's shop has something in it. Use a new account. |
| "already belongs to another account" | The old data was given to a different account. |
| Old drawings are missing | Step 4 was not run. |
| "The knowledge base could not be updated" | Start Qdrant and run the same command again. |

## Going back

Undo the migration **before** you check out an older branch. Drawings and shops stay;
only who owns them is forgotten.

```bash
cd backend
uv run alembic downgrade 0010
```

## Reloading the tooling data

`tooling_db.py load --reset` reloads the shops too: `DEV-SHARED` comes back with no owner
(run step 4 again), and users' empty shops are removed and made again when next needed.
