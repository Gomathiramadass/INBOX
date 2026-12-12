"""Demo login: seed-demo guard, idempotency, login and isolation."""
from __future__ import annotations

from sqlalchemy import func, select

DEMO_EMAIL = "demo_login@inboxpilot.demo"
DEMO_PASSWORD = "college-demo-pass-123"
BOB = "bob_demo@example.com"


def _configure_demo(app, email=DEMO_EMAIL, password=DEMO_PASSWORD):
    app.config.update(
        {
            "DEMO_MODE": "true",
            "DEMO_EMAIL": email,
            "DEMO_PASSWORD": password,
        }
    )


def _run_seed_demo(app):
    return app.test_cli_runner().invoke(args=["seed-demo"])


def _login(client, email, password):
    resp = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert resp.status_code == 200, resp.get_json()
    cookies, csrf = [], None
    for c in resp.headers.getlist("Set-Cookie"):
        parts = c.split(";")[0].split("=", 1)
        if len(parts) == 2:
            name, value = parts
            cookies.append(f"{name}={value}")
            if name == "csrf_access_token":
                csrf = value
    headers = {"Cookie": "; ".join(cookies)}
    if csrf:
        headers["X-CSRF-TOKEN"] = csrf
    return headers


def _seed_other_user(app, email=BOB):
    with app.app_context():
        from app.cli import seed_database

        seed_database(email)


def test_seed_demo_refuses_without_demo_mode(app):
    app.config["DEMO_MODE"] = "false"
    result = _run_seed_demo(app)
    assert result.exit_code != 0
    assert "DEMO_MODE" in result.output

    with app.app_context():
        from app.extensions import db
        from app.models import User

        assert db.session.query(User).count() == 0


def test_seed_demo_requires_a_password(app):
    app.config.update({"DEMO_MODE": "true", "DEMO_EMAIL": DEMO_EMAIL, "DEMO_PASSWORD": ""})
    result = _run_seed_demo(app)
    assert result.exit_code != 0
    assert "DEMO_PASSWORD" in result.output


def test_seed_demo_is_idempotent(app):
    _configure_demo(app)
    first = _run_seed_demo(app)
    assert first.exit_code == 0, first.output
    second = _run_seed_demo(app)
    assert second.exit_code == 0, second.output

    with app.app_context():
        from app.extensions import db
        from app.models import Account, Message, Reminder, Settings, User

        users = (
            db.session.query(User).filter(User.email == DEMO_EMAIL).all()
        )
        assert len(users) == 1
        user = users[0]

        # Exactly the six seeded mails, and only one demo account.
        assert (
            db.session.query(func.count(Message.id))
            .filter(Message.user_id == user.id)
            .scalar()
            == 6
        )
        assert db.session.query(Account).filter_by(user_id=user.id).count() == 1

        settings = db.session.get(Settings, user.id)
        assert settings.access_level == "read_draft_send"

        # The CLI seed adds one old sent reply, so the follow-up demo exists
        # but is still created only once after two runs.
        assert (
            db.session.query(func.count(Reminder.id))
            .join(Message, Reminder.message_id == Message.id)
            .filter(Message.user_id == user.id)
            .scalar()
            == 1
        )


def test_demo_login_works_with_credentials_from_env(app, client):
    _configure_demo(app)
    assert _run_seed_demo(app).exit_code == 0

    headers = _login(client, DEMO_EMAIL, DEMO_PASSWORD)
    resp = client.get("/api/v1/auth/me", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["user"]["email"] == DEMO_EMAIL

    # The env password replaced the seed helper's placeholder.
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": DEMO_EMAIL, "password": "password123"},
    )
    assert resp.status_code == 401, resp.get_json()


def test_auth_config_is_public_and_reports_demo_mode(app, client):
    app.config.update(
        {"DEMO_MODE": "true", "DEMO_EMAIL": DEMO_EMAIL, "DEMO_PASSWORD": DEMO_PASSWORD}
    )
    resp = client.get("/api/v1/auth/config")
    assert resp.status_code == 200, resp.get_json()
    data = resp.get_json()
    assert data["demo_mode"] is True
    assert data["demo_email"] == DEMO_EMAIL
    assert "password" not in data

    app.config["DEMO_MODE"] = "false"
    data = client.get("/api/v1/auth/config").get_json()
    assert data["demo_mode"] is False
    assert "demo_email" not in data


def test_demo_user_cannot_read_another_users_data(app, client):
    _configure_demo(app)
    assert _run_seed_demo(app).exit_code == 0
    _seed_other_user(app)

    with app.app_context():
        from app.extensions import db
        from app.models import Message, User

        bob_id = db.session.execute(
            select(User.id).filter_by(email=BOB)
        ).scalar_one()
        bob_message_id = db.session.execute(
            select(Message.id).filter(Message.user_id == bob_id)
        ).scalars().first()
        assert bob_message_id

    headers = _login(client, DEMO_EMAIL, DEMO_PASSWORD)

    resp = client.get(f"/api/v1/mail/{bob_message_id}", headers=headers)
    assert resp.status_code == 404, resp.get_json()

    resp = client.post(f"/api/v1/mail/{bob_message_id}/slots", headers=headers)
    assert resp.status_code == 404, resp.get_json()

    # The demo inbox itself is still visible.
    resp = client.get("/api/v1/mail", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    assert len(resp.get_json()["messages"]) == 6


def test_normal_register_and_login_still_work(app, client):
    email = "normal_user@example.com"
    resp = client.post(
        "/api/v1/auth/register",
        json={"name": "Normal", "email": email, "password": "password123"},
    )
    assert resp.status_code == 201, resp.get_json()

    fresh = app.test_client()
    headers = _login(fresh, email, "password123")
    resp = fresh.get("/api/v1/auth/me", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["user"]["email"] == email
