"""Step 2 tests: seed/triage lanes, user isolation, undo, SSE."""
from __future__ import annotations

from app.extensions import db
from app.models import User, Settings, Account, Thread, Message
from argon2 import PasswordHasher
from datetime import datetime, timezone, timedelta


DEMO_EMAILS = [
    {"category": 0, "from_name": "Maya Ortiz", "from_email": "maya@client.com",
     "subject": "Q3 contract renewal", "snippet": "Maya needs the signed renewal by Friday and asks about a 5% discount.",
     "summary": "Maya needs the signed renewal by Friday and asks about a 5% discount."},
    {"category": 1, "from_name": "Dev Patel", "from_email": "dev@company.com",
     "subject": "Can we move Thursday?", "snippet": "Dev wants to move the launch review to Thursday.",
     "summary": "Dev wants to move the launch review to Thursday."},
    {"category": 1, "from_name": "Lena Fischer", "from_email": "lena@vendor.com",
     "subject": "Invoice 4021 question", "snippet": "Lena asks whether invoice 4021 is shown before tax.",
     "summary": "Lena asks whether invoice 4021 is shown before tax."},
    {"category": 2, "from_name": "Stripe", "from_email": "receipts@stripe.com",
     "subject": "Your payout is on its way", "snippet": "A payout was initiated to your bank. No action needed.",
     "summary": "A payout was initiated to your bank. No action needed."},
    {"category": 3, "from_name": "Product Weekly", "from_email": "newsletter@productweekly.com",
     "subject": "Ten launches you missed", "snippet": "Newsletter digest. Nothing to act on.",
     "summary": "Newsletter digest. Nothing to act on."},
    {"category": 4, "from_name": "Office Admin", "from_email": "admin@office.com",
     "subject": "Friday lunch poll", "snippet": "Optional lunch poll.",
     "summary": "Optional lunch poll."},
]


def _create_user(app, email="alice@example.com"):
    """Create a user directly via ORM, with seeded demo mail."""
    ph = PasswordHasher()
    with app.app_context():
        user = User(
            email=email, name=email.split("@")[0],
            password_hash=ph.hash("password123"),
        )
        db.session.add(user)
        db.session.flush()
        db.session.add(Settings(user_id=user.id, access_level="read_draft"))
        account = Account(user_id=user.id, provider="demo", email=email, status="active")
        db.session.add(account)
        db.session.flush()
        thread = Thread(account_id=account.id, subject="Demo inbox",
                        last_message_at=datetime.now(timezone.utc))
        db.session.add(thread)
        db.session.flush()
        now = datetime.now(timezone.utc)
        for em in DEMO_EMAILS:
            received = now + timedelta(hours=em.get("received_offset", 0))
            msg = Message(
                thread_id=thread.id, user_id=user.id,
                from_name=em["from_name"], from_email=em["from_email"],
                snippet=em["snippet"], category=em["category"],
                confidence=0.9, received_at=received, archived=False,
            )
            db.session.add(msg)
        db.session.commit()
        return user.id


def _login(client, email, password="password123"):
    """Log in via test client (cookies stored in client jar). Return CSRF headers."""
    resp = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert resp.status_code == 200, resp.get_json()
    csrf = None
    for c in resp.headers.getlist("Set-Cookie"):
        parts = c.split(";")[0].split("=", 1)
        if len(parts) == 2 and parts[0] == "csrf_access_token":
            csrf = parts[1]
    headers = {}
    if csrf:
        headers["X-CSRF-TOKEN"] = csrf
    return headers


# ── Tests ─────────────────────────────────────────────────────────────

