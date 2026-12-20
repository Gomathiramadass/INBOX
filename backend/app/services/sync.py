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

# How much body text we keep. The full text feeds the reader and the draft
# model; the excerpt is only the list preview.
MAX_BODY_CHARS = 60_000
BODY_EXCERPT_CHARS = 2_000

# account_id -> UTC time before which a rejected refresh token is not retried.
# In-memory (single-process dev server), like the OAuth state map.
_REFRESH_RETRY_AFTER: dict[str, datetime] = {}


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


def _refresh_access_token(app, account: Account, force: bool = False) -> str | None:
    """Refresh an expired access token.

    A transient network/5xx failure must not disconnect the account: only a
    real ``invalid_grant`` marks it ``needs_reconnect``. Reconnect attempts are
    rate-limited per account so a revoked token does not hammer Google.
    """
    now = datetime.now(timezone.utc)
    if not force:
        blocked_until = _REFRESH_RETRY_AFTER.get(account.id)
        if blocked_until and blocked_until > now:
            return None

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

    try:
        resp = requests.post(
            GOOGLE_TOKEN_URI,
            data={
                "client_id": app.config.get("GOOGLE_CLIENT_ID", ""),
                "client_secret": app.config.get("GOOGLE_CLIENT_SECRET", ""),
                "refresh_token": refresh,
                "grant_type": "refresh_token",
            },
            timeout=20,
        )
    except requests.RequestException as exc:
        # Google unreachable: keep the account connected and try next cycle.
        log_action(
            account.user_id,
            "token_refresh_error",
            f"account {account.id}: {type(exc).__name__}",
        )
        return None

    token: dict = {}
    if resp.status_code == 200:
        try:
            token = resp.json() or {}
        except ValueError:
            token = {}

    if resp.status_code != 200 or not token.get("access_token"):
        error = ""
        try:
            error = str((resp.json() or {}).get("error") or "")
        except ValueError:
            error = ""
        transient = resp.status_code == 429 or resp.status_code >= 500 or not error
        if transient:
            log_action(
                account.user_id,
                "token_refresh_error",
                f"account {account.id}: HTTP {resp.status_code}",
            )
            return None
        account.status = "needs_reconnect"
        db.session.add(account)
        db.session.commit()
        _REFRESH_RETRY_AFTER[account.id] = now + timedelta(minutes=5)
        log_action(
            account.user_id,
            "token_expired",
            f"account {account.id}: refresh rejected ({error})",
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
    _REFRESH_RETRY_AFTER.pop(account.id, None)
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
    """Return a usable access token, refreshing when needed.

    A previously failed refresh does not permanently disable the account: as
    long as a refresh token is stored, the next sync attempts to recover it.
    """
    token = decrypt_token(account.token_enc)
    expiry = _as_utc(account.token_expiry)
    expired = bool(expiry and expiry <= datetime.now(timezone.utc))
    if not token or expired or account.status == "needs_reconnect":
        return _refresh_access_token(app, account)
    return token


def _decode_b64url(data: str) -> str:
    try:
        padding = b"=" * (-len(data) % 4)
        raw = base64.urlsafe_b64decode(data.encode("ascii") + padding)
        return raw.decode("utf-8", "replace")
    except Exception:
        return ""


def _html_to_text(doc: str) -> str:
    """Turn an HTML mail body into readable plain text (stdlib only)."""
    import html as _html

    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", doc)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|li|tr|h[1-6])>", "\n", text)
    text = re.sub(r"(?i)<li\b[^>]*>", "\n• ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = _html.unescape(text)
    text = re.sub(r"[ \t\u00a0]+", " ", text)
    text = re.sub(r"\n\s*\n\s*\n+", "\n\n", text)
    return text.strip()


def _collect_body_parts(part: dict, plain: list[str], html_parts: list[str]) -> None:
    """Walk a (possibly nested) Gmail payload and collect text parts."""
    if not isinstance(part, dict):
        return
    mime = (part.get("mimeType") or "").lower()
    data = (part.get("body") or {}).get("data")
    if data:
        decoded = _decode_b64url(data)
        if decoded.strip():
            if mime == "text/html":
                html_parts.append(decoded)
            elif mime in ("text/plain", "") or mime.startswith("text/"):
                plain.append(decoded)
    for child in part.get("parts") or []:
        _collect_body_parts(child, plain, html_parts)


def _gmail_body(payload: dict) -> str:
    """Extract the readable text body from a Gmail message payload.

    Handles nested multipart (mixed → alternative) and HTML-only mail, which
    is the common case: before this, HTML-only mail produced an empty body and
    the UI fell back to the 2-line snippet.
    """
    plain: list[str] = []
    html_parts: list[str] = []
    _collect_body_parts(payload or {}, plain, html_parts)
    if plain:
        # De-duplicate identical alternative parts.
        seen: set[str] = set()
        chunks: list[str] = []
        for chunk in plain:
            key = chunk.strip()
            if key and key not in seen:
                seen.add(key)
                chunks.append(chunk.strip())
        return "\n\n".join(chunks)
    for doc in html_parts:
        text = _html_to_text(doc)
        if text:
            return text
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

    def _list(token: str):
        return requests.get(
            f"{GMAIL_API}/messages",
            headers=_auth_headers(token),
            params={"maxResults": limit},
            timeout=20,
        )

    try:
        resp = _list(access_token)
    except requests.RequestException as exc:
        log_action(
            account.user_id,
            "sync_error",
            f"account {account.id}: list failed ({type(exc).__name__})",
        )
        return []

    if resp.status_code == 401:
        # The access token was rejected even though we believed it was fresh.
        # Refresh once and replay instead of disconnecting the account.
        retry_token = _refresh_access_token(app, account, force=True)
        if retry_token:
            try:
                resp = _list(retry_token)
            except requests.RequestException:
                return []
        if resp.status_code == 401:
            account.status = "needs_reconnect"
            db.session.add(account)
            db.session.commit()
            _REFRESH_RETRY_AFTER.setdefault(
                account.id, datetime.now(timezone.utc) + timedelta(minutes=5)
            )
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
    if not ids:
        return []

    # Skip messages we already have: re-downloading 20 full bodies on every
    # 30s sync made the job slow enough to overlap itself and stall the UI.
    known = {
        row[0]
        for row in db.session.query(Message.provider_message_id)
        .filter(
            Message.account_id == account.id,
            Message.provider_message_id.in_(ids),
        )
        .all()
    }
    messages: list[dict] = []
    for gmail_id in ids:
        if gmail_id in known:
            continue
        try:
            mr = requests.get(
                f"{GMAIL_API}/messages/{gmail_id}",
                headers=_auth_headers(access_token),
                params={"format": "full"},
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

    # Deduplicate per mailbox. Two logins may legitimately connect the same
    # Gmail address; each must see its own copy of the mail.
    already = db.session.query(Message.id).filter_by(
        provider_message_id=gmail_id,
        account_id=account.id,
    ).first()
    if already:
        return None

    payload = raw.get("payload", {}) or {}
    headers = payload.get("headers", []) or []
    from_value = _header(headers, "From")
    from_name, from_email = _parse_address(from_value)
    subject = _header(headers, "Subject")
    snippet = raw.get("snippet", "") or ""
    body = _gmail_body(payload).strip()
    full_body = body[:MAX_BODY_CHARS] if body else ""
    excerpt = full_body[:BODY_EXCERPT_CHARS] if full_body else snippet[:BODY_EXCERPT_CHARS]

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

    # Gmail's messages.list returns both inbox and sent mail. Mark sent copies
    # as direction="sent" so own replies never pollute received lanes or get
    # triaged/drafted again. The SENT label is authoritative; the From address
    # is a fallback for payloads without labels.
    labels = {str(label).upper() for label in (raw.get("labelIds") or [])}
    owner_email = (getattr(account, "email", "") or user_email or "").lower()
    is_sent = "SENT" in labels or bool(owner_email and from_email.lower() == owner_email)
    direction = "sent" if is_sent else "received"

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
        body_text=full_body or None,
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
        direction=direction,
    )
    db.session.add(message)
    db.session.flush()

    # Triage received mail only. Sent copies need no category, asks or reply
    # suggestions and must not feed sender statistics/tasks.
    if direction == "received":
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
        f"account {account.id}: {from_name} <{from_email}> direction={direction}",
    )

    # Push the new mail to an open workspace immediately (no refresh needed).
    try:
        from app.api.mail import _sse_publish

        _sse_publish(
            user_id,
            {
                "type": "new_mail",
                "message": {
                    "id": message.id,
                    "thread_id": message.thread_id,
                    "from_name": message.from_name,
                    "from_email": message.from_email,
                    "subject": thread.subject,
                    "snippet": message.snippet,
                    "category": message.category,
                    "confidence": message.confidence,
                    "source": message.source,
                    "reason": message.reason,
                    "needs_review": message.needs_review,
                    "received_at": (
                        message.received_at.isoformat() if message.received_at else None
                    ),
                    "archived": message.archived,
                    "account_id": message.account_id,
                },
            },
        )
    except Exception:  # live update must never break a sync
        pass
    return message


