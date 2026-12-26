"""
Run the tooling database scripts (tools/tooling_db/) against the database in .env.

    cd backend
    python scripts/tooling_db.py load            # first load into an empty catalogue
    python scripts/tooling_db.py validate        # data checks; exit 1 on any ERROR
    python scripts/tooling_db.py demo --check    # 24 resolver scenarios (DEMO-BLR-01)

Any extra arguments go to the script (e.g. `load --reset`). The delivered scripts are
used unchanged: this wrapper only supplies --dsn and the repo's seed folder.

Never run `load --reset --force` on a database the team shares: it deletes every
shop's selections (DEV-SHARED included).

Any `--reset` reloads the shops from the seed: DEV-SHARED comes back with no owner (run
scripts/assign_existing_data.py again) and users' own empty shops are removed (each is made
again, empty, when its user next needs it).
"""

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent
SCRIPTS = REPO / "tools" / "tooling_db"
SEED_DIR = REPO / "data" / "tooling" / "seed"
COMMANDS = {"load": "load_seed.py", "validate": "validate_db.py", "demo": "demo_scenarios.py"}


def dsn_from_settings() -> str:
    sys.path.insert(0, str(BACKEND))
    from app.core.config import settings

    return settings.postgres_dsn_sync.replace("postgresql+psycopg2://", "postgresql://", 1)


def run(command: str, args: list[str], dsn: str | None = None) -> int:
    """Run one script; returns its exit code."""
    argv = [sys.executable, str(SCRIPTS / COMMANDS[command]), "--dsn", dsn or dsn_from_settings()]
    if command == "load":
        argv += ["--seed-dir", str(SEED_DIR)]
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    return subprocess.run(argv + args, check=False, env=env).returncode


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        sys.exit(f"usage: python scripts/tooling_db.py {{{','.join(COMMANDS)}}} [args...]")
    sys.exit(run(sys.argv[1], sys.argv[2:]))
