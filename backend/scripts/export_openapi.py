"""
Write the backend's OpenAPI schema to frontend/lib/api/openapi.json, without a
running server or database.

    cd backend && uv run python scripts/export_openapi.py

Run it after changing a route or a schema; a test fails while the committed file
is out of date.
"""

import json
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
OUTPUT = BACKEND.parent / "frontend" / "lib" / "api" / "openapi.json"

sys.path.insert(0, str(BACKEND))
# The settings must load, but their values don't affect the schema.
for key in ("POSTGRES_HOST", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD",
            "MONGODB_URI", "MONGODB_DB", "GEMINI_API_KEY"):
    os.environ.setdefault(key, "unused-for-openapi-export")


def render() -> str:
    from app.main import app

    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    text = render()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")
    sys.stderr.write(f"Wrote {OUTPUT}\n")