def backfill_bodies(
    app,
    user_id: str | None = None,
    account_id: str | None = None,
    limit: int = 100,
) -> dict:
    """Fetch and store full bodies for mail synced before bodies were kept.

    Older rows only carry a 2,000-character excerpt (or the snippet), so they
    cannot show the whole mail. Re-fetching them from Gmail once fixes that
    without duplicating messages. Network errors are skipped, never raised.
    """
    from app.services.body_cleaner import clean_body

    with app.app_context():
        q = db.session.query(Message).filter(
            Message.body_text.is_(None),
            Message.provider_message_id.is_not(None),
        )
        if user_id:
            q = q.filter(Message.user_id == user_id)
        if account_id:
            q = q.filter(Message.account_id == account_id)
        rows = q.order_by(Message.received_at.desc()).limit(max(1, limit)).all()

        tokens: dict[str, str | None] = {}
        filled = 0
        for message in rows:
            acct = db.session.get(Account, message.account_id) if message.account_id else None
            if not acct or acct.provider != "google":
                continue
            if acct.id not in tokens:
                tokens[acct.id] = _access_token(app, acct)
            token = tokens[acct.id]
            if not token:
                continue
            try:
                resp = requests.get(
                    f"{GMAIL_API}/messages/{message.provider_message_id}",
                    headers=_auth_headers(token),
                    params={"format": "full"},
                    timeout=20,
                )
                if resp.status_code != 200:
                    continue
                raw = resp.json() or {}
                text = _gmail_body(raw.get("payload", {}) or "").strip()
            except Exception:
                continue
            if not text:
                continue
            full = text[:MAX_BODY_CHARS]
            message.body_text = full
            message.body_excerpt = full[:BODY_EXCERPT_CHARS]
            cleaned = clean_body(full, max_chars=8000)
            if cleaned:
                message.clean_body = cleaned
            db.session.add(message)
            filled += 1

        db.session.commit()
        log_action(
            user_id or "system",
            "backfill_bodies",
            f"filled={filled} scanned={len(rows)}",
        )
        return {"scanned": len(rows), "filled": filled}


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
                "error": (
                    "needs_reconnect"
                    if account.status == "needs_reconnect"
                    else "token_unavailable"
                ),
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
