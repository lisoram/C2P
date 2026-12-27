"""
Set a new password for one account (there is no "forgot password" screen yet). It also
logs that user out everywhere and clears the wrong-password limit for the email.

    cd backend && uv run python scripts/reset_password.py name@example.com

The password is typed at a prompt, so it never lands in the shell history. The database
is the one in backend/.env (or the POSTGRES_* environment variables).
"""

import asyncio
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv: list[str]) -> int:
    from app.core.config import settings
    from app.core.db import engine
    from app.schemas.auth import PASSWORD_MAX, PASSWORD_MIN
    from app.services.auth.service import get_auth_sessions, reset_password

    if len(argv) != 1:
        print("Usage: uv run python scripts/reset_password.py <email>", file=sys.stderr)
        return 2
    print(f"Database: {settings.POSTGRES_DB} on {settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}")
    password = getpass.getpass("New password: ")
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        print(f"The password needs {PASSWORD_MIN} to {PASSWORD_MAX} characters.", file=sys.stderr)
        return 1
    if getpass.getpass("Type it again: ") != password:
        print("The two entries differ. Nothing was changed.", file=sys.stderr)
        return 1

    async def run() -> bool:
        try:
            return await reset_password(get_auth_sessions(), argv[0], password)
        finally:
            await engine.dispose()

    if not asyncio.run(run()):
        print(f"No account has the email {argv[0]}.", file=sys.stderr)
        return 1
    print("Password changed. The user has been logged out everywhere.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
