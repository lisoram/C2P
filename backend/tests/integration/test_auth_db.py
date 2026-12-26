"""Accounts (phase A) against a real Postgres: the temporary database from `tooling_db`."""

import asyncio
import hashlib
import json
import logging
import uuid

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from starlette.testclient import TestClient

from app.core.config import Settings, settings
from app.services.auth import service

SIGNUP = "/api/v1/auth/signup"
LOGIN = "/api/v1/auth/login"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"
PASSWORD = "correct horse battery"
pytestmark = pytest.mark.real_auth
OURS = {"Origin": "http://localhost:3000"}  # what the browser sends from our site
WRONG = "wrong horse battery"


@pytest.fixture
def sessions(tooling_db):
    from app.main import app

    engine = create_async_engine(tooling_db.dsn_async, poolclass=NullPool, hide_parameters=True)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    app.dependency_overrides[service.get_auth_sessions] = lambda: maker
    yield maker
    app.dependency_overrides.pop(service.get_auth_sessions, None)
    asyncio.run(engine.dispose())


@pytest.fixture
def client(sessions, monkeypatch):
    """No lifespan: nothing here needs the startup sweep. A 500 comes back as a response."""
    from app.main import app

    monkeypatch.setattr(settings, "CORS_ORIGINS", [OURS["Origin"]])
    return TestClient(app, raise_server_exceptions=False, headers=OURS)


def new_email() -> str:
    return f"user-{uuid.uuid4().hex[:10]}@example.com"


def sign_up(client, email=None, password=PASSWORD, name="Asha"):
    return client.post(SIGNUP, json={"name": name, "email": email or new_email(),
                                     "password": password})


def log_in(client, email, password=PASSWORD):
    return client.post(LOGIN, json={"email": email, "password": password})


def code(response) -> str:
    return response.json()["error"]["code"]


# ── sign-up ──────────────────────────────────────────────────────────────────
def test_signup_creates_the_account_and_logs_in(client, db):
    email = new_email()
    response = sign_up(client, email, name="  Asha  ")
    assert response.status_code == 201
    assert set(response.json()) == {"id", "name", "email", "company"}
    assert response.json()["name"] == "Asha"

    cookie = response.headers["set-cookie"].lower()
    for part in ("c2p_session=", "httponly", "samesite=lax", "path=/", "max-age=604800"):
        assert part in cookie
    assert "secure" not in cookie
    assert client.get(ME).json()["email"] == email

    token = client.cookies["c2p_session"]
    stored_hash, password_hash = db.execute(
        "SELECT s.token_hash, u.password_hash FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE u.email = %s", (email,)).fetchone()
    assert stored_hash == hashlib.sha256(token.encode()).hexdigest() != token
    assert password_hash.startswith("$argon2id$")


def test_one_account_per_email_whatever_the_capitals(client, db):
    email = new_email()
    assert sign_up(client, email).status_code == 201
    again = sign_up(client, email.upper())
    assert again.status_code == 409 and code(again) == "EMAIL_TAKEN"
    assert db.execute("SELECT count(*) FROM users WHERE lower(email) = %s",
                      (email,)).fetchone()[0] == 1
    assert log_in(client, email.upper()).status_code == 200


@pytest.mark.parametrize("body", [
    {"name": "A", "email": "a@example.com", "password": "Sh0rt!x"},          # too short
    {"name": "A", "email": "a@example.com", "password": "Sh0rt!x" * 30},     # too long
    {"email": "a@example.com", "password": "Sh0rt!x-and-more"},              # no name
    {"name": "A", "email": "a@example.com", "pasword": "Sh0rt!x-and-more"},  # misspelt field
    {"name": "A", "email": "not-an-email", "password": "Sh0rt!x-and-more"},
    {"name": "   ", "email": "a@example.com", "password": "Sh0rt!x-and-more"},
    {"name": "x" * 51, "email": "a@example.com", "password": "Sh0rt!x-and-more"},
    {"name": "A\u0000", "email": "a@example.com", "password": "Sh0rt!x-and-more"},
    "Sh0rt!x",                                                               # not an object
])
def test_a_rejected_signup_never_sends_the_password_back(client, body):
    response = client.post(SIGNUP, json=body)
    assert response.status_code == 422, response.text
    assert "Sh0rt!x" not in response.text
    assert all("input" not in error for error in response.json()["error"]["details"]["errors"])


