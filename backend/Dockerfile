# Build from the repository root: the first start loads data/tooling with tools/tooling_db.
#   docker build -f backend/Dockerfile -t c2p-backend .
FROM python:3.12-slim

# OpenCascade (STEP files) needs these system libraries
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libx11-6 libexpat1 \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

WORKDIR /srv/backend
ENV PATH="/srv/backend/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

# uv.lock pins the versions, so the image has what the team tested
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-install-project --no-cache

COPY backend/ ./
COPY tools/tooling_db /srv/tools/tooling_db
COPY data/tooling/seed /srv/data/tooling/seed

RUN useradd --no-create-home c2p
USER c2p

CMD ["sh", "scripts/start.sh"]
