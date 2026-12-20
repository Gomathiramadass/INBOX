"""Step 5 tests: Gmail OAuth, multi-account switching, sync, real-send gating.

No real network: Google's token exchange and Gmail profile/API are mocked.
The block_network fixture guarantees no request leaves localhost.
"""
from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from argon2 import PasswordHasher
from sqlalchemy import select

import requests

from app.services.encryption import encrypt_token, decrypt_token

ALICE = "alice_oauth@example.com"
BOB = "bob_oauth@example.com"
ALICE_GMAIL = "alice@gmail.com"
BOB_GMAIL = "bob@gmail.com"


class _Resp:
    def __init__(self, status_code=200, json_payload=None):
        self.status_code = status_code
        self._json = json_payload or {}

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)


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
        db.session.add(Settings(user_id=user.id, access_level="read_draft_send"))
        db.session.add(
            Account(user_id=user.id, provider="demo", email=email, status="connected")
        )
        db.session.commit()
        return user.id


def _google_account(app, user_id, email, scopes="gmail.readonly", status="connected"):
    from app.extensions import db
    from app.models import Account
    from datetime import datetime, timedelta, timezone

    with app.app_context():
        account = Account(
            user_id=user_id,
            provider="google",
            email=email,
            token_enc=encrypt_token("access-token-" + email),
            refresh_token_enc=encrypt_token("refresh-token-" + email),
            scopes=scopes,
            status=status,
            token_expiry=datetime.now(timezone.utc) + timedelta(hours=1),
        )
        db.session.add(account)
        db.session.commit()
        return account.id


def _set_active(app, user_id, account_id):
    from app.extensions import db
    from app.models import Settings

    with app.app_context():
        settings = db.session.get(Settings, user_id)
        if settings is None:
            settings = Settings(user_id=user_id)
            db.session.add(settings)
        settings.active_account_id = account_id
        db.session.commit()


def _message_count(app, account_id):
    from app.extensions import db
    from app.models import Message

    with app.app_context():
        return db.session.query(Message).filter(Message.account_id == account_id).count()


def _fake_get_factory(routes):
    """routes: dict url-fragment -> _Resp or callable(request)->_Resp"""

    def fake_get(url, *args, **kwargs):
        for frag, value in routes.items():
            if frag in url:
                return value() if callable(value) else value
        return _Resp(404, {"error": "not found"})

    return fake_get


def _fake_post_factory(routes):
    def fake_post(url, *args, **kwargs):
        for frag, value in routes.items():
            if frag in url:
                return value() if callable(value) else value
        return _Resp(404, {"error": "not found"})

    return fake_post


# ── connect / callback ──────────────────────────────────────────────

