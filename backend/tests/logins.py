"""Who the API thinks is calling, for tests that care whose name gets recorded."""

import uuid

TEST_USER_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")


def act_as(name: str) -> None:
    """The requests that follow are made by a user with this name, until the next call.
    The `logged_in` fixture in conftest.py undoes it when the test ends."""
    from app.api.v1.auth import require_user
    from app.main import app
    from app.models.user import User

    user = User(id=TEST_USER_ID, name=name, email="someone@example.com")
    app.dependency_overrides[require_user] = lambda: user
