"""
/api/v1/auth: accounts and login.

POST /signup   create an account and log in   403 SIGNUP_NOT_ALLOWED | 409 EMAIL_TAKEN
POST /login    log in                         401 INVALID_CREDENTIALS | 429 TOO_MANY_ATTEMPTS
POST /logout   end this session               401 NOT_AUTHENTICATED
GET  /me       who is logged in               401 NOT_AUTHENTICATED
PATCH /me      change your name, email or company
                                              403 PASSWORD_REQUIRED | WRONG_PASSWORD |
                                              SIGNUP_NOT_ALLOWED, 409 EMAIL_TAKEN, 429

public_router (signup, login) is the only part of the API that works without a login
(guard.py).
"""

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.v1.errors import error_responses
from app.core.config import settings
from app.core.errors import AppError
from app.models.user import User
from app.schemas.auth import AccountUpdate, LoginRequest, SignupRequest, UserOut
from app.services.auth import service
from app.services.auth.service import Sessions, get_auth_sessions

SESSION_COOKIE = "c2p_session"

public_router = APIRouter(prefix="/auth", tags=["auth"])
router = APIRouter(prefix="/auth", tags=["auth"])


def _cookie_flags() -> dict:
    return {"path": "/", "httponly": True, "samesite": "lax", "secure": not settings.is_local}


async def require_user(
    request: Request, sessions: Sessions = Depends(get_auth_sessions)
) -> User:
    """The logged-in user, from the session cookie; 401 without a valid one. Looked up once
    per request: the guard and the endpoint both ask."""
    if found := getattr(request.state, "user", None):
        return found
    token = request.cookies.get(SESSION_COOKIE)
    user = await service.user_for_token(sessions, token) if token else None
    if user is None:
        raise AppError(401, "NOT_AUTHENTICATED", "Log in to continue.")
    request.state.user = user
    return user


def _user_out(user: User) -> UserOut:
    return UserOut(id=user.id, name=user.name, email=user.email, company=user.company)


async def _logged_in(
    request: Request, response: Response, sessions: Sessions, user: User, token: str
) -> UserOut:
    old = request.cookies.get(SESSION_COOKIE)
    if old:  # this browser was already logged in: that session is replaced
        await service.end_session(sessions, old)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(service.SESSION_LIFETIME.total_seconds()),
        **_cookie_flags(),
    )
    return _user_out(user)


@public_router.post("/signup", status_code=status.HTTP_201_CREATED, response_model=UserOut,
                    responses=error_responses(403, 409, 422),
                    summary="Create an account and log in")
async def sign_up(
    body: SignupRequest,
    request: Request,
    response: Response,
    sessions: Sessions = Depends(get_auth_sessions),
) -> UserOut:
    user, token = await service.sign_up(
        sessions, body.name, body.email, body.password.get_secret_value()
    )
    return await _logged_in(request, response, sessions, user, token)


@public_router.post("/login", response_model=UserOut, responses=error_responses(401, 422, 429),
                    summary="Log in")
async def log_in(
    body: LoginRequest,
    request: Request,
    response: Response,
    sessions: Sessions = Depends(get_auth_sessions),
) -> UserOut:
    user, token = await service.log_in(sessions, body.email, body.password.get_secret_value())
    return await _logged_in(request, response, sessions, user, token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT,
             responses=error_responses(401), summary="Log out")
async def log_out(
    request: Request,
    response: Response,
    user: User = Depends(require_user),
    sessions: Sessions = Depends(get_auth_sessions),
) -> None:
    await service.end_session(sessions, request.cookies[SESSION_COOKIE])
    response.delete_cookie(SESSION_COOKIE, **_cookie_flags())


@router.get("/me", response_model=UserOut, responses=error_responses(401),
            summary="The logged-in user")
async def me(user: User = Depends(require_user)) -> UserOut:
    return _user_out(user)


@router.patch("/me", response_model=UserOut, responses=error_responses(401, 403, 409, 422, 429),
              summary="Change your name, email or company")
async def update_me(
    body: AccountUpdate,
    request: Request,
    user: User = Depends(require_user),
    sessions: Sessions = Depends(get_auth_sessions),
) -> UserOut:
    sent = body.model_fields_set
    changes: dict = {}
    if body.name is not None:
        changes["name"] = body.name
    if body.email is not None:
        changes["email"] = body.email
    if "company" in sent:
        changes["company"] = body.company or None
    password = body.current_password.get_secret_value() if body.current_password else None
    updated = await service.update_account(
        sessions, user, request.cookies.get(SESSION_COOKIE, ""), changes, password
    )
    return _user_out(updated)
