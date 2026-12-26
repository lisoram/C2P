"""Argon2id password hashing (argon2-cffi's defaults: RFC 9106, 64 MiB per hash)."""

import asyncio
import secrets
from concurrent.futures import ThreadPoolExecutor

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

_hasher = PasswordHasher()

# Hashing is slow on purpose, so it runs off the event loop. Four at a time also caps
# the memory a burst of logins can take.
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="argon2")

# Checked when the email has no account, so that login takes as long as for a real one
DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(32))


def _matches(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except VerifyMismatchError:
        return False


async def hash_password(password: str) -> str:
    return await asyncio.get_running_loop().run_in_executor(_pool, _hasher.hash, password)


async def verify_password(password_hash: str, password: str) -> bool:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_pool, _matches, password_hash, password)
