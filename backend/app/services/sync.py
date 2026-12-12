"""Gmail sync — fetch the newest messages for a connected Google account.

Everything here is network-facing and is therefore mocked in the test suite.
No tokens, codes or secrets are ever logged.
"""
from __future__ import annotations

import base64
import re
from datetime import datetime, timedelta, timezone

import requests

from app.extensions import db
from app.models import Account, Message, Thread
from app.services.audit import log_action
from app.services.encryption import decrypt_token, encrypt_token
from app.services.oauth import GOOGLE_TOKEN_URI
from app.services.triage import triage_message

GMAIL_API = "https://gmail.googleapis.com/gmail/v1/users/me"

# Body excerpt length stored per synced message.
BODY_EXCERPT_CHARS = 1000


def send_gmail(app, account: Account, to: str, subject: str, body: str) -> bool:
    """Send one raw MIME message via the Gmail API.

    Returns True on success. Callers fall back to the local Outbox on failure.
    """
    from email.mime.text import MIMEText

    access_token = _access_token(app, account)
    if not access_token:
        return False

    mime = MIMEText(body, "plain", "utf-8")
    mime["To"] = to
    mime["Subject"] = subject
    raw = base64.urlsafe_b64encode(mime.as_bytes()).decode("ascii").rstrip("=")
    try:
        resp = requests.post(
            f"{GMAIL_API}/messages/send",
            headers=_auth_headers(access_token),
            json={"raw": raw},
            timeout=20,
        )
    except requests.RequestException:
        return False
    return resp.status_code == 200


