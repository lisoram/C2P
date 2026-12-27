"""
Sign-up, login and sessions.

Changing the email (the login) needs the current password, counted by the same limit, and
ends the user's other sessions; the one making the change stays.

A session is a random token in the browser's cookie; the database stores only its
SHA-256. 5 wrong passwords for one email within 15 minutes block that email's logins
until the oldest of them is 15 minutes old. The failures are in Postgres, so a backend
restart does not clear them. Nothing here logs a password or a token.
"""

import hashlib
import math
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.db import AsyncSessionLocal
from app.core.errors import AppError
from app.core.logging import get_logger
from app.models.user import LoginFailure, LoginSession, User
from app.services.auth.passwords import DUMMY_HASH, hash_password, verify_password
from app.services.shop.common import ensure_user_shop

logger = get_logger(__name__)

Sessions = async_sessionmaker[AsyncSession]

SESSION_LIFETIME = timedelta(days=7)
MAX_FAILURES = 5
FAILURE_WINDOW = timedelta(minutes=15)


def get_auth_sessions() -> Sessions:
    """FastAPI dependency. Tests override it to point at a temporary database."""
    return AsyncSessionLocal


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _new_session(db: AsyncSession, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(
        LoginSession(
            token_hash=_token_hash(token),
            user_id=user.id,
            expires_at=datetime.now(UTC) + SESSION_LIFETIME,
        )
    )
    return token


def may_sign_up(email: str) -> bool:
    """SIGNUP_ALLOWED holds full emails and '@domain' entries. Empty: anyone in
    development and tests, nobody anywhere else."""
    allowed = settings.SIGNUP_ALLOWED
    if not allowed:
        return settings.is_local
    email = email.lower()
    return email in allowed or f"@{email.rsplit('@', 1)[1]}" in allowed


async def sign_up(sessions: Sessions, name: str, email: str, password: str) -> tuple[User, str]:
    """Creates the account and logs it in: (user, session token)."""
    if not may_sign_up(email):
        raise AppError(
            403,
            "SIGNUP_NOT_ALLOWED",
            "This email is not allowed to sign up. Ask your team to add it.",
        )
    user = User(name=name, email=email, password_hash=await hash_password(password))
    try:
        async with sessions() as db, db.begin():
            db.add(user)
            await db.flush()  # the id, and the unique email
            await ensure_user_shop(db, user.id)  # empty: the starter kit is their choice
            token = _new_session(db, user)
    except IntegrityError as exc:
        if "ux_users_email_lower" not in str(exc.orig):
            raise
        raise AppError(
            409, "EMAIL_TAKEN", "There is already an account with this email."
        ) from None
    logger.info("Account created", extra={"user_id": str(user.id)})
    return user, token


async def _lock_email(db: AsyncSession, email: str) -> str:
    """One password check per email at a time, so parallel guesses can't slip past the limit.
    Returns the email as the limit and the unique index know it."""
    key = await db.scalar(select(func.lower(email)))  # Postgres' lower(), as the index uses
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"login:{key}"))))
    return key


async def _blocked(db: AsyncSession, key: str, now: datetime) -> AppError | None:
    """429 when this email already has too many wrong passwords."""
    await db.execute(delete(LoginFailure).where(LoginFailure.failed_at <= now - FAILURE_WINDOW))
    recent = (
        await db.scalars(
            select(LoginFailure.failed_at)
            .where(LoginFailure.email == key)
            .order_by(LoginFailure.failed_at.desc())
            .limit(MAX_FAILURES)
        )
    ).all()
    if len(recent) < MAX_FAILURES:
        return None
    wait = (recent[-1] + FAILURE_WINDOW - now).total_seconds()
    minutes = max(1, math.ceil(wait / 60))
    return AppError(
        429,
        "TOO_MANY_ATTEMPTS",
        f"Too many wrong passwords. Try again in {minutes} "
        f"minute{'' if minutes == 1 else 's'}.",
        {"retry_after_seconds": max(1, math.ceil(wait))},
    )


