"""Item B: mock calendar slots, access gates, confirm-only event creation."""
from __future__ import annotations

from sqlalchemy import select

ALICE = "alice_slots@example.com"
BOB = "bob_slots@example.com"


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


def _set_level(app, email, level):
    from app.extensions import db
    from app.models import Settings, User

    with app.app_context():
        user = db.session.execute(select(User).filter_by(email=email)).scalar_one()
        settings = db.session.get(Settings, user.id)
        settings.access_level = level
        db.session.commit()


def _setup(app, client, level="read_draft_send"):
    _seed(app, ALICE)
    _set_level(app, ALICE, level)
    headers = _login(client, ALICE)
    resp = client.get("/api/v1/mail", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    message_id = resp.get_json()["messages"][0]["id"]
    return headers, message_id


def _slots(client, headers, message_id):
    resp = client.post(f"/api/v1/mail/{message_id}/slots", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()["slots"]


def test_slots_require_read_draft(app, client):
    headers, message_id = _setup(app, client, level="read_only")
    resp = client.post(f"/api/v1/mail/{message_id}/slots", headers=headers)
    assert resp.status_code == 403, resp.get_json()
    assert resp.get_json()["error"]["code"] == "access_denied"


def test_send_options_and_confirm_require_read_draft_send(app, client):
    headers, message_id = _setup(app, client, level="read_draft")
    slots = _slots(client, headers, message_id)

    resp = client.post(
        f"/api/v1/slots/{slots[0]['id']}/send-options", headers=headers
    )
    assert resp.status_code == 403, resp.get_json()

    resp = client.post(f"/api/v1/slots/{slots[0]['id']}/confirm", headers=headers)
    assert resp.status_code == 403, resp.get_json()


def test_slots_returns_ranked_proposals_with_both_timezones(app, client):
    headers, message_id = _setup(app, client)
    slots = _slots(client, headers, message_id)

    assert 1 <= len(slots) <= 3
    first = slots[0]
    for key in (
        "id",
        "start",
        "end",
        "tz",
        "contact_tz",
        "contact_start",
        "contact_end",
        "day",
        "time",
    ):
        assert key in first, key

    with app.app_context():
        from app.extensions import db
        from app.models import SlotProposal

        stored = (
            db.session.query(SlotProposal)
            .filter(SlotProposal.message_id == message_id)
            .all()
        )
        assert len(stored) == len(slots)


def test_foreign_message_and_slot_return_404(app, client):
    headers_a, message_id = _setup(app, client)
    slots = _slots(client, headers_a, message_id)
    slot_id = slots[0]["id"]

    client_app = app.test_client()
    _register(client_app, BOB)
    client_b = app.test_client()
    headers_b = _login(client_b, BOB)

    assert (
        client_b.post(f"/api/v1/mail/{message_id}/slots", headers=headers_b).status_code
        == 404
    )
    assert (
        client_b.post(
            f"/api/v1/slots/{slot_id}/send-options", headers=headers_b
        ).status_code
        == 404
    )
    assert (
        client_b.post(f"/api/v1/slots/{slot_id}/confirm", headers=headers_b).status_code
        == 404
    )


def test_send_options_queues_draft_and_creates_no_event(app, client):
    headers, message_id = _setup(app, client)
    slot_id = _slots(client, headers, message_id)[0]["id"]

    resp = client.post(f"/api/v1/slots/{slot_id}/send-options", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    data = resp.get_json()
    assert data["draft_id"]
    assert data["undo_token"]

    with app.app_context():
        from app.extensions import db
        from app.models import CalendarEvent, Draft, PendingSend

        assert db.session.query(CalendarEvent).count() == 0
        assert db.session.get(Draft, data["draft_id"]).status == "queued"
        pending = db.session.get(PendingSend, data["undo_token"])
        assert pending is not None and pending.cancelled is False

    # The normal undo endpoint still works for a scheduled reply.
    resp = client.post(f"/api/v1/drafts/{data['draft_id']}/undo", headers=headers)
    assert resp.status_code == 200, resp.get_json()

    with app.app_context():
        from app.extensions import db
        from app.jobs import send_pending
        from app.models import Draft, Outbox, PendingSend

        assert db.session.get(PendingSend, data["undo_token"]).cancelled is True
        assert db.session.get(Draft, data["draft_id"]).status == "edited"
        send_pending(app, data["undo_token"])
        assert db.session.query(Outbox).count() == 0


def test_confirm_creates_event_and_approval_audit(app, client):
    headers, message_id = _setup(app, client)
    slot_id = _slots(client, headers, message_id)[0]["id"]

    resp = client.post(f"/api/v1/slots/{slot_id}/confirm", headers=headers)
    assert resp.status_code == 201, resp.get_json()
    event = resp.get_json()["event"]
    assert event["start"] and event["end"]
    assert "Maya Ortiz" in (event["attendees"] or "")

    with app.app_context():
        from app.extensions import db
        from app.models import ActivityLog, CalendarEvent, SlotProposal, User

        assert db.session.query(CalendarEvent).count() == 1
        assert db.session.get(SlotProposal, slot_id).chosen is True

        user_id = db.session.execute(
            select(User.id).filter_by(email=ALICE)
        ).scalar_one()
        actions = [
            row.action
            for row in db.session.query(ActivityLog)
            .filter_by(user_id=user_id)
            .all()
        ]
        assert "calendar_event_created" in actions
