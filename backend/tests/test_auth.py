"""Step 1 tests: auth and settings."""
from __future__ import annotations


def _register(client, email="alice@example.com", name="Alice", password="password123"):
    return client.post(
        "/api/v1/auth/register",
        json={"name": name, "email": email, "password": password},
    )


def _login(client, email="alice@example.com", password="password123"):
    resp = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    # Extract CSRF token from cookie for subsequent state-changing requests
    cookies = resp.headers.getlist("Set-Cookie")
    for c in cookies:
        if c.startswith("csrf_access_token="):
            token = c.split("csrf_access_token=")[1].split(";")[0]
            client.environ_base["HTTP_X_CSRF_TOKEN"] = token
            break
    return resp


def _csrf_token(resp):
    for c in resp.headers.getlist("Set-Cookie"):
        if c.startswith("csrf_access_token="):
            return c.split("=", 1)[1].split(";")[0]
    return None


def test_register_creates_user_and_settings(client):
    resp = _register(client)
    assert resp.status_code == 201, resp.get_json()
    body = resp.get_json()
    assert body["user"]["email"] == "alice@example.com"
    assert body["user"]["name"] == "Alice"
    assert body["settings"]["access_level"] == "read_draft"


def test_register_duplicate_email_rejected(client):
    _register(client)
    resp = _register(client)
    assert resp.status_code == 409, resp.get_json()
    assert resp.get_json()["error"]["code"] == "email_exists"


def test_register_invalid_email(client):
    resp = client.post(
        "/api/v1/auth/register",
        json={"name": "Bob", "email": "not-an-email", "password": "password123"},
    )
    assert resp.status_code == 400, resp.get_json()


def test_register_short_password(client):
    resp = client.post(
        "/api/v1/auth/register",
        json={"name": "Bob", "email": "bob@example.com", "password": "short"},
    )
    assert resp.status_code == 400, resp.get_json()


def test_login_returns_user_and_cookie(client):
    _register(client)
    resp = _login(client)
    assert resp.status_code == 200, resp.get_json()
    # httpOnly cookie should be set
    cookies = resp.headers.getlist("Set-Cookie")
    cookie_str = "; ".join(cookies)
    assert "access_token_cookie=" in cookie_str
    assert "HttpOnly" in cookie_str
    assert "SameSite=Lax" in cookie_str


def test_login_and_session_hint_survive_browser_restart(client):
    """Reloads and browser restarts must not fall back to the login modal."""
    _register(client)
    resp = _login(client)
    cookies = resp.headers.getlist("Set-Cookie")
    access = next(c for c in cookies if c.startswith("access_token_cookie="))
    hint = next(c for c in cookies if c.startswith("ip_session="))
    # The JWT cookie is persistent (flask-jwt-extended uses a 1-year max-age
    # for non-session cookies), so a browser restart keeps the user signed in.
    assert "Max-Age=31540000" in access
    assert "Max-Age=2592000" in hint  # 30-day UI hint, matching token lifetime
    assert "HttpOnly" not in hint


def test_wrong_password_rejected(client):
    _register(client, password="password123")
    resp = _login(client, password="wrongpassword")
    assert resp.status_code == 401, resp.get_json()
    assert resp.get_json()["error"]["code"] == "invalid_credentials"


def test_me_returns_current_user(client):
    _register(client)
    _login(client)
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["user"]["email"] == "alice@example.com"


def test_me_exposes_csrf_token_matching_cookie(client):
    _register(client)
    login = _login(client)
    cookie_token = _csrf_token(login)
    assert cookie_token

    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 200
    assert resp.get_json()["csrf_token"] == cookie_token


def test_missing_csrf_header_returns_structured_error(client):
    _register(client)
    _login(client)
    client.environ_base.pop("HTTP_X_CSRF_TOKEN", None)

    resp = client.patch("/api/v1/settings", json={"learn_style": True})
    assert resp.status_code == 401, resp.get_json()
    body = resp.get_json()
    assert body["error"]["code"] == "csrf_failed"
    assert "security token" in body["error"]["message"].lower()


def test_wrong_csrf_header_returns_structured_error(client):
    _register(client)
    _login(client)
    client.environ_base["HTTP_X_CSRF_TOKEN"] = "not-the-real-token"

    resp = client.post("/api/v1/auth/logout")
    assert resp.status_code == 401, resp.get_json()
    assert resp.get_json()["error"]["code"] == "csrf_failed"


def test_logout_clears_cookie(client):
    _register(client)
    _login(client)
    resp = client.post("/api/v1/auth/logout")
    assert resp.status_code == 200, resp.get_json()
    cookies = resp.headers.getlist("Set-Cookie")
    cookie_str = "; ".join(cookies)
    assert "access_token_cookie=" in cookie_str
    assert "expires=thu, 01 jan 1970" in cookie_str.lower()


def test_me_without_cookie_returns_401(client):
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401
    body = resp.get_json()
    assert body["error"]["code"] == "unauthorized"
    assert body["error"]["message"]


def test_settings_get_and_patch(client):
    _register(client)
    _login(client)

    # GET settings
    resp = client.get("/api/v1/settings")
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["access_level"] == "read_draft"
    assert resp.get_json()["user_name"] == "Alice"

    # PATCH settings
    resp = client.patch(
        "/api/v1/settings",
        json={"access_level": "read_draft_send", "reduce_motion": True, "name": "Kothaa"},
    )
    assert resp.status_code == 200, resp.get_json()
    body = resp.get_json()
    assert body["access_level"] == "read_draft_send"
    assert body["reduce_motion"] is True
    assert body["user_name"] == "Kothaa"

    # The name change persists and rejects blanks.
    assert client.get("/api/v1/settings").get_json()["user_name"] == "Kothaa"
    resp = client.patch("/api/v1/settings", json={"name": "   "})
    assert resp.status_code == 400, resp.get_json()