@pytest.mark.parametrize("field", ["name", "email", "password"])
def test_half_a_character_is_rejected_not_a_server_error(client, field):
    body = {"name": "A", "email": new_email(), "password": "abcdefgh"}
    body[field] = "HERE" + body[field]
    text = json.dumps(body).replace("HERE", "\\ud800")
    for url in (SIGNUP, LOGIN):
        response = client.post(url, content=text, headers={"Content-Type": "application/json"})
        assert response.status_code == 422, response.text


def test_only_listed_emails_may_sign_up(client, monkeypatch):
    allowed = new_email()
    monkeypatch.setattr(settings, "SIGNUP_ALLOWED", [allowed, "@college.example.com"])
    assert sign_up(client, allowed.upper()).status_code == 201
    assert sign_up(client, f"{uuid.uuid4().hex}@College.Example.com").status_code == 201
    for refused in (new_email(), "a@sub.college.example.com", "a@notcollege.example.com"):
        response = sign_up(client, refused)
        assert response.status_code == 403 and code(response) == "SIGNUP_NOT_ALLOWED"


def test_an_empty_list_lets_nobody_in_outside_development(client, monkeypatch):
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "SIGNUP_ALLOWED", [])
    assert sign_up(client).status_code == 403


def test_the_signup_list_is_read_and_checked_from_the_environment(monkeypatch):
    monkeypatch.setenv("SIGNUP_ALLOWED", " A@Example.com, @College.example.com ")
    assert Settings(_env_file=None).SIGNUP_ALLOWED == ["a@example.com", "@college.example.com"]
    monkeypatch.setenv("SIGNUP_ALLOWED", "college.example.com")
    with pytest.raises(ValueError, match="SIGNUP_ALLOWED"):
        Settings(_env_file=None)


def test_the_cookie_is_secure_outside_development(sessions, monkeypatch):
    from app.main import app

    monkeypatch.setattr(settings, "APP_ENV", "production")
    email = new_email()
    monkeypatch.setattr(settings, "SIGNUP_ALLOWED", [email])
    client = TestClient(app, base_url="https://testserver", headers=OURS)
    assert "secure" in sign_up(client, email).headers["set-cookie"].lower()
    assert client.get(ME).status_code == 200
    out = client.post(LOGOUT)
    assert out.status_code == 204 and "secure" in out.headers["set-cookie"].lower()


# ── login ────────────────────────────────────────────────────────────────────
def test_wrong_password_and_unknown_email_look_the_same(client):
    email = new_email()
    sign_up(client, email)
    client.cookies.clear()
    wrong = log_in(client, email, WRONG)
    unknown = log_in(client, new_email(), WRONG)
    short = log_in(client, email, "x")
    assert wrong.status_code == unknown.status_code == short.status_code == 401
    assert wrong.json() == unknown.json() == short.json()
    assert "set-cookie" not in wrong.headers


def test_an_unknown_email_is_still_checked_against_a_hash(client, monkeypatch):
    checked = []
    real = service.verify_password

    async def spy(password_hash, password):
        checked.append(password_hash)
        return await real(password_hash, password)

    monkeypatch.setattr(service, "verify_password", spy)
    assert log_in(client, new_email()).status_code == 401
    assert checked == [service.DUMMY_HASH]


@pytest.mark.parametrize("registered", [True, False])
def test_five_wrong_passwords_block_the_email(client, db, registered):
    email = new_email()
    if registered:
        sign_up(client, email)
    for _ in range(5):
        assert log_in(client, email, WRONG).status_code == 401
    # the right password is refused too, and capitals don't get round it
    for response in (log_in(client, email), log_in(client, email.upper(), WRONG)):
        assert response.status_code == 429 and code(response) == "TOO_MANY_ATTEMPTS"
        assert "15 minutes" in response.json()["error"]["message"]
        assert 0 < response.json()["error"]["details"]["retry_after_seconds"] <= 900
    # kept in Postgres (so a restart keeps it); refused attempts don't extend the block
    assert db.execute("SELECT count(*) FROM login_failures WHERE email = %s",
                      (email,)).fetchone()[0] == 5
    db.execute("UPDATE login_failures SET failed_at = failed_at - interval '15 minutes' "
               "WHERE email = %s", (email,))
    assert log_in(client, email).status_code == (200 if registered else 401)


def test_a_good_login_clears_the_count(client):
    email = new_email()
    sign_up(client, email)
    for _ in range(2):
        for _ in range(4):
            assert log_in(client, email, WRONG).status_code == 401
        assert log_in(client, email).status_code == 200