def test_connect_google_returns_consent_url(app, client, monkeypatch):
    app.config.update({"GOOGLE_CLIENT_ID": "client-id", "GOOGLE_CLIENT_SECRET": "secret"})
    _register(client, ALICE)
    headers = _login(client, ALICE)

    resp = client.get("/api/v1/accounts/connect/google", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    data = resp.get_json()
    assert data["auth_url"].startswith("https://accounts.google.com/o/oauth2/v2/auth")
    assert "client-id" in data["auth_url"]
    assert "gmail.readonly" in data["auth_url"]
    assert data["state"]
    # The state we store must be the same one Google will echo back.
    query = parse_qs(urlparse(data["auth_url"]).query)
    assert query["state"] == [data["state"]]


def test_oauth_uses_public_host_when_config_points_at_localhost(app, client):
    """Deployed OAuth must not send Google back to a developer's localhost."""
    app.config.update(
        {
            "GOOGLE_CLIENT_ID": "client-id",
            "GOOGLE_CLIENT_SECRET": "secret",
            "GOOGLE_REDIRECT_URI": "http://localhost:5000/api/v1/accounts/callback/google",
            "FRONTEND_ORIGIN": "http://localhost:5000",
        }
    )
    resp = client.get(
        "/api/v1/auth/oauth/google",
        base_url="https://inbox-9njq.onrender.com",
    )
    assert resp.status_code == 200, resp.get_json()
    query = parse_qs(urlparse(resp.get_json()["auth_url"]).query)
    assert query["redirect_uri"] == [
        "https://inbox-9njq.onrender.com/api/v1/accounts/callback/google"
    ]

    callback = client.get(
        "/api/v1/accounts/callback/google?state=wrong-state&code=abc",
        base_url="https://inbox-9njq.onrender.com",
    )
    assert callback.status_code == 302
    assert callback.headers["Location"].startswith(
        "https://inbox-9njq.onrender.com/?google_error=state_expired"
    )


def test_callback_state_mismatch_is_rejected(app, client):
    _register(client, ALICE)
    headers = _login(client, ALICE)

    resp = client.get(
        "/api/v1/accounts/callback/google?state=wrong-state&code=abc",
        headers=headers,
    )
    # A stale/forged state must not be exchanged; the browser is sent back
    # to the app with an error instead of a raw JSON 400.
    assert resp.status_code == 302
    assert "google_error=state_expired" in resp.headers["Location"]


def test_callback_stores_encrypted_tokens_and_creates_account(app, client, monkeypatch):
    app.config.update({"GOOGLE_CLIENT_ID": "client-id", "GOOGLE_CLIENT_SECRET": "secret"})
    _register(client, ALICE)
    headers = _login(client, ALICE)

    from app.api import accounts as accounts_mod

    with app.app_context():
        from app.extensions import db
        from app.models import User

        user_row = db.session.execute(
            select(User).filter_by(email=ALICE)
        ).scalar_one()
    accounts_mod.CONNECT_STATES["csrf-state-123"] = user_row.id

    monkeypatch.setattr(
        accounts_mod,
        "exchange_code",
        lambda code, state: {
            "access_token": "access-token-alice",
            "refresh_token": "refresh-token-alice",
            "expires_in": 3600,
            "scope": "https://www.googleapis.com/auth/gmail.readonly",
        },
    )
    monkeypatch.setattr(
        accounts_mod,
        "gmail_profile",
        lambda access_token: {"emailAddress": ALICE_GMAIL},
    )

    resp = client.get(
        "/api/v1/accounts/callback/google?state=csrf-state-123&code=auth-code",
        headers=headers,
    )
    assert resp.status_code in (302, 200), resp.get_json()

    with app.app_context():
        from app.extensions import db
        from app.models import Account, Settings

        account = (
            db.session.query(Account)
            .filter_by(user_id=user_row.id, provider="google", email=ALICE_GMAIL)
            .first()
        )
        assert account is not None
        settings = db.session.query(Settings).filter_by(user_id=user_row.id).first()
        assert settings.active_account_id == account.id
        # Tokens are encrypted: ciphertext differs from plaintext.
        assert account.token_enc != "access-token-alice"
        assert account.refresh_token_enc != "refresh-token-alice"
        assert decrypt_token(account.token_enc) == "access-token-alice"
        assert decrypt_token(account.refresh_token_enc) == "refresh-token-alice"
        assert account.status == "connected"
        assert account.scopes and "gmail.readonly" in account.scopes

    # The account shows up in the account list.
    resp = client.get("/api/v1/accounts", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    emails = [a["email"] for a in resp.get_json()["accounts"]]
    assert ALICE_GMAIL in emails


# ── multi-account isolation ─────────────────────────────────────────

def test_account_switch_isolates_data(app, client):
    alice_id = _create_user(app, ALICE)
    bob_id = _create_user(app, BOB)

    alice_google = _google_account(app, alice_id, ALICE_GMAIL)
    bob_google = _google_account(app, bob_id, BOB_GMAIL)

    # Seed one message into each Google account directly.
    with app.app_context():
        from app.extensions import db
        from app.models import Message, Thread
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        for user_id, account_id, email in (
            (alice_id, alice_google, ALICE_GMAIL),
            (bob_id, bob_google, BOB_GMAIL),
        ):
            thread = Thread(
                account_id=account_id, subject="Hello", last_message_at=now
            )
            db.session.add(thread)
            db.session.flush()
            db.session.add(
                Message(
                    thread_id=thread.id,
                    user_id=user_id,
                    account_id=account_id,
                    from_name="Someone",
                    from_email=email,
                    snippet="hi",
                    category=1,
                    confidence=0.9,
                    received_at=now,
                )
            )
        db.session.commit()

    client_a = app.test_client()
    client_b = app.test_client()
    headers_a = _login(client_a, ALICE)
    headers_b = _login(client_b, BOB)

    # Activate Alice's Google account.
    resp = client_a.post(
        f"/api/v1/accounts/{alice_google}/activate", headers=headers_a
    )
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["active_account_id"] == alice_google

    # Alice sees only her messages.
    resp = client_a.get("/api/v1/mail", headers=headers_a)
    assert resp.status_code == 200, resp.get_json()
    alice_messages = resp.get_json()["messages"]
    assert len(alice_messages) == 1
    assert alice_messages[0]["from_email"] == ALICE_GMAIL

    # Bob activates his own account and sees only his.
    resp = client_b.post(f"/api/v1/accounts/{bob_google}/activate", headers=headers_b)
    assert resp.status_code == 200
    resp = client_b.get("/api/v1/mail", headers=headers_b)
    assert resp.status_code == 200, resp.get_json()
    bob_messages = resp.get_json()["messages"]
    assert len(bob_messages) == 1
    assert bob_messages[0]["from_email"] == BOB_GMAIL

    # Foreign account ids are 404 for both users.
    resp = client_a.post(f"/api/v1/accounts/{bob_google}/activate", headers=headers_a)
    assert resp.status_code == 404, resp.get_json()


# ── disconnect ──────────────────────────────────────────────────────

def test_disconnect_deletes_only_that_account(app, client):
    user_id = _create_user(app, ALICE)
    alice_google = _google_account(app, user_id, ALICE_GMAIL)
    other_google = _google_account(app, user_id, "other@gmail.com")
    # Convert the second account into a demo account so it survives as the other account.
    with app.app_context():
        from app.extensions import db
        from app.models import Account
        db.session.execute(
            db.update(Account)
            .where(Account.id == other_google)
            .values(provider="demo", email="demo@x.demo")
        )
        db.session.commit()

    _set_active(app, user_id, alice_google)

    # Put a message in each account.
    with app.app_context():
        from app.extensions import db
        from app.models import Message, Thread
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        for account_id, email in ((alice_google, ALICE_GMAIL), (other_google, "demo@x.demo")):
            thread = Thread(account_id=account_id, subject="S", last_message_at=now)
            db.session.add(thread)
            db.session.flush()
            db.session.add(
                Message(
                    thread_id=thread.id,
                    user_id=user_id,
                    account_id=account_id,
                    from_name="N",
                    from_email=email,
                    snippet="s",
                    category=1,
                    confidence=0.9,
                    received_at=now,
                )
            )
        db.session.commit()

    headers = _login(client, ALICE)

    # Disconnect the Google account.
    resp = client.delete(f"/api/v1/accounts/{alice_google}", headers=headers)
    assert resp.status_code == 200, resp.get_json()

    with app.app_context():
        from app.extensions import db
        from app.models import Account, Message

        # Google account gone, demo account remains.
        assert db.session.query(Account).filter_by(id=alice_google).first() is None
        assert db.session.query(Account).filter_by(id=other_google).first() is not None
        # Only the demo account's message remains.
        assert (
            db.session.query(Message).filter(Message.account_id == other_google).count()
            == 1
        )
        assert (
            db.session.query(Message).filter(Message.account_id == alice_google).count()
            == 0
        )


# ── expired refresh token ───────────────────────────────────────────

def test_expired_refresh_token_marks_needs_reconnect(app, client, monkeypatch):
    user_id = _create_user(app, ALICE)
    account_id = _google_account(app, user_id, ALICE_GMAIL)

    # Make the access token expired so sync attempts a refresh.
    with app.app_context():
        from app.extensions import db
        from app.models import Account
        from datetime import datetime, timedelta, timezone

        account = db.session.get(Account, account_id)
        account.token_expiry = datetime.now(timezone.utc) - timedelta(hours=1)
        db.session.commit()

    # Google rejects the refresh token: a real invalid_grant.
    import app.services.sync as sync_mod

    monkeypatch.setattr(
        sync_mod.requests,
        "post",
        lambda *args, **kwargs: _Resp(400, {"error": "invalid_grant"}),
    )

    from app.services.sync import sync_account

    result = sync_account(app, user_id, account_id)
    assert result["error"] == "needs_reconnect"

    with app.app_context():
        from app.extensions import db
        from app.models import Account

        account = db.session.get(Account, account_id)
        assert account.status == "needs_reconnect"


def test_transient_refresh_failure_keeps_account_connected(app, client, monkeypatch):
    """A network blip must not disconnect Gmail or stop live sync."""
    user_id = _create_user(app, ALICE)
    account_id = _google_account(app, user_id, ALICE_GMAIL)

    with app.app_context():
        from datetime import datetime, timedelta, timezone

        from app.extensions import db
        from app.models import Account

        account = db.session.get(Account, account_id)
        account.token_expiry = datetime.now(timezone.utc) - timedelta(hours=1)
        db.session.commit()

    import app.services.sync as sync_mod

    def offline(*args, **kwargs):
        raise requests.ConnectionError("network down")

    monkeypatch.setattr(sync_mod.requests, "post", offline)

    from app.services.sync import sync_account

    result = sync_account(app, user_id, account_id)
    assert result["error"] == "token_unavailable"

    with app.app_context():
        from app.extensions import db
        from app.models import Account

        account = db.session.get(Account, account_id)
        assert account.status == "connected"


def _fresh_message_payload(gmail_id="g-new"):
    return {
        "id": gmail_id,
        "snippet": "Fresh mail just arrived",
        "internalDate": "1765000000000",
        "payload": {
            "headers": [
                {"name": "From", "value": "New Sender <new@example.com>"},
                {"name": "Subject", "value": "Fresh mail"},
            ],
            "body": {},
        },
    }


def test_rejected_access_token_refreshes_and_retries(app, client, monkeypatch):
    """A 401 from Gmail list must refresh and replay, not stop syncing."""
    user_id = _create_user(app, ALICE)
    account_id = _google_account(app, user_id, ALICE_GMAIL)

    import app.services.sync as sync_mod

    state = {"list_calls": 0}

    def fake_get(url, *args, **kwargs):
        if url.endswith("/messages"):
            state["list_calls"] += 1
            if state["list_calls"] == 1:
                return _Resp(401, {"error": "unauthorized"})
            return _Resp(200, {"messages": [{"id": "g-new"}]})
        return _Resp(200, _fresh_message_payload())

    monkeypatch.setattr(sync_mod.requests, "get", fake_get)
    monkeypatch.setattr(
        sync_mod.requests,
        "post",
        lambda *args, **kwargs: _Resp(
            200, {"access_token": "fresh-access", "expires_in": 3600}
        ),
    )

    from app.services.sync import sync_account

    result = sync_account(app, user_id, account_id)
    assert result.get("error") is None, result
    assert result["synced"] == 1
    assert state["list_calls"] == 2
    assert _message_count(app, account_id) == 1

    with app.app_context():
        from app.extensions import db
        from app.models import Account

        assert db.session.get(Account, account_id).status == "connected"


def test_synced_gmail_sent_copy_stays_out_of_received_lanes(app, client, monkeypatch):
    """Gmail's SENT label must map to direction='sent' and skip triage."""
    user_id = _create_user(app, ALICE)
    account_id = _google_account(app, user_id, ALICE_GMAIL)

    import app.services.sync as sync_mod

    sent_payload = {
        "id": "g-sent",
        "labelIds": ["SENT"],
        "snippet": "Thanks for your email.",
        "internalDate": "1765000000000",
        "payload": {
            "headers": [
                {"name": "From", "value": "Alice <alice@gmail.com>"},
                {"name": "Subject", "value": "Re: Urgent"},
            ],
            "body": {},
        },
    }
    recv_payload = _fresh_message_payload("g-recv")
    recv_payload["labelIds"] = ["INBOX"]

    def fake_get(url, *args, **kwargs):
        if url.endswith("/messages"):
            return _Resp(200, {"messages": [{"id": "g-sent"}, {"id": "g-recv"}]})
        if url.endswith("/messages/g-sent"):
            return _Resp(200, sent_payload)
        if url.endswith("/messages/g-recv"):
            return _Resp(200, recv_payload)
        return _Resp(404, {})

    monkeypatch.setattr(sync_mod.requests, "get", fake_get)

    from app.services.sync import sync_account

    result = sync_account(app, user_id, account_id)
    assert result["synced"] == 2, result

    with app.app_context():
        from app.extensions import db
        from app.models import Message

        sent = db.session.query(Message).filter_by(provider_message_id="g-sent").one()
        recv = db.session.query(Message).filter_by(provider_message_id="g-recv").one()
        assert sent.direction == "sent"
        assert sent.needs_reply is False
        assert sent.source is None
        assert recv.direction == "received"
        assert recv.source is not None


def test_second_sync_does_not_refetch_known_messages(app, client, monkeypatch):
    """A 30s sync must not re-download bodies of mail already in the DB."""
    user_id = _create_user(app, ALICE)
    account_id = _google_account(app, user_id, ALICE_GMAIL)

    import app.services.sync as sync_mod

    calls = {"detail": 0}

    def fake_get(url, *args, **kwargs):
        if url.endswith("/messages"):
            return _Resp(200, {"messages": [{"id": "g-1"}]})
        if url.endswith("/messages/g-1"):
            calls["detail"] += 1
            return _Resp(200, _fresh_message_payload("g-1"))
        return _Resp(404, {"error": "not found"})

    monkeypatch.setattr(sync_mod.requests, "get", fake_get)

    from app.services.sync import sync_account

    first = sync_account(app, user_id, account_id)
    second = sync_account(app, user_id, account_id)

    assert first["synced"] == 1
    assert second["synced"] == 0
    assert calls["detail"] == 1
    assert _message_count(app, account_id) == 1


def test_same_mailbox_on_two_logins_each_gets_its_mail(app, client, monkeypatch):
    """Dedupe is per mailbox: two logins may connect the same Gmail address."""
    alice_id = _create_user(app, ALICE)
    bob_id = _create_user(app, BOB)
    alice_acct = _google_account(app, alice_id, ALICE_GMAIL)
    bob_acct = _google_account(app, bob_id, BOB_GMAIL)

    import app.services.sync as sync_mod

    def fake_get(url, *args, **kwargs):
        if url.endswith("/messages"):
            return _Resp(200, {"messages": [{"id": "shared-1"}]})
        if url.endswith("/messages/shared-1"):
            return _Resp(200, _fresh_message_payload("shared-1"))
        return _Resp(404, {})

    monkeypatch.setattr(sync_mod.requests, "get", fake_get)

    from app.services.sync import sync_account

    assert sync_account(app, alice_id, alice_acct)["synced"] == 1
    assert sync_account(app, bob_id, bob_acct)["synced"] == 1
    assert _message_count(app, alice_acct) == 1
    assert _message_count(app, bob_acct) == 1


def test_scheduled_sync_recovers_needs_reconnect_account(app, client, monkeypatch):
    """Accounts stuck on needs_reconnect must heal on the next auto-sync."""
    user_id = _create_user(app, ALICE)
    account_id = _google_account(
        app, user_id, ALICE_GMAIL, status="needs_reconnect"
    )

    import app.services.sync as sync_mod

    def fake_get(url, *args, **kwargs):
        if url.endswith("/messages"):
            return _Resp(200, {"messages": [{"id": "g-new"}]})
        return _Resp(200, _fresh_message_payload())

    monkeypatch.setattr(sync_mod.requests, "get", fake_get)
    monkeypatch.setattr(
        sync_mod.requests,
        "post",
        lambda *args, **kwargs: _Resp(
            200, {"access_token": "fresh-access", "expires_in": 3600}
        ),
    )

    from app.jobs.sync import auto_sync_all

    auto_sync_all(app)

    with app.app_context():
        from app.extensions import db
        from app.models import Account

        assert db.session.get(Account, account_id).status == "connected"
    assert _message_count(app, account_id) == 1



# ── real send gating ────────────────────────────────────────────────

def test_real_send_disabled_no_gmail_call(app, client, monkeypatch):
    app.config["REAL_SEND_ENABLED"] = "false"
    user_id = _create_user(app, ALICE)
    account_id = _google_account(
        app, user_id, ALICE_GMAIL, scopes="gmail.readonly gmail.send"
    )
    _set_active(app, user_id, account_id)

    calls = []

    def fake_post(url, *args, **kwargs):
        calls.append(url)
        return _Resp(200, {"id": "sent-123"})

    monkeypatch.setattr(requests, "post", fake_post)

    from app.jobs import send_pending
    from app.extensions import db
    from app.models import Draft, Message, Thread, PendingSend
    from datetime import datetime, timezone

    with app.app_context():
        now = datetime.now(timezone.utc)
        thread = Thread(account_id=account_id, subject="Hi", last_message_at=now)
        db.session.add(thread)
        db.session.flush()
        message = Message(
            thread_id=thread.id,
            user_id=ALICE,
            account_id=account_id,
            from_name="Maya",
            from_email=ALICE_GMAIL,
            snippet="s",
            category=1,
            confidence=0.9,
            received_at=now,
        )
        db.session.add(message)
        db.session.flush()
        draft = Draft(
            message_id=message.id,
            user_id=ALICE,
            account_id=account_id,
            body="Thanks",
            status="queued",
            version=1,
        )
        db.session.add(draft)
        db.session.flush()
        pending = PendingSend(draft_id=draft.id, send_at=now, cancelled=False)
        db.session.add(pending)
        db.session.commit()
        pending_id = pending.id

    send_pending(app, pending_id)

    # No Gmail send call was made.
    assert all("gmail" not in c for c in calls), calls

    with app.app_context():
        assert _message_count(app, account_id) == 1
        from app.models import Outbox
        assert db.session.query(Outbox).count() == 1


# ── sync limit + dedup ──────────────────────────────────────────────

def test_sync_respects_limit_and_dedupes(app, client, monkeypatch):
    app.config["SYNC_LIMIT"] = "2"
    user_id = _create_user(app, ALICE)
    account_id = _google_account(app, user_id, ALICE_GMAIL)

    list_payload = {
        "messages": [
            {"id": "g1"}, {"id": "g2"}, {"id": "g3"},
        ]
    }
    message_payloads = {
        "g1": {"id": "g1", "snippet": "one", "payload": {"headers": [
            {"name": "From", "value": "One <one@example.com>"},
            {"name": "Subject", "value": "One"},
        ], "body": {}}, "internalDate": "1000"},
        "g2": {"id": "g2", "snippet": "two", "payload": {"headers": [
            {"name": "From", "value": "Two <two@example.com>"},
            {"name": "Subject", "value": "Two"},
        ], "body": {}}, "internalDate": "2000"},
        "g3": {"id": "g3", "snippet": "three", "payload": {"headers": [
            {"name": "From", "value": "Three <three@example.com>"},
            {"name": "Subject", "value": "Three"},
        ], "body": {}}, "internalDate": "3000"},
    }

    def fake_get(url, *args, **kwargs):
        last = url.rsplit("/", 1)[-1]
        if last == "messages":  # list endpoint
            limit = int((kwargs.get("params") or {}).get("maxResults", len(list_payload["messages"])))
            return _Resp(200, {"messages": list_payload["messages"][:limit]})
        for gmid, payload in message_payloads.items():
            if f"/messages/{gmid}" in url:
                return _Resp(200, payload)
        return _Resp(404)

    monkeypatch.setattr(requests, "get", fake_get)

    from app.services.sync import sync_account

    result = sync_account(app, user_id, account_id)
    assert result["synced"] == 2, result
    assert _message_count(app, account_id) == 2

    # Second sync does not duplicate.
    result2 = sync_account(app, user_id, account_id)
    assert result2["synced"] == 0, result2
    assert _message_count(app, account_id) == 2


# ── on-demand sync endpoint ─────────────────────────────────────────

def test_sync_endpoint_starts_and_completes_job(app, client, monkeypatch):
    user_id = _create_user(app, ALICE)
    account_id = _google_account(app, user_id, ALICE_GMAIL)
    _set_active(app, user_id, account_id)
    headers = _login(client, ALICE)

    import app.jobs.sync as sync_job_mod

    monkeypatch.setattr(
        sync_job_mod, "sync_account", lambda *a, **k: {"synced": 1}
    )

    resp = client.post(f"/api/v1/accounts/{account_id}/sync", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    job_id = resp.get_json()["job_id"]

    resp = client.get(f"/api/v1/jobs/{job_id}", headers=headers)
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["state"] == "completed"
