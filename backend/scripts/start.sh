#!/bin/sh
# Start the API on a server: update the database, load the tooling catalogue once, serve.
set -e

alembic upgrade head
python scripts/load_tooling_once.py

# An empty host listens on IPv4 and IPv6; Railway's private network can use either.
exec uvicorn app.main:app --host "" --port "${PORT:-8000}"