def test_seed_loads_six_emails_with_correct_lane_counts(app, client):
    """After seeding, lane_counts must be [1, 2, 1, 1, 1]."""
    _create_user(app, "alice@example.com")
    headers = _login(client, "alice@example.com")
    resp = client.get("/api/v1/mail", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    data = resp.get_json()
    assert data["lane_counts"] == [1, 2, 1, 1, 1], data["lane_counts"]
    assert len(data["messages"]) == 6


def test_seed_message_categories_match_e_array(app, client):
    """Each seeded message lands in its intended lane from the E array."""
    _create_user(app, "alice2@example.com")
    headers = _login(client, "alice2@example.com")
    resp = client.get("/api/v1/mail", headers=headers)
    data = resp.get_json()
    expected = {
        "Maya Ortiz": 0, "Dev Patel": 1, "Lena Fischer": 1,
        "Stripe": 2, "Product Weekly": 3, "Office Admin": 4,
    }
    assert len(data["messages"]) == 6
    for m in data["messages"]:
        assert m["category"] == expected[m["from_name"]], (
            f"{m['from_name']}: expected {expected[m['from_name']]}, got {m['category']}"
        )


def test_sent_mail_has_own_count_and_never_inflates_lanes(app, client):
    """Sent mail gets its own count/page and never enters the received lanes."""
    user_id = _create_user(app, "sender@example.com")
    with app.app_context():
        account = Account.query.filter_by(user_id=user_id).first()
        thread = Thread.query.filter_by(account_id=account.id).first()
        db.session.add(Message(
            thread_id=thread.id, user_id=user_id, account_id=account.id,
            from_name="You", from_email="sender@example.com",
            snippet="Sent body", body_text="Sent body", category=0,
            received_at=datetime.now(timezone.utc), archived=False,
            direction="sent",
        ))
        db.session.commit()

    headers = _login(client, "sender@example.com")
    data = client.get("/api/v1/mail", headers=headers).get_json()
    assert data["lane_counts"] == [1, 2, 1, 1, 1], data["lane_counts"]
    assert data["sent_count"] == 1
    assert len(data["messages"]) == 6
    assert all(m["direction"] == "received" for m in data["messages"])

    sent = client.get("/api/v1/mail?direction=sent", headers=headers).get_json()
    assert sent["sent_count"] == 1
    assert len(sent["messages"]) == 1
    assert sent["messages"][0]["direction"] == "sent"


def test_isolation_get_message(app, client):
    """User B gets 404 for user A's message id."""
    _create_user(app, "alice3@example.com")
    _create_user(app, "bob3@example.com")
    client_a = app.test_client()
    client_b = app.test_client()
    headers_a = _login(client_a, "alice3@example.com")
    headers_b = _login(client_b, "bob3@example.com")

    resp = client_a.get("/api/v1/mail", headers=headers_a)
    alice_msgs = resp.get_json()["messages"]
    assert len(alice_msgs) == 6
    msg_id = alice_msgs[0]["id"]

    resp = client_b.get(f"/api/v1/mail/{msg_id}", headers=headers_b)
    assert resp.status_code == 404, resp.get_json()


def test_isolation_reclassify(app, client):
    _create_user(app, "alice4@example.com")
    _create_user(app, "bob4@example.com")
    client_a = app.test_client()
    client_b = app.test_client()
    headers_a = _login(client_a, "alice4@example.com")
    headers_b = _login(client_b, "bob4@example.com")

    resp = client_a.get("/api/v1/mail", headers=headers_a)
    msg_id = resp.get_json()["messages"][0]["id"]

    resp = client_b.post(
        f"/api/v1/mail/{msg_id}/reclassify",
        json={"category": 0},
        headers=headers_b,
    )
    assert resp.status_code == 404, resp.get_json()


def test_isolation_archive(app, client):
    _create_user(app, "alice5@example.com")
    _create_user(app, "bob5@example.com")
    client_a = app.test_client()
    client_b = app.test_client()
    headers_a = _login(client_a, "alice5@example.com")
    headers_b = _login(client_b, "bob5@example.com")

    resp = client_a.get("/api/v1/mail", headers=headers_a)
    msg_id = resp.get_json()["messages"][0]["id"]

    resp = client_b.post(
        f"/api/v1/mail/{msg_id}/archive", headers=headers_b
    )
    assert resp.status_code == 404, resp.get_json()


def test_isolation_snooze(app, client):
    _create_user(app, "alice6@example.com")
    _create_user(app, "bob6@example.com")
    client_a = app.test_client()
    client_b = app.test_client()
    headers_a = _login(client_a, "alice6@example.com")
    headers_b = _login(client_b, "bob6@example.com")

    resp = client_a.get("/api/v1/mail", headers=headers_a)
    msg_id = resp.get_json()["messages"][0]["id"]

    resp = client_b.post(
        f"/api/v1/mail/{msg_id}/snooze",
        json={"until": "2026-12-20T10:00:00Z"},
        headers=headers_b,
    )
    assert resp.status_code == 404, resp.get_json()


def test_isolation_undo_with_foreign_token(app, client):
    """User B using user A's undo token gets 404."""
    _create_user(app, "alice7@example.com")
    _create_user(app, "bob7@example.com")
    client_a = app.test_client()
    client_b = app.test_client()
    headers_a = _login(client_a, "alice7@example.com")
    headers_b = _login(client_b, "bob7@example.com")

    resp = client_a.get("/api/v1/mail", headers=headers_a)
    msg_id = resp.get_json()["messages"][0]["id"]

    resp = client_a.post(f"/api/v1/mail/{msg_id}/archive", headers=headers_a)
    assert resp.status_code == 200
    undo_token = resp.get_json()["undo_token"]

    resp = client_b.post("/api/v1/mail/undo", json={"undo_token": undo_token}, headers=headers_b)
    assert resp.status_code == 404, resp.get_json()


def test_undo_within_window(app, client):
    """Undo within 8 seconds restores the message."""
    _create_user(app, "alice8@example.com")
    headers = _login(client, "alice8@example.com")

    resp = client.get("/api/v1/mail", headers=headers)
    msg_id = resp.get_json()["messages"][0]["id"]

    resp = client.post(f"/api/v1/mail/{msg_id}/archive", headers=headers)
    assert resp.status_code == 200
    undo_token = resp.get_json()["undo_token"]

    resp = client.get("/api/v1/mail", headers=headers)
    assert len(resp.get_json()["messages"]) == 5

    resp = client.post("/api/v1/mail/undo", json={"undo_token": undo_token}, headers=headers)
    assert resp.status_code == 200, resp.get_json()

    resp = client.get("/api/v1/mail", headers=headers)
    assert len(resp.get_json()["messages"]) == 6


def test_sse_stream_emits_connected_event(app, client):
    _create_user(app, "alice9@example.com")
    headers = _login(client, "alice9@example.com")

    resp = client.get("/api/v1/mail/stream", headers=headers)
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers.get("Content-Type", "")
    first_chunk = next(resp.response)
    assert b"connected" in first_chunk
    resp.close()


def test_sse_stream_requires_auth(client):
    resp = client.get("/api/v1/mail/stream")
    assert resp.status_code == 401