async def test_guesses_sent_at_once_cannot_pass_the_limit(sessions):
    from app.main import app

    email = new_email()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://testserver", headers=OURS) as client:
        answers = await asyncio.gather(
            *(client.post(LOGIN, json={"email": email, "password": WRONG}) for _ in range(12)))
    assert sorted(a.status_code for a in answers) == [401] * 5 + [429] * 7


# ── sessions ─────────────────────────────────────────────────────────────────
def test_without_a_session_me_and_logout_are_401(client):
    for response in (client.get(ME), client.post(LOGOUT)):
        assert response.status_code == 401 and code(response) == "NOT_AUTHENTICATED"
    client.cookies.set("c2p_session", "made-up")
    assert client.get(ME).status_code == 401


def test_an_expired_session_is_refused(client, db):
    email = new_email()
    sign_up(client, email)
    db.execute("UPDATE sessions SET expires_at = now() - interval '1 second' WHERE user_id = "
               "(SELECT id FROM users WHERE email = %s)", (email,))
    assert client.get(ME).status_code == 401


def test_logout_ends_the_session_on_the_server(client, db):
    email = new_email()
    sign_up(client, email)
    token = client.cookies["c2p_session"]
    out = client.post(LOGOUT)
    assert out.status_code == 204
    assert 'c2p_session=""' in out.headers["set-cookie"]
    client.cookies.set("c2p_session", token)  # a copy of the old cookie is worth nothing
    assert client.get(ME).status_code == 401


def test_logging_in_again_replaces_this_browsers_session(client, db):
    email = new_email()
    sign_up(client, email)
    first = client.cookies["c2p_session"]
    log_in(client, email)
    assert client.cookies["c2p_session"] != first
    assert db.execute("SELECT count(*) FROM sessions s JOIN users u ON u.id = s.user_id "
                      "WHERE u.email = %s", (email,)).fetchone()[0] == 1


def test_reset_password_ends_sessions_and_the_block(client, sessions):
    email = new_email()
    sign_up(client, email)
    for _ in range(5):
        log_in(client, email, WRONG)
    new = "a brand new password"
    assert asyncio.run(service.reset_password(sessions, email.upper(), new)) is True
    assert client.get(ME).status_code == 401
    assert log_in(client, email).status_code == 401
    assert log_in(client, email, new).status_code == 200
    assert asyncio.run(service.reset_password(sessions, new_email(), new)) is False


# ── the browser on another port ──────────────────────────────────────────────
def test_an_allowed_origin_may_send_and_read_with_the_cookie(client, monkeypatch):
    origin = settings.CORS_ORIGINS[0]
    preflight = client.options(LOGIN, headers={
        "Origin": origin, "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type"})
    assert preflight.headers["access-control-allow-origin"] == origin
    assert preflight.headers["access-control-allow-credentials"] == "true"

    async def broken(*args):
        raise RuntimeError("database gone")

    monkeypatch.setattr(service, "log_in", broken)
    body = {"email": new_email(), "password": PASSWORD}
    failed = client.post(LOGIN, json=body, headers={"Origin": origin})
    assert failed.status_code == 500  # and readable by the page that asked
    assert failed.headers["access-control-allow-origin"] == origin
    assert failed.headers["access-control-allow-credentials"] == "true"

    other = client.post(LOGIN, json=body, headers={"Origin": "http://evil.example"})
    assert other.status_code == 403
    assert "access-control-allow-origin" not in other.headers


# ── nothing secret in logs or responses ──────────────────────────────────────
def test_no_password_token_or_hash_in_logs_or_responses(client, db, caplog, monkeypatch):
    email = new_email()
    with caplog.at_level(logging.DEBUG):
        responses = [sign_up(client, email), log_in(client, email, WRONG),
                     log_in(client, email), client.get(ME)]
        token = client.cookies["c2p_session"]

        async def broken(*args):
            raise RuntimeError("database gone")

        monkeypatch.setattr(service, "verify_password", broken)
        responses.append(log_in(client, email))
    assert responses[-1].status_code == 500

    password_hash = db.execute("SELECT password_hash FROM users WHERE email = %s",
                               (email,)).fetchone()[0]
    logged = "\n".join(f"{record.__dict__} {record.exc_text}" for record in caplog.records)
    logged += caplog.text
    for secret in (PASSWORD, WRONG, token, password_hash, hashlib.sha256(token.encode()).hexdigest()):
        assert secret not in logged
        assert all(secret not in response.text for response in responses)