async def log_in(sessions: Sessions, email: str, password: str) -> tuple[User, str]:
    """(user, session token), or 401 INVALID_CREDENTIALS / 429 TOO_MANY_ATTEMPTS."""
    error: AppError | None = None
    async with sessions() as db, db.begin():
        key = await _lock_email(db, email)
        now = datetime.now(UTC)
        error = await _blocked(db, key, now)
        if error is None:
            user = await db.scalar(select(User).where(func.lower(User.email) == key))
            stored = user.password_hash if user else DUMMY_HASH
            if await verify_password(stored, password) and user:
                await db.execute(delete(LoginFailure).where(LoginFailure.email == key))
                await db.execute(
                    delete(LoginSession).where(
                        LoginSession.user_id == user.id, LoginSession.expires_at <= now
                    )
                )
                token = _new_session(db, user)
            else:
                db.add(LoginFailure(email=key, failed_at=now))
                error = AppError(401, "INVALID_CREDENTIALS", "Wrong email or password.")
    if error:  # raised only now: inside the block it would roll the failure back
        raise error
    return user, token


async def update_account(
    sessions: Sessions, user: User, token: str, changes: dict, password: str | None
) -> User:
    """`changes`: the new name, email and company, only those sent. All are saved or none."""
    error: AppError | None = None
    try:
        async with sessions() as db, db.begin():
            email = changes.get("email")
            key = await _lock_email(db, user.email) if email else None  # before touching rows
            row = await db.get(User, user.id)
            if email and await db.scalar(select(func.lower(email))) != key:
                now = datetime.now(UTC)
                error = await _blocked(db, key, now)
                if error is None and not password:
                    error = AppError(
                        403,
                        "PASSWORD_REQUIRED",
                        "Type your current password to change your email.",
                    )
                elif error is None and not await verify_password(row.password_hash, password):
                    db.add(LoginFailure(email=key, failed_at=now))
                    error = AppError(403, "WRONG_PASSWORD", "That is not your current password.")
                elif error is None and not may_sign_up(email):
                    error = AppError(
                        403,
                        "SIGNUP_NOT_ALLOWED",
                        "This email is not allowed to sign up. Ask your team to add it.",
                    )
                elif error is None:
                    await db.execute(delete(LoginFailure).where(LoginFailure.email == key))
                    await db.execute(
                        delete(LoginSession).where(
                            LoginSession.user_id == row.id,
                            LoginSession.token_hash != _token_hash(token),
                        )
                    )
            if error is None:
                for field, value in changes.items():
                    setattr(row, field, value)
    except IntegrityError as exc:
        if "ux_users_email_lower" not in str(exc.orig):
            raise
        raise AppError(409, "EMAIL_TAKEN", "There is already an account with this email.") from None
    if error:  # raised only now: inside the block it would roll the failure back
        raise error
    logger.info("Account updated", extra={"user_id": str(user.id), "fields": sorted(changes)})
    return row


async def user_for_token(sessions: Sessions, token: str) -> User | None:
    async with sessions() as db:
        return await db.scalar(
            select(User)
            .join(LoginSession, LoginSession.user_id == User.id)
            .where(
                LoginSession.token_hash == _token_hash(token),
                LoginSession.expires_at > datetime.now(UTC),
            )
        )


async def end_session(sessions: Sessions, token: str) -> None:
    async with sessions() as db, db.begin():
        await db.execute(delete(LoginSession).where(LoginSession.token_hash == _token_hash(token)))


async def reset_password(sessions: Sessions, email: str, password: str) -> bool:
    """For scripts/reset_password.py: new password, every session ended, the wrong-password
    count cleared. False when no account has this email."""
    password_hash = await hash_password(password)
    async with sessions() as db, db.begin():
        user = await db.scalar(select(User).where(func.lower(User.email) == func.lower(email)))
        if user is None:
            return False
        user.password_hash = password_hash
        await db.execute(delete(LoginSession).where(LoginSession.user_id == user.id))
        await db.execute(delete(LoginFailure).where(LoginFailure.email == func.lower(email)))
    return True
