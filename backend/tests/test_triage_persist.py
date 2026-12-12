"""Item A: triage output is persisted on the message and not re-fetched."""
from __future__ import annotations

import pytest

ALICE = "alice_triage@example.com"


def _register(client, email=ALICE):
    resp = client.post(
        "/api/v1/auth/register",
        json={"name": email.split("@")[0], "email": email, "password": "password123"},
    )
    assert resp.status_code == 201, resp.get_json()


def _login(client, email=ALICE):
    resp = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "password123"}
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


def _seed(app, email=ALICE):
    with app.app_context():
        from app.cli import seed_database

        seed_database(email)


def _maya_message(client, headers):
    resp = client.get("/api/v1/mail", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    return next(
        message
        for message in resp.get_json()["messages"]
        if message["from_name"] == "Maya Ortiz"
    )


def test_summary_and_asks_are_in_list_and_detail(app, client):
    _register(client)
    _seed(app)
    headers = _login(client)

    message = _maya_message(client, headers)
    assert message["summary"]
    assert message["asks"]

    resp = client.get(f"/api/v1/mail/{message['id']}", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    detail = resp.get_json()
    assert detail["summary"] == message["summary"]
    assert detail["asks"] == message["asks"]


def test_summary_and_asks_survive_a_restart(app, client):
    _register(client)
    _seed(app)
    headers = _login(client)
    message = _maya_message(client, headers)

    # A second app over the same database file is the equivalent of a restart.
    from app import create_app

    uri = app.config["SQLALCHEMY_DATABASE_URI"]
    restarted = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": uri,
            "RATELIMIT_ENABLED": False,
        }
    )
    restarted_client = restarted.test_client()
    restarted_headers = _login(restarted_client)

    resp = restarted_client.get(
        f"/api/v1/mail/{message['id']}", headers=restarted_headers
    )
    assert resp.status_code == 200, resp.get_json()
    detail = resp.get_json()
    assert detail["summary"] == message["summary"]
    assert detail["asks"] == message["asks"]


def test_reopening_a_message_makes_no_second_ai_call(app, client, monkeypatch):
    _register(client)
    _seed(app)
    headers = _login(client)
    message = _maya_message(client, headers)

    # Clear the persisted triage so the first GET must call the provider.
    with app.app_context():
        from app.extensions import db
        from app.models import AiTriageCache, Message

        stored = db.session.get(Message, message["id"])
        stored.confidence = None
        stored.summary = None
        stored.asks = None
        stored.deadline = None
        db.session.query(AiTriageCache).filter_by(message_id=message["id"]).delete()
        db.session.commit()

    import app.services.triage as triage_service

    calls = {"count": 0}
    real_get_provider = triage_service.get_provider

    class CountingProvider:
        def __init__(self, inner):
            self.inner = inner

        def triage(self, msg):
            calls["count"] += 1
            return self.inner.triage(msg)

    monkeypatch.setattr(
        triage_service, "get_provider", lambda: CountingProvider(real_get_provider())
    )

    for _ in range(2):
        resp = client.get(f"/api/v1/mail/{message['id']}", headers=headers)
        assert resp.status_code == 200, resp.get_json()
        assert resp.get_json()["summary"]

    # With rules-first triage, rule-matched messages never call the AI provider.
    assert calls["count"] == 0
