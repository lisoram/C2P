"""Request/response models for /api/v1/auth.

Passwords are SecretStr, so printing or logging a request object never shows one.
"""

import uuid
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
)

PASSWORD_MIN = 8
PASSWORD_MAX = 128  # hashing cost grows with length; far longer than a passphrase needs

# 1-50 characters, the limit the "by" name fields use; no control characters
UserName = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=50, pattern=r"^[^\x00-\x1f\x7f]*$"
    ),
]


def _is_text(password: SecretStr) -> SecretStr:
    """JSON can carry half a character (a lone surrogate), which can't be hashed."""
    try:
        password.get_secret_value().encode()
    except UnicodeEncodeError:
        raise ValueError("The password contains a character that is not valid text") from None
    return password


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: UserName
    email: EmailStr
    password: Annotated[SecretStr, AfterValidator(_is_text)] = Field(
        min_length=PASSWORD_MIN, max_length=PASSWORD_MAX
    )


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    # no minimum: a short password is just a wrong one, with the same answer
    password: Annotated[SecretStr, AfterValidator(_is_text)] = Field(max_length=PASSWORD_MAX)


# "Company or workshop": the column size (migration 0014), no control characters
CompanyName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=100, pattern=r"^[^\x00-\x1f\x7f]*$"),
]


class AccountUpdate(BaseModel):
    """What is left out stays as it is."""

    model_config = ConfigDict(extra="forbid")

    name: UserName | None = None
    email: EmailStr | None = None
    company: CompanyName | None = Field(None, description="Empty or null removes it")
    current_password: Annotated[SecretStr, AfterValidator(_is_text)] | None = Field(
        None, max_length=PASSWORD_MAX, description="Needed only to change the email"
    )


class UserOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    company: str | None = None
