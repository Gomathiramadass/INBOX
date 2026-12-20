"""Step 3 tests: draft creation, editing, approval gate, 8s undo, outbox, isolation."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from argon2 import PasswordHasher
from sqlalchemy import select

ALICE = "alice_drafts@example.com"
BOB = "bob_drafts@example.com"


def _create_user(app, email):
    from app.extensions import db
    from app.models import Account, Settings, User

    with app.app_context():
        user = User(
            email=email,
            name=email.split("@")[0],
            password_hash=PasswordHasher().hash("password123"),
        )
        db.session.add(user)
        db.session.flush()
        db.session.add(Settings(user_id=user.id, access_level="read_draft"))
        db.session.add(
            Account(user_id=user.id, provider="demo", email=email, status="active")
        )
        db.session.commit()
        return user.id


def _seed_demo(app, email):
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


def _login(client, email, password="password123"):
    resp = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert resp.status_code == 200, resp.get_json()
    cookie_parts = []
    csrf = None
    for c in resp.headers.getlist("Set-Cookie"):
        parts = c.split(";")[0].split("=", 1)
        if len(parts) == 2:
            name, value = parts
            cookie_parts.append(f"{name}={value}")
            if name == "csrf_access_token":
                csrf = value
    headers = {"Cookie": "; ".join(cookie_parts)}
    if csrf:
        headers["X-CSRF-TOKEN"] = csrf
    return headers


def _first_message_id(client, headers):
    resp = client.get("/api/v1/mail", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()["messages"][0]["id"]


def _create_draft(client, headers, message_id, style="default"):
    resp = client.post(
        f"/api/v1/mail/{message_id}/drafts",
        json={"style": style},
        headers=headers,
    )
    assert resp.status_code == 202, resp.get_json()
    return resp.get_json()["draft_id"]


def _setup_alice(app, client, level="read_draft"):
    _seed_demo(app, ALICE)
    _set_level(app, ALICE, level)
    headers = _login(client, ALICE)
    message_id = _first_message_id(client, headers)
    return headers, message_id


def _outbox_rows(app):
    from app.extensions import db
    from app.models import Outbox

    with app.app_context():
        return db.session.execute(select(Outbox)).scalars().all()


def _utc(value):
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


# ── Draft creation + polling ──────────────────────────────────────────

def test_create_draft_returns_202_and_polls_to_proposed(app, client):
    headers, message_id = _setup_alice(app, client)

    resp = client.post(
        f"/api/v1/mail/{message_id}/drafts",
        json={"style": "short"},
        headers=headers,
    )
    assert resp.status_code == 202, resp.get_json()
    draft_id = resp.get_json()["draft_id"]
    assert draft_id

    resp = client.get(f"/api/v1/drafts/{draft_id}", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    draft = resp.get_json()
    assert draft["status"] == "proposed"
    assert draft["body"]
    assert "Hi" in draft["body"]
    # The sign-off comes from the signed-in user, never a hardcoded persona.
    assert "Sam" not in draft["body"]
    assert draft["body"].rstrip().endswith("alice_drafts")
    assert draft["message_id"] == message_id

    # GET /mail/<id> surfaces the current draft id.
    resp = client.get(f"/api/v1/mail/{message_id}", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["draft_id"] == draft_id


def test_patch_draft_saves_user_edits(app, client):
    headers, message_id = _setup_alice(app, client)
    draft_id = _create_draft(client, headers, message_id)

    resp = client.patch(
        f"/api/v1/drafts/{draft_id}",
        json={"body": "Hi Maya,\n\nSigned copy goes out Thursday.\n\nBest,\nSam"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.get_json()
    draft = resp.get_json()
    assert draft["status"] == "edited"
    assert draft["version"] == 2
    assert "Signed copy goes out Thursday" in draft["body"]

    resp = client.get(f"/api/v1/drafts/{draft_id}", headers=headers)
    assert resp.get_json()["body"] == draft["body"]


# ── Approval gate ─────────────────────────────────────────────────────

def test_create_draft_forbidden_for_read_only(app, client):
    headers, message_id = _setup_alice(app, client, level="read_only")
    resp = client.post(
        f"/api/v1/mail/{message_id}/drafts",
        json={"style": "default"},
        headers=headers,
    )
    assert resp.status_code == 403, resp.get_json()
    assert resp.get_json()["error"]["code"] == "access_denied"


@pytest.mark.parametrize("level", ["read_only", "read_draft"])
def test_send_forbidden_below_read_draft_send(app, client, level):
    headers, message_id = _setup_alice(app, client)
    draft_id = _create_draft(client, headers, message_id)

    _set_level(app, ALICE, level)
    resp = client.post(f"/api/v1/drafts/{draft_id}/send", headers=headers)
    assert resp.status_code == 403, resp.get_json()
    assert resp.get_json()["error"]["code"] == "access_denied"


# ── Send + undo ───────────────────────────────────────────────────────

def test_send_returns_8s_window_and_undo_cancels(app, client):
    from app.extensions import db
    from app.jobs import send_pending
    from app.models import Draft, PendingSend

    headers, message_id = _setup_alice(app, client, level="read_draft_send")
    draft_id = _create_draft(client, headers, message_id)

    before = datetime.now(timezone.utc)
    resp = client.post(f"/api/v1/drafts/{draft_id}/send", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    data = resp.get_json()
    assert data["undo_token"]
    send_at = datetime.fromisoformat(data["send_at"])
    assert 6 <= (send_at - before).total_seconds() <= 10

    with app.app_context():
        pending = db.session.get(PendingSend, data["undo_token"])
        assert pending is not None and not pending.cancelled
        assert db.session.get(Draft, draft_id).status == "queued"

    resp = client.post(f"/api/v1/drafts/{draft_id}/undo", headers=headers)
    assert resp.status_code == 200, resp.get_json()

    with app.app_context():
        assert db.session.get(PendingSend, data["undo_token"]).cancelled is True
        assert db.session.get(Draft, draft_id).status == "edited"

    # The delayed job must respect `cancelled` and not write to the outbox.
    send_pending(app, data["undo_token"])
    assert _outbox_rows(app) == []


def test_send_job_does_not_fire_before_deadline(app, client):
    from app.extensions import db
    from app.jobs import send_pending
    from app.models import Draft

    headers, message_id = _setup_alice(app, client, level="read_draft_send")
    draft_id = _create_draft(client, headers, message_id)
    resp = client.post(f"/api/v1/drafts/{draft_id}/send", headers=headers)
    pending_id = resp.get_json()["undo_token"]

    send_pending(app, pending_id)

    assert _outbox_rows(app) == []
    with app.app_context():
        assert db.session.get(Draft, draft_id).status == "queued"


def test_mock_draft_reads_full_body_not_only_subject():
    from app.services.ai.mock import MockProvider

    provider = MockProvider()
    result = provider.draft(
        {
            "from_name": "Praveen M",
            "subject": "Hii",
            "body": "Please prepare 20 animation poses and send the signed file by Friday.",
            "asks": ["prepare 20 animation poses", "send the signed file"],
            "deadline": "Friday",
        },
        "default",
        {"user_name": "Kothaa"},
    )
    assert "20 animation poses" in result["draft"]
    assert "signed file" in result["draft"]
    assert "Friday" in result["draft"]
    assert result["draft"].rstrip().endswith("Kothaa")


def test_mock_triage_deduplicates_repeated_asks():
    from app.services.ai.mock import MockProvider

    msg = {
        "subject": "Urgent",
        "from_name": "Gomathi R",
        "from_email": "gomathi@example.com",
        "snippet": "I need the books urgently. Please send me the books. Please send me the books.",
        "body": "I need the books urgently. Please send me the books. Please send me the books.",
    }
    asks = MockProvider().triage(msg)["asks"]
    assert asks.count("please send me the books") == 1
    assert len(asks) == len({a.lower() for a in asks})


def test_mock_draft_never_repeats_content_or_leaks_html_entities():
    """Reproduces the sent-draft bug: same 'Regarding ...' content repeated."""
    from app.services.ai.mock import MockProvider

    polluted = (
        "Hi Praveen,\n\n"
        "Thanks for your message about “Re: Urgent”. I've read through the full details you shared.\n\n"
        "You mentioned: Hi Gomathi, Thanks for your email regarding “Urgent”. "
        "Regarding please send me the books: I'll review and confirm this with you. Gomathi R\n\n"
        "Regarding regarding please send me the books: i&#39;ll review and confirm this with you: "
        "I'll review and confirm this with you.\n"
        "Regarding regarding please send me the books: i&#39;ll review and confirm this hi gomathi,: "
        "I'll review and confirm this with you.\n"
        "Regarding regarding please send me the books: i&#39;ll review and confirm this with you: "
        "I'll review and confirm this with you.\n"
        "Regarding regarding please send me the books: i&#39;ll review and confirm this with you: "
        "I'll review and confirm this with you."
    )
    result = MockProvider().draft(
        {
            "from_name": "Praveen",
            "subject": "Re: Urgent",
            "body": polluted,
            "asks": [
                "regarding please send me hi praveen,\n\nthanks for your message about “re: urgent”",
                "regarding please send me the books: i'll review and confirm this with you",
                "gomathi r\n\nregarding regarding please send me the books: i&#39;ll review and con",
                "regarding regarding please send me the books: i&#39;ll review and confirm this h",
                "regarding regarding please send me the books: i'll review and confirm this with ",
            ],
        },
        "default",
        {"user_name": "Kothaa"},
    )
    body = result["draft"]
    assert "&#39;" not in body
    assert "you mentioned" not in body.lower()
    assert "regarding regarding" not in body.lower()
    assert "i'll review and confirm this with you" not in body.lower()
    assert body.lower().count("please send me the books") == 1
    lines = [line.strip().lower() for line in body.splitlines() if line.strip()]
    assert len(lines) == len(set(lines))
    assert body.rstrip().endswith("Kothaa")


def test_draft_guard_collapses_repeated_content_and_entities():
    from app.services.draft_guard import guard_draft

    bad = (
        "Hi Praveen,\n\n"
        "Regarding regarding please send me the books: i&#39;ll review and confirm this with you.\n"
        "Regarding regarding please send me the books: i'll review and confirm this with you.\n"
        "Regarding regarding please send me the books: i'll review and confirm this with you.\n\n"
        "Thanks,\nKothaa"
    )
    result = guard_draft(bad, "Urgent", "please send me the books", bad)
    assert "&#39;" not in result["body"]
    assert "repeated_content" in result["warnings"]
    lines = [line.strip().lower() for line in result["body"].splitlines() if line.strip()]
    assert sum("please send me the books" in line for line in lines) == 1
    assert len(lines) == len(set(lines))


def test_clean_body_unescapes_entities_and_inline_quote_header():
    from app.services.body_cleaner import clean_body

    raw = (
        "Yes, I can. On Sat, Dec 12, 2026, 6:28 PM Praveen M <p@example.com> wrote:\n"
        "> quoted\n"
        "Regarding com&gt; wrote: can you reply &amp; i&#39;ll confirm"
    )
    cleaned = clean_body(raw, max_chars=2000)
    assert "Yes, I can." in cleaned
    assert "wrote:" not in cleaned
    assert "quoted" not in cleaned
    assert clean_body("We&#39;ll send &amp; confirm", max_chars=200) == "We'll send & confirm"


def test_create_draft_on_polluted_thread_has_no_repetition(app, client):
    headers, message_id = _setup_alice(app, client)
    from app.extensions import db
    from app.models import Message

    polluted = (
        "Hi Praveen,\n\n"
        "Thanks for your message about “Re: Urgent”. I've read through the full details you shared.\n\n"
        "You mentioned: Hi Gomathi, Thanks for your email regarding “Urgent”. "
        "Regarding please send me the books: I'll review and confirm this with you. Gomathi R\n\n"
        "Regarding regarding please send me the books: i&#39;ll review and confirm this with you: "
        "I'll review and confirm this with you.\n"
        "Regarding regarding please send me the books: i&#39;ll review and confirm this hi gomathi,: "
        "I'll review and confirm this with you.\n"
        "Regarding regarding please send me the books: i'll review and confirm this with you: "
        "I'll review and confirm this with you.\n\n"
        "Thanks,\nKothaa"
    )
    with app.app_context():
        msg = db.session.get(Message, message_id)
        msg.body_text = polluted
        msg.body_excerpt = polluted[:500]
        msg.snippet = polluted[:300]
        msg.asks = [
            "regarding please send me hi praveen,\n\nthanks for your message about “re: urgent”",
            "regarding please send me the books: i'll review and confirm this with you",
            "gomathi r\n\nregarding regarding please send me the books: i&#39;ll review and con",
            "regarding regarding please send me the books: i&#39;ll review and confirm this h",
            "regarding regarding please send me the books: i'll review and confirm this with ",
        ]
        db.session.commit()

    draft_id = _create_draft(client, headers, message_id)
    resp = client.get(f"/api/v1/drafts/{draft_id}", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    body = resp.get_json()["body"]
    assert "&#39;" not in body
    assert "you mentioned" not in body.lower()
    assert "regarding regarding" not in body.lower()
    assert body.lower().count("please send me the books") == 1
    lines = [line.strip().lower() for line in body.splitlines() if line.strip()]
    assert len(lines) == len(set(lines))


def test_fallback_body_signs_with_user_name():
    from types import SimpleNamespace

    from app.jobs.drafts import _fallback_body

    body = _fallback_body(SimpleNamespace(from_name="Maya Ortiz"), "Kothaa")
    assert "Hi Maya," in body
    assert body.rstrip().endswith("Best,\nKothaa")
    assert "Sam" not in body


# ── compose send + real-send scope gating ───────────────────────────

def _google_account_for(app, level="read_draft_send", scopes="https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send"):
    """Attach an active Google account to the seeded Alice user. Returns its id."""
    from app.extensions import db
    from app.models import Account, Settings, User

    with app.app_context():
        user = db.session.execute(select(User).filter_by(email=ALICE)).scalar_one()
        account = Account(
            user_id=user.id,
            provider="google",
            email="alice.drafts@gmail.com",
            status="connected",
            scopes=scopes,
        )
        db.session.add(account)
        db.session.flush()
        settings = db.session.get(Settings, user.id)
        settings.access_level = level
        settings.active_account_id = account.id
        db.session.commit()
        return account.id


def test_compose_send_rejects_invalid_recipient(app, client):
    _seed_demo(app, ALICE)
    _set_level(app, ALICE, "read_draft_send")
    headers = _login(client, ALICE)
    resp = client.post(
        "/api/v1/messages/send",
        json={"to": "not-an-email", "body": "Hello"},
        headers=headers,
    )
    assert resp.status_code == 400, resp.get_json()
    assert resp.get_json()["error"]["code"] == "invalid_recipient"


def test_compose_send_requires_access_level(app, client):
    _seed_demo(app, ALICE)
    _set_level(app, ALICE, "read_draft")
    headers = _login(client, ALICE)
    resp = client.post(
        "/api/v1/messages/send",
        json={"to": "maya@client.com", "body": "Hello"},
        headers=headers,
    )
    assert resp.status_code == 403, resp.get_json()
    assert resp.get_json()["error"]["code"] == "access_denied"


def test_compose_send_is_refused_when_real_send_is_off(app, client):
    _seed_demo(app, ALICE)
    _set_level(app, ALICE, "read_draft_send")
    headers = _login(client, ALICE)
    app.config["REAL_SEND_ENABLED"] = "false"
    resp = client.post(
        "/api/v1/messages/send",
        json={"to": "maya@client.com", "body": "Hello"},
        headers=headers,
    )
    assert resp.status_code == 403, resp.get_json()
    assert resp.get_json()["error"]["code"] == "send_disabled"


def test_compose_send_delivers_through_gmail(app, client, monkeypatch):
    _seed_demo(app, ALICE)
    _google_account_for(app)
    headers = _login(client, ALICE)
    app.config["REAL_SEND_ENABLED"] = "true"

    calls = []

    def fake_send(app_, account, to, subject, body):
        calls.append((account.email, to, subject, body))
        return True

    monkeypatch.setattr("app.api.drafts.send_gmail", fake_send)

    resp = client.post(
        "/api/v1/messages/send",
        json={"to": "maya@client.com", "subject": "Hello", "body": "Short note."},
        headers=headers,
    )
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["sent"] is True
    assert calls == [("alice.drafts@gmail.com", "maya@client.com", "Hello", "Short note.")]


def test_compose_send_reports_missing_send_scope(app, client):
    _seed_demo(app, ALICE)
    _google_account_for(app, scopes="https://www.googleapis.com/auth/gmail.readonly")
    headers = _login(client, ALICE)
    app.config["REAL_SEND_ENABLED"] = "true"
    resp = client.post(
        "/api/v1/messages/send",
        json={"to": "maya@client.com", "body": "Hello"},
        headers=headers,
    )
    assert resp.status_code == 403, resp.get_json()
    assert resp.get_json()["error"]["code"] == "send_scope_missing"


def test_reply_send_requires_send_scope_when_real_send_is_on(app, client):
    from app.extensions import db
    from app.models import Draft, Message, Thread, User

    _seed_demo(app, ALICE)
    _set_level(app, ALICE, "read_draft_send")
    account_id = _google_account_for(app, scopes="https://www.googleapis.com/auth/gmail.readonly")
    headers = _login(client, ALICE)
    app.config["REAL_SEND_ENABLED"] = "true"

    with app.app_context():
        user = db.session.execute(select(User).filter_by(email=ALICE)).scalar_one()
        thread = Thread(
            account_id=account_id,
            subject="Question",
            last_message_at=datetime.now(timezone.utc),
        )
        db.session.add(thread)
        db.session.flush()
        message = Message(
            thread_id=thread.id,
            user_id=user.id,
            account_id=account_id,
            from_name="Maya",
            from_email="maya@client.com",
            snippet="Can you confirm?",
            category=1,
            confidence=0.9,
            received_at=datetime.now(timezone.utc),
        )
        db.session.add(message)
        db.session.flush()
        draft = Draft(
            message_id=message.id,
            user_id=user.id,
            account_id=account_id,
            body="Yes, confirmed.",
            status="proposed",
            version=1,
        )
        db.session.add(draft)
        db.session.commit()
        draft_id = draft.id

    resp = client.post(f"/api/v1/drafts/{draft_id}/send", headers=headers)
    assert resp.status_code == 403, resp.get_json()
    assert resp.get_json()["error"]["code"] == "send_scope_missing"



def test_undo_after_deadline_fails_then_job_sends(app, client):
    from app.extensions import db
    from app.jobs import send_pending
    from app.models import ActivityLog, Draft, Outbox, PendingSend

    headers, message_id = _setup_alice(app, client, level="read_draft_send")
    draft_id = _create_draft(client, headers, message_id)
    resp = client.post(f"/api/v1/drafts/{draft_id}/send", headers=headers)
    pending_id = resp.get_json()["undo_token"]

    with app.app_context():
        pending = db.session.get(PendingSend, pending_id)
        pending.send_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.session.commit()

    resp = client.post(f"/api/v1/drafts/{draft_id}/undo", headers=headers)
    assert resp.status_code == 409, resp.get_json()
    assert resp.get_json()["error"]["code"] == "window_closed"

    send_pending(app, pending_id)

    rows = _outbox_rows(app)
    assert len(rows) == 1
    outbox = rows[0]
    assert outbox.to == "maya@client.com"
    assert outbox.subject == "Re: Q3 contract renewal"
    assert outbox.body

    with app.app_context():
        assert db.session.get(Draft, draft_id).status == "sent"
        audit = db.session.execute(
            select(ActivityLog).filter_by(user_id=outbox.user_id, action="send")
        ).scalars().all()
        assert len(audit) == 1
        assert audit[0].approved_by_user == 1


# ── Isolation ─────────────────────────────────────────────────────────

def test_draft_isolation_returns_404(app, client):
    headers_a, message_id = _setup_alice(app, client, level="read_draft_send")
    draft_id = _create_draft(client, headers_a, message_id)

    _create_user(app, BOB)
    _set_level(app, BOB, "read_draft_send")
    client_b = app.test_client()
    headers_b = _login(client_b, BOB)

    requests = [
        ("get", f"/api/v1/drafts/{draft_id}", None),
        ("patch", f"/api/v1/drafts/{draft_id}", {"body": "hijack"}),
        ("post", f"/api/v1/drafts/{draft_id}/send", None),
        ("post", f"/api/v1/drafts/{draft_id}/undo", None),
        ("post", f"/api/v1/mail/{message_id}/drafts", {"style": "default"}),
    ]
    for method, path, body in requests:
        call = getattr(client_b, method)
        resp = call(path, json=body, headers=headers_b) if body is not None else call(
            path, headers=headers_b
        )
        assert resp.status_code == 404, (
            f"{method.upper()} {path}: {resp.status_code} {resp.get_json()}"
        )
