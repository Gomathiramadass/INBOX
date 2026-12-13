"""Full-body sync, full-mail reader data, and live-refresh plumbing.

These cover the reported bugs: long mails showed only the 2-line snippet,
drafts never saw the whole mail, and nothing pushed new mail to an open tab.
"""
from __future__ import annotations

import base64
import queue
import uuid
from datetime import datetime, timezone

import pytest
import requests

from app.services.body_cleaner import clean_body

ALICE = "alice_bodies@example.com"


class _Resp:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


def _register(client, email=ALICE):
    resp = client.post(
        "/api/v1/auth/register",
        json={"name": "Kothaa", "email": email, "password": "password123"},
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


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii")


# ── body extraction ──────────────────────────────────────────────────


def test_body_extraction_reads_nested_multipart():
    from app.services.sync import _gmail_body

    plain = "Hello team,\n\nThis is the real paragraph body.\n\nThanks,\nRavi"
    payload = {
        "mimeType": "multipart/mixed",
        "parts": [
            {
                "mimeType": "multipart/alternative",
                "parts": [
                    {
                        "mimeType": "text/plain",
                        "body": {"data": _b64(plain)},
                    },
                    {
                        "mimeType": "text/html",
                        "body": {"data": _b64("<p>Hello team</p>")},
                    },
                ],
            }
        ],
    }
    assert "real paragraph body" in _gmail_body(payload)


def test_body_extraction_falls_back_to_html():
    from app.services.sync import _gmail_body

    html = (
        "<html><body><p>Hello Praveen,</p>"
        "<p>Please confirm the delivery <b>by Friday</b>.</p>"
        "<p>Regards,<br>Meena</p></body></html>"
    )
    payload = {"mimeType": "text/html", "body": {"data": _b64(html)}}
    text = _gmail_body(payload)
    assert "Please confirm the delivery" in text
    assert "<p>" not in text
    assert "Meena" in text


def test_cleaner_keeps_paragraphs_that_start_with_on_monday():
    text = (
        "On Monday we launch the new pricing page.\n\n"
        "Please confirm the copy by Friday.\n\n"
        "On Sat, Dec 12, 2026 at 6:28 PM Ravi <ravi@example.com> wrote:\n"
        "> old quoted text"
    )
    cleaned = clean_body(text, max_chars=2000)
    assert "On Monday we launch" in cleaned
    assert "Please confirm the copy" in cleaned
    assert "old quoted text" not in cleaned


# ── sync stores + serves the whole message ───────────────────────────


def _make_google_account(app, email=ALICE):
    from app.extensions import db
    from app.models import Account, User
    from app.services.encryption import encrypt_token

    with app.app_context():
        user = User.query.filter_by(email=email).first()
        account = Account(
            user_id=user.id,
            provider="google",
            email="proworkingpurpose@gmail.com",
            status="connected",
            auto_sync=True,
            token_enc=encrypt_token("test-access-token"),
        )
        db.session.add(account)
        db.session.commit()
        return user.id, account.id


def test_sync_stores_full_body_and_detail_returns_it(app, client, monkeypatch):
    _register(client)
    user_id, account_id = _make_google_account(app)
    headers = _login(client)

    long_body = (
        "Hi Kothaa,\n\n"
        + ("This paragraph explains the full context of the request in detail. " * 70)
        + "\nEnd marker: please reply with the signed copy.\n\nThanks,\nRavi"
    )
    assert len(long_body) > 4000

    list_payload = {"messages": [{"id": "g1"}]}
    message_payload = {
        "id": "g1",
        "snippet": "Hi Kothaa, This paragraph explains",
        "internalDate": str(int(datetime(2026, 12, 12, tzinfo=timezone.utc).timestamp() * 1000)),
        "payload": {
            "mimeType": "multipart/alternative",
            "headers": [
                {"name": "From", "value": "Ravi <ravi@example.com>"},
                {"name": "Subject", "value": "Signed copy"},
                {"name": "To", "value": ALICE},
            ],
            "parts": [
                {"mimeType": "text/plain", "body": {"data": _b64(long_body)}},
            ],
        },
    }

    seen_formats = []

    def fake_get(url, *args, **kwargs):
        if url.endswith("/messages"):
            return _Resp(200, list_payload)
        seen_formats.append((kwargs.get("params") or {}).get("format"))
        return _Resp(200, message_payload)

    monkeypatch.setattr(requests, "get", fake_get)

    from app.services.sync import sync_account

    sub: queue.Queue = queue.Queue()
    from app.api import mail as mail_api

    mail_api._SSE_SUBSCRIBERS.setdefault(user_id, []).append(sub)
    try:
        result = sync_account(app, user_id, account_id)
    finally:
        mail_api._SSE_SUBSCRIBERS.pop(user_id, None)
    assert result["synced"] == 1
    assert "full" in seen_formats
    # The open tab is pushed the new mail, so no manual refresh is needed.
    assert sub.qsize() == 1
    assert sub.get_nowait()["message"]["id"]

    with app.app_context():
        from app.models import Message

        msg = Message.query.filter_by(provider_message_id="g1").one()
        assert msg.body_text and "End marker: please reply" in msg.body_text
        assert len(msg.body_text) > 4000
        assert len(msg.body_excerpt) <= 2000
        message_id = msg.id

    # The reader endpoint must return the whole message…
    detail = client.get(f"/api/v1/mail/{message_id}", headers=headers)
    assert detail.status_code == 200, detail.get_json()
    body = detail.get_json()["body"]
    assert "End marker: please reply" in body
    assert len(body) > 3000

    # …while the list stays light (snippet only).
    listed = client.get("/api/v1/mail", headers=headers).get_json()["messages"]
    row = next(m for m in listed if m["id"] == message_id)
    assert not row.get("body")


def test_sse_events_are_scoped_to_one_user():
    from app.api import mail as mail_api

    sub_a: queue.Queue = queue.Queue()
    sub_b: queue.Queue = queue.Queue()
    mail_api._SSE_SUBSCRIBERS.setdefault("user-a", []).append(sub_a)
    mail_api._SSE_SUBSCRIBERS.setdefault("user-b", []).append(sub_b)
    try:
        mail_api._sse_publish("user-a", {"type": "new_mail", "message": {"id": "m1"}})
        assert sub_a.qsize() == 1
        assert sub_b.qsize() == 0
    finally:
        mail_api._SSE_SUBSCRIBERS.pop("user-a", None)
        mail_api._SSE_SUBSCRIBERS.pop("user-b", None)


def test_draft_generation_reads_the_entire_mail(app, client, monkeypatch):
    _register(client)

    with app.app_context():
        from app.extensions import db
        from app.jobs import drafts as drafts_job
        from app.models import Account, Draft, Message, Thread, User

        user = User.query.filter_by(email=ALICE).first()
        account = Account(user_id=user.id, provider="demo", email=ALICE, status="active")
        db.session.add(account)
        db.session.flush()

        thread = Thread(
            account_id=account.id,
            subject="Contract renewal",
            last_message_at=datetime.now(timezone.utc),
        )
        db.session.add(thread)
        db.session.flush()

        long_body = (
            "Opening marker: I need your decision on the renewal.\n\n"
            + ("The agreement covers support, hosting and the annual review. " * 80)
            + "\nClosing marker: please confirm by Friday with the signed copy."
        )
        message = Message(
            thread_id=thread.id,
            user_id=user.id,
            account_id=account.id,
            from_name="Ravi",
            from_email="ravi@example.com",
            snippet="I need your decision on the renewal.",
            body_text=long_body,
            category=0,
            confidence=0.9,
            received_at=datetime.now(timezone.utc),
        )
        db.session.add(message)
        db.session.flush()

        draft = Draft(
            message_id=message.id,
            user_id=user.id,
            account_id=account.id,
            body="",
            status="generating",
            version=1,
        )
        db.session.add(draft)
        db.session.commit()
        draft_id = draft.id

        captured = {}

        class FakeProvider:
            def draft(self, thread_ctx, style, context):
                captured["thread"] = thread_ctx
                captured["context"] = context
                return {
                    "draft": "Hi Ravi,\n\nConfirmed. I'll sign and send it today.\n\nBest,\nKothaa",
                    "placeholders": [],
                    "assumptions": [],
                    "answers_all_asks": True,
                    "warnings": [],
                }

        monkeypatch.setattr(drafts_job, "get_provider", lambda: FakeProvider())
        drafts_job.generate_draft(app, draft_id)

    sent_thread = captured["thread"]
    assert "Opening marker" in sent_thread["body"]
    assert "Closing marker" in sent_thread["body"]
    assert len(sent_thread["body"]) > 4000
    assert captured["context"]["user_name"] == "Kothaa"

    with app.app_context():
        from app.models import Draft

        saved = db.session.get(Draft, draft_id)
        assert saved.status == "proposed"
        assert saved.body.rstrip().endswith("Kothaa")


def test_backfill_gives_old_rows_their_full_body(app, client, monkeypatch):
    """Mail synced before body_text existed must become fully readable."""
    _register(client)
    user_id, account_id = _make_google_account(app)

    with app.app_context():
        from app.extensions import db
        from app.models import Message, Thread

        thread = Thread(
            account_id=account_id,
            subject="Old contract",
            last_message_at=datetime.now(timezone.utc),
        )
        db.session.add(thread)
        db.session.flush()
        message = Message(
            thread_id=thread.id,
            user_id=user_id,
            account_id=account_id,
            provider_message_id="old-1",
            from_name="Ravi",
            from_email="ravi@example.com",
            snippet="Short preview only",
            body_excerpt="Short preview only",
            category=1,
            confidence=0.8,
            received_at=datetime.now(timezone.utc),
        )
        db.session.add(message)
        db.session.commit()
        message_id = message.id

    full = "Hi Kothaa,\n\nThe full old body was never stored.\n\nRegards,\nRavi"
    payload = {
        "id": "old-1",
        "payload": {
            "mimeType": "text/plain",
            "body": {"data": _b64(full)},
        },
    }
    monkeypatch.setattr(requests, "get", lambda *a, **k: _Resp(200, payload))

    from app.services.sync import backfill_bodies

    result = backfill_bodies(app)
    assert result["filled"] == 1

    with app.app_context():
        from app.extensions import db
        from app.models import Message

        saved = db.session.get(Message, message_id)
        assert "The full old body was never stored" in saved.body_text
        assert saved.body_excerpt and len(saved.body_excerpt) <= 2000