def _auth_headers(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def _refresh_access_token(app, account: Account) -> str | None:
    """Refresh an expired access token.

    Returns the new access token, or None when the refresh token is rejected
    (in which case the account is marked ``needs_reconnect``).
    """
    refresh = decrypt_token(account.refresh_token_enc)
    if not refresh:
        account.status = "needs_reconnect"
        db.session.add(account)
        db.session.commit()
        log_action(
            account.user_id,
            "token_expired",
            f"account {account.id}: no refresh token",
        )
        return None

    from authlib.integrations.requests_client import OAuth2Session

    session = OAuth2Session(
        client_id=app.config.get("GOOGLE_CLIENT_ID", ""),
        client_secret=app.config.get("GOOGLE_CLIENT_SECRET", ""),
    )
    try:
        token = session.fetch_token(
            GOOGLE_TOKEN_URI,
            grant_type="refresh_token",
            refresh_token=refresh,
        )
    except Exception:  # invalid_grant / network / anything -> needs_reconnect
        account.status = "needs_reconnect"
        db.session.add(account)
        db.session.commit()
        log_action(
            account.user_id,
            "token_expired",
            f"account {account.id}: refresh rejected",
        )
        return None

    account.token_enc = encrypt_token(token["access_token"])
    if token.get("refresh_token"):
        account.refresh_token_enc = encrypt_token(token["refresh_token"])
    expires_in = token.get("expires_in")
    account.token_expiry = (
        datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
        if expires_in
        else None
    )
    account.status = "connected"
    db.session.add(account)
    db.session.commit()
    log_action(account.user_id, "token_refreshed", f"account {account.id}")
    return token["access_token"]


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _access_token(app, account: Account) -> str | None:
    """Return a usable access token, refreshing if expired."""
    token = decrypt_token(account.token_enc)
    if not token:
        account.status = "needs_reconnect"
        db.session.add(account)
        db.session.commit()
        return None

    expiry = _as_utc(account.token_expiry)
    if expiry and expiry <= datetime.now(timezone.utc):
        token = _refresh_access_token(app, account)
    return token


def _decode_b64url(data: str) -> str:
    try:
        padding = b"=" * (-len(data) % 4)
        raw = base64.urlsafe_b64decode(data.encode("ascii") + padding)
        return raw.decode("utf-8", "replace")
    except Exception:
        return ""


def _gmail_body(payload: dict) -> str:
    """Extract plain-text body from a Gmail message payload."""
    body = payload.get("body", {}) or {}
    data = body.get("data")
    if data:
        return _decode_b64url(data)
    for part in payload.get("parts", []) or []:
        if part.get("mimeType") == "text/plain":
            d = (part.get("body", {}) or {}).get("data")
            if d:
                return _decode_b64url(d)
    return ""


def _header(headers: list[dict], name: str) -> str:
    for h in headers or []:
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


def _parse_address(value: str) -> tuple[str, str]:
    """Return (name, email) from a header like 'Name <addr>'."""
    value = value.strip()
    if "<" in value and ">" in value:
        name = value[: value.index("<")].strip().strip('"')
        email = value[value.index("<") + 1 : value.index(">")].strip()
        return name or email, email
    return "", value


def _sync_messages(app, account: Account, access_token: str, limit: int) -> list[dict]:
    """Fetch message metadata from Gmail and return raw message dicts."""
    try:
        resp = requests.get(
            f"{GMAIL_API}/messages",
            headers=_auth_headers(access_token),
            params={"maxResults": limit},
            timeout=20,
        )
    except requests.RequestException as exc:
        log_action(
            account.user_id,
            "sync_error",
            f"account {account.id}: list failed ({type(exc).__name__})",
        )
        return []

    if resp.status_code == 401:
        account.status = "needs_reconnect"
        db.session.add(account)
        db.session.commit()
        log_action(
            account.user_id,
            "token_expired",
            f"account {account.id}: access token rejected",
        )
        return []

    if resp.status_code >= 400:
        log_action(
            account.user_id,
            "sync_error",
            f"account {account.id}: list HTTP {resp.status_code}",
        )
        return []

    ids = [m["id"] for m in resp.json().get("messages", [])]
    messages: list[dict] = []
    for gmail_id in ids:
        try:
            mr = requests.get(
                f"{GMAIL_API}/messages/{gmail_id}",
                headers=_auth_headers(access_token),
                timeout=20,
            )
        except requests.RequestException:
            continue
        if mr.status_code >= 400:
            continue
        messages.append(mr.json())
    return messages


def _store_message(app, account: Account, raw: dict, user_id: str) -> Message | None:
    """Store one synced message (skipping duplicates) and triage it."""
    gmail_id = raw.get("id")
    if not gmail_id:
        return None

    already = db.session.query(Message.id).filter_by(
        provider_message_id=gmail_id
    ).first()
    if already:
        return None

    payload = raw.get("payload", {}) or {}
    headers = payload.get("headers", []) or []
    from_value = _header(headers, "From")
    from_name, from_email = _parse_address(from_value)
    subject = _header(headers, "Subject")
    snippet = raw.get("snippet", "") or ""
    body = _gmail_body(payload)
    excerpt = body[:BODY_EXCERPT_CHARS] if body else snippet[:BODY_EXCERPT_CHARS]

    # ---------- v2 signal capture ----------
    list_unsubscribe = bool(_header(headers, "List-Unsubscribe"))
    precedence = _header(headers, "Precedence").lower()
    precedence_bulk = precedence in ("bulk", "junk", "list")
    auto_submitted = _header(headers, "Auto-Submitted").lower() != ""
    noreply_sender = bool(
        re.search(r"noreply|no-reply|no_reply|account-security|noreply@", from_email, re.I)
        or "accounts.google.com" in from_email.lower()
    )
    has_calendar_invite = any(
        (p.get("mimeType") or "").startswith("text/calendar")
        or "calendar" in (p.get("filename") or "").lower()
        for p in payload.get("parts", []) or []
    ) or "text/calendar" in (payload.get("mimeType") or "").lower()

    # user_in_to: does the user's address appear in the To header?
    user_email = ""
    try:
        from app.models import User
        _u = db.session.get(User, user_id)
        if _u:
            user_email = _u.email.lower()
    except Exception:
        user_email = ""
    to_value = _header(headers, "To").lower()
    user_in_to = bool(user_email and user_email in to_value)

    internal_ms = raw.get("internalDate")
    received_at = None
    if internal_ms:
        try:
            received_at = datetime.fromtimestamp(int(internal_ms) / 1000, tz=timezone.utc)
        except (TypeError, ValueError):
            received_at = None

    thread = (
        db.session.query(Thread)
        .filter(Thread.account_id == account.id, Thread.subject == subject)
        .order_by(Thread.last_message_at.desc())
        .first()
    )
    if not thread:
        thread = Thread(
            account_id=account.id,
            subject=subject or "(no subject)",
            last_message_at=received_at or datetime.now(timezone.utc),
        )
        db.session.add(thread)
        db.session.flush()

    # Thread context signals.
    thread_msgs = (
        db.session.query(Message)
        .filter(Message.thread_id == thread.id, Message.id != None)  # noqa: E711
        .all()
    )
    thread_message_count = len(thread_msgs) + 1
    user_replied_before = any(
        m.from_email.lower() == user_email for m in thread_msgs if user_email
    )
    # Last message (by received_at) sender.
    last_msg = max(thread_msgs, key=lambda m: m.received_at or m.created_at) if thread_msgs else None
    user_sent_last = bool(last_msg and last_msg.from_email.lower() == user_email) if last_msg else False

    message = Message(
        thread_id=thread.id,
        user_id=user_id,
        account_id=account.id,
        provider_message_id=gmail_id,
        from_name=from_name,
        from_email=from_email,
        snippet=snippet[:1000],
        body_excerpt=excerpt,
        received_at=received_at or datetime.now(timezone.utc),
        archived=False,
        list_unsubscribe=list_unsubscribe,
        precedence_bulk=precedence_bulk,
        auto_submitted=auto_submitted,
        noreply_sender=noreply_sender,
        has_calendar_invite=has_calendar_invite,
        user_in_to=user_in_to,
        thread_message_count=thread_message_count,
        user_replied_before=user_replied_before,
        user_sent_last=user_sent_last,
    )
    db.session.add(message)
    db.session.flush()

    # Triage through rules first, then AI; falls back to mock + logs
    # when the Gemini budget is exhausted.
    try:
        triage_message(message, user_id)
    except Exception as exc:  # triage must never break a sync
        log_action(
            user_id,
            "triage_error",
            f"message {message.id}: {type(exc).__name__}",
        )

    log_action(
        user_id,
        "message_synced",
        f"account {account.id}: {from_name} <{from_email}>",
    )
    return message


def sync_account(app, user_id: str, account_id: str, limit: int | None = None) -> dict:
    """Sync the newest messages for one Google account.

    Returns ``{"synced": n, "account_id": ..., "status": ...}``.
    """
    with app.app_context():
        account = db.session.get(Account, account_id)
        if not account or account.user_id != user_id:
            return {"synced": 0, "error": "account_not_found"}
        if account.provider != "google":
            return {"synced": 0, "error": "not_google_account"}

        limit = limit or int(app.config.get("SYNC_LIMIT", 20) or 20)
        access_token = _access_token(app, account)
        if access_token is None:
            return {
                "synced": 0,
                "account_id": account.id,
                "status": account.status,
                "error": "needs_reconnect",
            }

        messages = _sync_messages(app, account, access_token, limit)
        synced = 0
        for raw in messages:
            if _store_message(app, account, raw, user_id):
                synced += 1

        account.last_sync = datetime.now(timezone.utc)
        account.status = "connected"
        db.session.add(account)
        db.session.commit()

        log_action(
            user_id,
            "sync_completed",
            f"account {account.id}: synced {synced} messages",
        )
        return {
            "synced": synced,
            "account_id": account.id,
            "status": account.status,
        }
