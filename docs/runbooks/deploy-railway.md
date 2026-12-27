# Put C2P on Railway (demo)

Everything runs in one Railway project, in Docker: frontend, backend, Postgres, MongoDB, Qdrant.

This is for a short demo on Railway's **trial**: 5 services, 3 volumes of 0.5 GB, 1 GB of RAM per
service, a one-time $5 credit, 30 days. It does not fit the free plan that follows (3 services,
1 volume). The site stops when the credit runs out, so set it up shortly before the demo.

Only the frontend has a public address. It passes `/api` on to the backend, so the browser sees
one site and the login cookie works.

## 1. Databases

In an empty project, use **+ Create**:

1. **Database → PostgreSQL**. Keep the name `Postgres`.
2. **Database → MongoDB**. Keep the name `MongoDB`.
3. **Docker Image** → `qdrant/qdrant:v1.13.6`. Name it `qdrant`, attach a volume at
   `/qdrant/storage`, and add the variable `QDRANT__SERVICE__HOST` = `::`.

Don't turn on public access for any of them.

## 2. Backend

**+ Create → GitHub Repo** → this repository. Name the service `backend`. Leave the root
directory empty (the image also needs `data/` and `tools/`). Don't generate a domain.

Variables (**Raw Editor**):

```
RAILWAY_DOCKERFILE_PATH=backend/Dockerfile
PORT=8000
APP_ENV=production
POSTGRES_HOST=${{Postgres.PGHOST}}
POSTGRES_PORT=${{Postgres.PGPORT}}
POSTGRES_DB=${{Postgres.PGDATABASE}}
POSTGRES_USER=${{Postgres.PGUSER}}
POSTGRES_PASSWORD=${{Postgres.PGPASSWORD}}
MONGODB_URI=${{MongoDB.MONGO_URL}}
MONGODB_DB=c2p_db
QDRANT_HOST=${{qdrant.RAILWAY_PRIVATE_DOMAIN}}
QDRANT_PORT=6333
GEMINI_API_KEY=<your key>
SIGNUP_ALLOWED=<emails that may sign up, comma-separated>
CORS_ORIGINS=https://${{frontend.RAILWAY_PUBLIC_DOMAIN}}
```

`CORS_ORIGINS` needs the frontend service from step 3; deploy the backend again after it exists.
With `SIGNUP_ALLOWED` empty, nobody can sign up.

The first start creates the tables and loads the tooling catalogue. Later starts keep the data.

## 3. Frontend

**+ Create → GitHub Repo** → this repository again. Name the service `frontend`. In
**Settings → Networking**, generate a domain with target port `3000` **before** the build that
counts: the address is built into the site.

```
RAILWAY_DOCKERFILE_PATH=frontend/Dockerfile
PORT=3000
NEXT_PUBLIC_API_URL=https://${{RAILWAY_PUBLIC_DOMAIN}}
BACKEND_URL=http://${{backend.RAILWAY_PRIVATE_DOMAIN}}:8000
```

After changing the domain or `BACKEND_URL`, deploy the frontend again.

## 4. Check

1. Open the site and sign up with an email from `SIGNUP_ALLOWED`.
2. Open `/status`: Postgres, MongoDB, Qdrant and Gemini must all be ok.
3. Take one drawing from upload to process plan.

| Problem | Cause |
|---|---|
| "This request did not come from our site" | `CORS_ORIGINS` is not exactly the site's address |
| "This email is not allowed to sign up" | Add the email to `SIGNUP_ALLOWED` |
| "Cannot reach the backend at http://localhost:8000" or HTTP 500 on every call | The frontend was built with the wrong `NEXT_PUBLIC_API_URL` or `BACKEND_URL`; fix and deploy again |
| Backend stops while starting | A database was not up yet: deploy the backend again |
| Backend restarts on a STEP file | Out of memory; use a PDF or image |

`.dwg` uploads don't work here: the ODA File Converter is not in the image.
