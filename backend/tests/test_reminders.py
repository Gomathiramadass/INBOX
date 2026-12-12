"""Item C: hourly no-reply reminders, created once and user-scoped."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

ALICE = "alice_reminders@example.com"
BOB = "bob_reminders@example.com"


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


def _seed(app, email, followup=False):
    with app.app_context():
        from app.cli import seed_database

        seed_database(email, include_followup=followup)


def test_followup_is_created_once(app, client):
    _register(client, ALICE)
    _seed(app, ALICE, followup=True)

    with app.app_context():
        from app.extensions import db
        from app.jobs.reminders import check_followups_for_user
        from app.models import Reminder, User

        user_id = db.session.execute(
            select(User.id).filter_by(email=ALICE)
        ).scalar_one()
        assert db.session.query(Reminder).count() == 1

        assert check_followups_for_user(user_id) == []
        assert db.session.query(Reminder).count() == 1


def test_hourly_job_creates_reminder_for_old_sent_mail(app, client):
    _register(client, ALICE)
    _seed(app, ALICE)

    with app.app_context():
        from app.extensions import db
        from app.models import Draft, Message, Outbox

        message = (
            db.session.query(Message)
            .filter(Message.from_email == "maya@client.com")
            .first()
        )
        sent_at = datetime.now(timezone.utc) - timedelta(days=6)
        draft = Draft(
            message_id=message.id,
            user_id=message.user_id,
            body="Checking in",
            status="sent",
            version=1,
            created_at=sent_at,
        )
        db.session.add(draft)
        db.session.flush()
        db.session.add(
            Outbox(
                user_id=message.user_id,
                draft_id=draft.id,
                to=message.from_email,
                subject="Re: Q3 contract renewal",
                body="Checking in",
                created_at=sent_at,
            )
        )
        db.session.commit()

    from app.jobs.reminders import check_followups

    check_followups(app)

    with app.app_context():
        from app.extensions import db
        from app.models import Reminder

        assert db.session.query(Reminder).count() == 1


def test_reminders_are_user_scoped_and_part_of_the_digest(app, client):
    _register(client, ALICE)
    _seed(app, ALICE, followup=True)
    headers = _login(client, ALICE)

    resp = client.get("/api/v1/reminders", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    reminders = resp.get_json()["reminders"]
    assert len(reminders) == 1
    assert reminders[0]["type"] == "no_reply"
    assert reminders[0]["subject"] == "Q3 contract renewal"

    digest = client.get("/api/v1/digest", headers=headers).get_json()
    assert any("Maya Ortiz" in item for item in digest["followups"])

    # Bob has no sent mail, so he sees none of Alice's reminders.
    client_b = app.test_client()
    _register(client_b, BOB)
    _seed(app, BOB)
    headers_b = _login(client_b, BOB)
    assert (
        client_b.get("/api/v1/reminders", headers=headers_b).get_json()["reminders"]
        == []
    )
