"""
The lock on the whole API (a dependency of the /api/v1 router, so a new endpoint is
locked without doing anything).

1. A request that changes data must carry an Origin in CORS_ORIGINS, i.e. come from our
   own site. This covers sign-up and login too. Browsers always send Origin on these.
2. Everything except the two endpoints in OPEN_ENDPOINTS needs a logged-in user.
"""

from fastapi import Depends, Request

from app.api.v1.auth import log_in, require_user, sign_up
from app.core.config import settings
from app.core.errors import AppError
from app.services.auth.service import Sessions, get_auth_sessions

OPEN_ENDPOINTS = (sign_up, log_in)
READ_ONLY_METHODS = ("GET", "HEAD", "OPTIONS")


async def guard(request: Request, sessions: Sessions = Depends(get_auth_sessions)) -> None:
    if request.method not in READ_ONLY_METHODS:
        if request.headers.get("origin") not in settings.CORS_ORIGINS:
            raise AppError(403, "ORIGIN_NOT_ALLOWED", "This request did not come from our site.")
    if request.scope.get("endpoint") not in OPEN_ENDPOINTS:
        await require_user(request, sessions)