# ── changing your details (Profile) ──────────────────────────────────────────
def second_browser():
    from app.main import app

    return TestClient(app, raise_server_exceptions=False, headers=OURS)


def account(db, email):
    return db.execute(
        "SELECT name, email, company FROM users WHERE lower(email) = lower(%s)", (email,)
    ).fetchone()


def test_name_and_company_are_saved_without_a_password(client, db):
    email = new_email()
    sign_up(client, email)
    response = client.patch(ME, json={"name": "  Ravi ", "company": " Sri Works ", "email": email})
    assert response.status_code == 200, response.text
    assert (response.json()["name"], response.json()["company"]) == ("Ravi", "Sri Works")
    assert account(db, email) == ("Ravi", email, "Sri Works")
    assert client.get(ME).json() == response.json()
    assert client.patch(ME, json={"name": "Meena"}).json()["company"] == "Sri Works"  # not sent
    for empty in ("   ", None):
        client.patch(ME, json={"company": "x"})
        assert client.patch(ME, json={"company": empty}).json()["company"] is None


def test_a_new_email_needs_the_current_password_or_nothing_is_saved(client, db):
    email = new_email()
    sign_up(client, email)
    body = {"email": new_email(), "name": "Changed", "company": "Changed"}
    for password, expected in ((None, "PASSWORD_REQUIRED"), ("", "PASSWORD_REQUIRED"),
                               (WRONG, "WRONG_PASSWORD")):
        response = client.patch(ME, json={**body, "current_password": password})
        assert (response.status_code, code(response)) == (403, expected)
    assert account(db, email) == ("Asha", email, None)
    assert client.get(ME).status_code == 200  # still logged in


def test_a_new_email_keeps_this_browser_and_logs_out_the_others(client, db):
    email, new = new_email(), new_email()
    sign_up(client, email)
    other = second_browser()
    assert log_in(other, email).status_code == 200
    response = client.patch(ME, json={"email": new, "current_password": PASSWORD})
    assert response.status_code == 200, response.text
    assert client.get(ME).json()["email"] == new
    assert other.get(ME).status_code == 401
    assert log_in(second_browser(), new).status_code == 200
    assert log_in(second_browser(), email).status_code == 401


def test_only_the_capitals_of_an_email_changing_ends_no_session(client):
    email = new_email()
    sign_up(client, email)
    other = second_browser()
    log_in(other, email)
    response = client.patch(ME, json={"email": email.upper()})
    assert response.status_code == 200, response.text
    assert other.get(ME).status_code == 200


def test_another_accounts_email_and_an_unlisted_one_are_refused(client, db, monkeypatch):
    email, taken = new_email(), new_email()
    sign_up(second_browser(), taken)
    sign_up(client, email)
    other = second_browser()
    log_in(other, email)
    response = client.patch(
        ME, json={"email": taken.upper(), "name": "Changed", "current_password": PASSWORD})
    assert (response.status_code, code(response)) == (409, "EMAIL_TAKEN")
    monkeypatch.setattr(settings, "SIGNUP_ALLOWED", ["@college.example.com"])
    response = client.patch(ME, json={"email": new_email(), "current_password": PASSWORD})
    assert (response.status_code, code(response)) == (403, "SIGNUP_NOT_ALLOWED")
    assert account(db, email) == ("Asha", email, None)
    assert other.get(ME).status_code == 200  # a refused change logs nobody out


def test_wrong_passwords_here_count_towards_the_login_limit(client):
    email = new_email()
    sign_up(client, email)
    body = {"email": new_email(), "current_password": WRONG}
    for _ in range(service.MAX_FAILURES):
        assert client.patch(ME, json=body).status_code == 403
    response = client.patch(ME, json={**body, "current_password": PASSWORD})
    assert (response.status_code, code(response)) == (429, "TOO_MANY_ATTEMPTS")
    assert log_in(second_browser(), email).status_code == 429


@pytest.mark.parametrize("body", [
    {"name": "   "}, {"name": "x" * 51}, {"email": "not-an-email"}, {"company": "x" * 101},
    {"company": "two\nlines"}, {"password": "Sh0rt!x-and-more"},
    {"current_password": "Sh0rt!x" * 30},
])
def test_bad_details_are_refused_without_sending_the_password_back(client, body):
    sign_up(client)
    response = client.patch(ME, json=body)
    assert response.status_code == 422, response.text
    assert "Sh0rt!x" not in response.text
