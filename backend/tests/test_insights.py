"""Step 4 tests: activity, insights, digest, export, delete-everything."""
from __future__ import annotations

import json

from sqlalchemy import func, select

ALICE = "alice_insights@example.com"
BOB = "bob_insights@example.com"


def _register(client, email):
    resp = client.post(
        "/api/v1/auth/register",
        json={"name": email.split("@")[0], "email": email, "password": "password123"},
    )
    assert resp.status_code == 201, resp.get_json()


def _login(client, email):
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


def _seed(app, email):
    with app.app_context():
        from app.cli import seed_database

        seed_database(email)


def test_activity_log_records_user_actions(app, client):
    client_b = app.test_client()
    _register(client, ALICE)
    _register(client_b, BOB)
    alice = _login(client, ALICE)
    bob = _login(client_b, BOB)

    resp = client.patch(
        "/api/v1/settings", json={"learn_style": True}, headers=alice
    )
    assert resp.status_code == 200

    resp = client.get("/api/v1/activity", headers=alice)
    assert resp.status_code == 200
    actions = [row["action"] for row in resp.get_json()["activity"]]
    assert "settings_changed" in actions

    # Bob sees his own log only, never Alice's.
    bob_actions = [
        row["action"]
        for row in client_b.get("/api/v1/activity", headers=bob).get_json()["activity"]
    ]
    assert "settings_changed" not in bob_actions


def test_insights_shape_and_validation(app, client):
    _register(client, ALICE)
    _seed(app, ALICE)
    headers = _login(client, ALICE)

    resp = client.get("/api/v1/insights?range=7", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    body = resp.get_json()
    for key in ("hours_saved", "median_reply", "draft_acceptance", "series", "note"):
        assert key in body
    assert len(body["series"]) == 7
    assert all(isinstance(n, int) for n in body["series"])
    assert body["series"][-1] >= 1  # seeded mail arrived today

    resp = client.get("/api/v1/insights?range=30", headers=headers)
    assert resp.status_code == 200
    assert len(resp.get_json()["series"]) == 30

    resp = client.get("/api/v1/insights?range=13", headers=headers)
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "invalid_range"


def test_digest_lists_urgent_and_followups(app, client):
    _register(client, ALICE)
    _seed(app, ALICE)
    headers = _login(client, ALICE)

    resp = client.get("/api/v1/digest", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    body = resp.get_json()
    assert set(body) >= {"urgent", "meetings", "followups", "generated_at"}
    assert any("Maya Ortiz" in item for item in body["urgent"])

    # Suggested tasks show up as follow-ups.
    client.post(
        "/api/v1/tasks", json={"title": "Send the signed contract"}, headers=headers
    )
    body = client.get("/api/v1/digest", headers=headers).get_json()
    assert "Send the signed contract" in body["followups"]


def test_digest_job_logs_for_each_user(app, client):
    _register(client, ALICE)
    _seed(app, ALICE)
    with app.app_context():
        from app.extensions import db
        from app.models import User

        user_id = db.session.execute(
            select(User.id).filter_by(email=ALICE)
        ).scalar_one()

    from app.jobs.digest import build_digests

    build_digests(app)

    with app.app_context():
        from app.extensions import db
        from app.models import ActivityLog

        actions = [
            row.action
            for row in db.session.execute(
                select(ActivityLog).filter_by(user_id=user_id)
            ).scalars()
        ]
        assert "digest_built" in actions


def test_export_returns_attachment(app, client):
    _register(client, ALICE)
    _seed(app, ALICE)
    headers = _login(client, ALICE)

    resp = client.post("/api/v1/settings/export", headers=headers)
    assert resp.status_code == 200
    assert resp.headers["Content-Type"].startswith("application/json")
    assert "attachment" in resp.headers["Content-Disposition"]
    payload = json.loads(resp.get_data(as_text=True))
    assert payload["user"]["email"] == ALICE
    assert len(payload["messages"]) == 6
    assert payload["settings"]["access_level"] == "read_draft"


def test_delete_requires_matching_email_and_scopes_to_user(app, client):
    client_b = app.test_client()
    _register(client, ALICE)
    _register(client_b, BOB)
    _seed(app, ALICE)
    _seed(app, BOB)
    alice = _login(client, ALICE)
    bob = _login(client_b, BOB)

    resp = client.delete(
        "/api/v1/settings/data", json={"confirm_email": "wrong@example.com"}, headers=alice
    )
    assert resp.status_code == 400
    assert resp.get_json()["error"]["code"] == "confirm_email_mismatch"

    resp = client.delete(
        "/api/v1/settings/data", json={"confirm_email": ALICE}, headers=alice
    )
    assert resp.status_code == 200
    assert resp.get_json()["message"] == "Everything was removed."

    with app.app_context():
        from app.extensions import db
        from app.models import Account, Message, Settings, User

        assert db.session.execute(
            select(User).filter_by(email=ALICE)
        ).scalar_one_or_none() is None
        # Bob is untouched.
        bob_user = db.session.execute(
            select(User).filter_by(email=BOB)
        ).scalar_one()
        assert db.session.get(Settings, bob_user.id) is not None
        assert (
            db.session.execute(
                select(func.count(Message.id)).where(Message.user_id == bob_user.id)
            ).scalar()
            == 6
        )
        assert (
            db.session.execute(
                select(func.count(Account.id)).where(Account.user_id == bob_user.id)
            ).scalar()
            == 1
        )

    # Bob can still use the API normally.
    assert client_b.get("/api/v1/mail", headers=bob).status_code == 200
