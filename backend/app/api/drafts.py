"""Drafts blueprint — generate, edit, approval-gated send, 8 second undo."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from ..extensions import db, scheduler
from ..jobs import generate_draft, send_pending
from ..models import Account, Draft, Message, PendingSend, Settings
from ..schemas.drafts import (
    DraftCreateRequest,
    DraftPatchRequest,
    DraftResponse,
    DraftSendResponse,
)
from ..services.audit import log_action
from ..services.draft_guard import extract_placeholders, placeholders_remaining
from ..services.sync import send_gmail
from ._scope import active_account_criterion

bp = Blueprint("drafts", __name__)

UNDO_SECONDS = 8

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")

_LEVELS = {"read_only": 0, "read_draft": 1, "read_draft_send": 2}


def _err(code: str, message: str, status: int = 400):
    return jsonify({"error": {"code": code, "message": message}}), status


def _real_send_enabled() -> bool:
    value = str(current_app.config.get("REAL_SEND_ENABLED", "false")).strip().lower()
    return value in ("1", "true", "yes", "on")


def _send_account(user_id: str) -> Account | None:
    """The Gmail account a new message should be sent from."""
    settings = db.session.get(Settings, user_id)
    if settings and settings.active_account_id:
        account = db.session.get(Account, settings.active_account_id)
        if account and account.user_id == user_id and account.provider == "google":
            return account
    return (
        db.session.query(Account)
        .filter(
            Account.user_id == user_id,
            Account.provider == "google",
            Account.status == "connected",
        )
        .order_by(Account.created_at.desc())
        .first()
    )



def _access_level(user_id: str) -> str:
    settings = db.session.get(Settings, user_id)
    return settings.access_level if settings else "read_draft"


def _rank(level: str) -> int:
    return _LEVELS.get(level, 0)


def _get_message(user_id: str, message_id: str) -> Message | None:
    q = (
        db.session.query(Message)
        .filter(Message.id == message_id, Message.user_id == user_id)
    )
    criterion = active_account_criterion(Message, user_id)
    if criterion is not None:
        q = q.filter(criterion)
    return q.first()


def _get_draft(user_id: str, draft_id: str) -> Draft | None:
    q = (
        db.session.query(Draft)
        .filter(Draft.id == draft_id, Draft.user_id == user_id)
    )
    criterion = active_account_criterion(Draft, user_id)
    if criterion is not None:
        q = q.filter(criterion)
    return q.first()


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _draft_json(draft: Draft) -> dict:
    data = DraftResponse.model_validate(draft, from_attributes=True).model_dump(mode="json")
    # The frontend and API clients receive both draft fields and metadata.
    data["draft"] = data.copy()
    data["placeholders"] = draft.placeholders
    data["warnings"] = draft.warnings
    data["assumptions"] = draft.assumptions
    return data


def _schedule(func, run_date, args, job_id: str, inline: bool = False) -> None:
    """Queue a one-off APScheduler job; run inline when the scheduler is off (tests)."""
    if scheduler.running:
        scheduler.add_job(
            func,
            "date",
            run_date=run_date,
            args=args,
            id=job_id,
            replace_existing=True,
        )
    elif inline:
        func(*args)


def queue_send_for_draft(draft: Draft) -> tuple[PendingSend, datetime]:
    """Queue an already validated draft on the normal 8 second send path.

    Returns the pending row and the timezone-aware ``send_at`` (SQLAlchemy
    reloads SQLite datetimes as naive after the commit, so callers must not
    read it back from the row for display).
    """
    now = datetime.now(timezone.utc)
    send_at = now + timedelta(seconds=UNDO_SECONDS)

    pending = (
        db.session.query(PendingSend)
        .filter(PendingSend.draft_id == draft.id)
        .first()
    )
    if pending is None:
        pending = PendingSend(draft_id=draft.id, send_at=send_at, cancelled=False)
        db.session.add(pending)
    else:
        pending.send_at = send_at
        pending.cancelled = False

    draft.status = "queued"
    db.session.add(draft)
    db.session.commit()

    app = current_app._get_current_object()
    _schedule(
        send_pending,
        send_at,
        (app, pending.id),
        f"send_pending:{pending.id}",
        inline=False,
    )
    return pending, send_at


@bp.post("/mail/<string:message_id>/drafts")
@jwt_required()
def create_draft(message_id: str):
    user_id = get_jwt_identity()

    message = _get_message(user_id, message_id)
    if not message:
        return _err("not_found", "Message not found.", 404)

    if _rank(_access_level(user_id)) < _rank("read_draft"):
        return _err(
            "access_denied",
            "Your access level does not allow drafting replies.",
            403,
        )

    try:
        data = DraftCreateRequest(**request.get_json(force=True) or {})
    except Exception as exc:
        return _err("invalid_request", str(exc) or "Invalid request body.", 400)

    draft = Draft(
        message_id=message.id,
        user_id=user_id,
        account_id=message.account_id,
        body="",
        status="generating",
        version=1,
    )
    db.session.add(draft)
    db.session.commit()

    log_action(
        user_id,
        "draft_requested",
        f"message {message.id}: style={data.style}",
    )

    app = current_app._get_current_object()
    _schedule(
        generate_draft,
        datetime.now(timezone.utc),
        (app, draft.id, data.style),
        f"generate_draft:{draft.id}",
        inline=True,
    )

    db.session.refresh(draft)
    return jsonify({"draft_id": draft.id, "status": draft.status}), 202


@bp.get("/drafts/<string:draft_id>")
@jwt_required()
def get_draft(draft_id: str):
    user_id = get_jwt_identity()
    draft = _get_draft(user_id, draft_id)
    if not draft:
        return _err("not_found", "Draft not found.", 404)
    data = _draft_json(draft)
    import json

    data["placeholders"] = draft.placeholders
    data["warnings"] = draft.warnings
    data["assumptions"] = draft.assumptions
    return jsonify(data), 200


@bp.patch("/drafts/<string:draft_id>")
@jwt_required()
def patch_draft(draft_id: str):
    user_id = get_jwt_identity()

    draft = _get_draft(user_id, draft_id)
    if not draft:
        return _err("not_found", "Draft not found.", 404)

    if _rank(_access_level(user_id)) < _rank("read_draft"):
        return _err("access_denied", "Your access level does not allow editing drafts.", 403)

    if draft.status not in ("proposed", "edited"):
        return _err(
            "invalid_state",
            "This draft cannot be edited right now.",
            409,
        )

    try:
        data = DraftPatchRequest(**request.get_json(force=True) or {})
    except Exception as exc:
        return _err("invalid_request", str(exc) or "Invalid request body.", 400)

    body = re.sub(r"<[^>]*>", "", data.body or "").strip()
    if not body:
        return _err("invalid_request", "Draft body cannot be empty.", 400)

    draft.body = body
    draft.placeholders = ", ".join(extract_placeholders(body)) or None
    draft.status = "edited"
    draft.version += 1
    db.session.add(draft)
    db.session.commit()

    log_action(user_id, "draft_edited", f"draft {draft.id}: version={draft.version}")

    return jsonify(_draft_json(draft)), 200


@bp.post("/drafts/<string:draft_id>/send")
@jwt_required()
def send_draft(draft_id: str):
    user_id = get_jwt_identity()

    draft = _get_draft(user_id, draft_id)
    if not draft:
        return _err("not_found", "Draft not found.", 404)

    if _access_level(user_id) != "read_draft_send":
        return _err(
            "access_denied",
            "Sending needs the read, draft and send access level.",
            403,
        )

    sender = db.session.get(Account, draft.account_id) if draft.account_id else None
    if (
        _real_send_enabled()
        and sender is not None
        and sender.provider == "google"
        and "gmail.send" not in (sender.scopes or "")
    ):
        return _err(
            "send_scope_missing",
            "Reconnect Gmail and allow sending to send this reply.",
            403,
        )

    if draft.status not in ("proposed", "edited"):
        return _err("invalid_state", "This draft is not ready to send.", 409)

    # Block send while unfilled placeholders remain.
    if placeholders_remaining(draft.body or ""):
        return _err(
            "placeholders_remaining",
            "Fill in the highlighted [brackets] before sending.",
            409,
        )

    existing = (
        db.session.query(PendingSend)
        .filter(PendingSend.draft_id == draft.id)
        .first()
    )
    if existing is not None and not existing.cancelled:
        return _err("invalid_state", "This draft is already queued to send.", 409)

    pending, send_at = queue_send_for_draft(draft)

    message = db.session.get(Message, draft.message_id)
    name = message.from_name if message else "unknown"
    log_action(
        user_id,
        "send_queued",
        f"Queued reply to {name} (draft {draft.id})",
        approved_by_user=True,
    )

    return jsonify(
        DraftSendResponse(
            undo_token=pending.id, send_at=send_at.isoformat()
        ).model_dump()
    ), 200


@bp.post("/drafts/<string:draft_id>/undo")
@jwt_required()
def undo_send(draft_id: str):
    user_id = get_jwt_identity()

    draft = _get_draft(user_id, draft_id)
    if not draft:
        return _err("not_found", "Draft not found.", 404)

    if _access_level(user_id) != "read_draft_send":
        return _err(
            "access_denied",
            "Sending needs the read, draft and send access level.",
            403,
        )

    pending = draft.pending_send
    if not pending or pending.cancelled:
        return _err("no_pending_send", "There is no queued send to undo.", 404)

    send_at = _as_utc(pending.send_at)
    if send_at is not None and datetime.now(timezone.utc) >= send_at:
        return _err(
            "window_closed",
            "The 8 second window closed. The message was sent.",
            409,
        )

    pending.cancelled = True
    draft.status = "edited"
    db.session.add(pending)
    db.session.add(draft)
    db.session.commit()

    if scheduler.running:
        job = scheduler.get_job(f"send_pending:{pending.id}")
        if job:
            scheduler.remove_job(f"send_pending:{pending.id}")

    log_action(
        user_id,
        "send_cancelled",
        f"Send cancelled for draft {draft.id}",
        approved_by_user=True,
    )

    return jsonify({"message": "Send undone."}), 200


@bp.post("/messages/send")
@jwt_required()
def send_new_message():
    """Send a brand-new message through the connected Gmail account.

    The composer used to only simulate a send. A new message has no draft row,
    so it is sent immediately and recorded in the audit log; there is no undo
    window for a real delivery.
    """
    user_id = get_jwt_identity()

    if _rank(_access_level(user_id)) < _rank("read_draft_send"):
        return _err(
            "access_denied",
            "Sending needs the read, draft and send access level.",
            403,
        )

    data = request.get_json(silent=True) or {}
    to = str(data.get("to") or "").strip()
    subject = str(data.get("subject") or "").strip() or "(no subject)"
    body = str(data.get("body") or "").strip()

    if not _EMAIL_RE.match(to):
        return _err("invalid_recipient", "Enter a valid recipient email address.", 400)
    if not body:
        return _err("empty_message", "The message is empty.", 400)
    if len(subject) > 500 or len(body) > 200_000:
        return _err("invalid_request", "That message is too long to send.", 400)

    if not _real_send_enabled():
        return _err(
            "send_disabled",
            "Sending is turned off on this server. Enable REAL_SEND_ENABLED first.",
            403,
        )

    account = _send_account(user_id)
    if account is None:
        return _err("no_account", "Connect a Gmail account before sending.", 409)
    if "gmail.send" not in (account.scopes or ""):
        return _err(
            "send_scope_missing",
            "Reconnect Gmail and allow sending to use Send.",
            403,
        )

    sent = send_gmail(current_app._get_current_object(), account, to, subject, body)
    if not sent:
        return _err("send_failed", "Gmail did not accept the message. Try again.", 502)

    log_action(
        user_id,
        "send",
        f"Sent new message to {to}",
        approved_by_user=True,
    )

    return jsonify({"sent": True, "to": to, "subject": subject}), 200
