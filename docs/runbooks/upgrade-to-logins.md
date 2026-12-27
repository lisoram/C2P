# Updating an older copy: logins

For you if you already run C2P on your laptop and are pulling the change that adds sign-up,
log in and log out. After it, the app opens only for a logged-in user. About 10 minutes.
Setting up for the first time? Follow [local-dev-setup.md](local-dev-setup.md) instead.

What changes for you:

- Everyone creates an account. Accounts live in your own Postgres, so each laptop has its own.
- Your data stays as it is. To give each user their own, continue with
  [upgrade-to-per-user-data.md](upgrade-to-per-user-data.md).
- The "your name" boxes are gone. Changes are recorded under the name you signed up with.
  Names already saved on old records don't change.

Run the commands from the repository root unless a step says otherwise.

## 1. Stop C2P and back up

Stop the backend and frontend (Ctrl+C). Keep Docker running.

```bash
docker compose exec -T postgres pg_dump -U c2p c2p_db > c2p_db_backup.sql
```

Leave the backup file out of git.

## 2. Pull and install

Pull into the folder you already use.

```bash
git fetch origin
git checkout dev        # until this is merged: git checkout feature/auth-login
git pull

cd backend
uv sync --extra dev     # new packages: argon2-cffi (password hashing), email-validator

cd ../frontend
npm install             # no new packages; keeps you in step with package-lock.json
```

## 3. Change your settings files

Pulling does **not** change your own `.env` files, so do this by hand.

**`frontend/.env.local`** — the address must use `localhost`, not `127.0.0.1`:

```
NEXT_PUBLIC_API_URL=http://localhost:8000
```

The browser treats `localhost` and `127.0.0.1` as different sites and won't send the login
cookie from one to the other. If this is wrong, you log in and land on the log in page again.

**`backend/.env`** — two settings to check:

| Name | What to set |
|---|---|
| `CORS_ORIGINS` | The exact address you open the site on, for example `http://localhost:3000`. Saving anything from another address is now refused (403). |
| `SIGNUP_ALLOWED` | New. Leave it empty on a laptop: with `APP_ENV=development`, anyone may sign up. |

**Opening the site from another device on your network** (for example
`http://192.168.1.20:3000`): put that same IP in both places, `NEXT_PUBLIC_API_URL`
(`http://192.168.1.20:8000`) and `CORS_ORIGINS` (`http://192.168.1.20:3000`), and use that
address on your laptop too.

## 4. Migrate the database

```bash
cd backend
uv run alembic upgrade head
uv run alembic current      # should print: 0010 (head)
```

This adds three tables (`users`, `sessions`, `login_failures`) and changes no existing table.

## 5. Start and check

```bash
cd backend                  # must be run from backend/, or .env is not found
uv run uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend                 # second terminal
npm run dev                 # if you use `next start` instead: npm run build first
```

1. Open `http://localhost:3000`. You should see the landing page.
2. Click **Get started** and make an account (password of 8 to 128 characters).
3. Your name and **Profile** appear at the top. Open **Shop setup**: no name popup.
4. Change a tool count. "Availability last updated" shows your name.
5. **Log out** (on the Profile page), then open `http://localhost:3000/shop`. You should be sent to Log in, and
   back to the shop after logging in.

## If something goes wrong

| You see | Cause and fix |
|---|---|
| Log in succeeds, then the log in page again | The site and API host names differ. See step 3. |
| "Cannot reach the backend" | The backend isn't running, or `NEXT_PUBLIC_API_URL` is wrong. |
| 500 on Sign up | The database isn't migrated. See step 4. |
| "This request did not come from our site" | Your address is missing from `CORS_ORIGINS`. Restart the backend after changing it. |
| Too many tries | 5 wrong passwords for one email in 15 minutes. Wait, or reset the password (below). |
| Forgotten password | `cd backend && uv run python scripts/reset_password.py you@example.com` |

## Going back

The older code doesn't know migration 0010, so undo it **before** you check out the old
branch. This deletes the accounts and nothing else:

```bash
cd backend
uv run alembic downgrade 0009
```
