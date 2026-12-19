"""Mail blueprint — list, read, reclassify, archive, snooze, undo, SSE stream."""
from __future__ import annotations

import json
import queue
import threading
import uuid
from datetime import datetime, timezone, timedelta
from flask import Blueprint, jsonify, request, Response, stream_with_context, make_response
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import select, func, or_

from ..extensions import db, limiter
from ..models import Message, Thread, Account, Feedback, Draft, Label
from ..schemas.mail import (
    MessageResponse, MailListResponse, ReclassifyRequest,
    ArchiveResponse, UndoRequest, SnoozeRequest
)
from ..services.triage import triage_message
from ..services.audit import log_action
from ._scope import active_account_criterion

bp = Blueprint("mail", __name__)

# In-memory undo token store (single-process dev server).
# token -> {"user_id", "message_id", "action": "archive"|"snooze", "original": dict}
UNDO_TOKENS: dict[str, dict] = {}

# SSE subscribers: list of queue.Queue objects
_SSE_SUBSCRIBERS: dict[str, list[queue.Queue]] = {}
_SSE_LOCK = threading.Lock()


def _sse_publish(user_id: str, message_dict: dict) -> None:
    """Publish a new-mail event to that user's open streams only."""
    with _SSE_LOCK:
        subscribers = list(_SSE_SUBSCRIBERS.get(user_id, []))
    dead: list[queue.Queue] = []
    for q in subscribers:
        try:
            q.put_nowait(message_dict)
        except queue.Full:
            dead.append(q)
    if dead:
        with _SSE_LOCK:
            live = _SSE_SUBSCRIBERS.get(user_id, [])
            _SSE_SUBSCRIBERS[user_id] = [q for q in live if q not in dead]


def _user_query(user_id: str):
    """Base query for messages owned by the user's active account."""
    q = db.session.query(Message).filter(Message.user_id == user_id)
    criterion = active_account_criterion(Message, user_id)
    if criterion is not None:
        q = q.filter(criterion)
    return q


def _active_now() -> datetime:
    return datetime.now(timezone.utc)


def _lane_counts_query(user_id: str, now: datetime):
    """Return list of 5 lane counts for active received mail.

    Sent mail has its own page/count and must never inflate a received lane.
    """
    counts = []
    for cat in range(5):
        cnt = (
            _user_query(user_id)
            .filter(
                Message.direction == "received",
                Message.archived.is_(False),
                Message.category == cat,
                or_(
                    Message.snoozed_until.is_(None),
                    Message.snoozed_until <= now,
                ),
            )
            .count()
        )
        counts.append(cnt or 0)
    return counts


def _sent_count_query(user_id: str, now: datetime) -> int:
    """Count active sent mail (separate from the 5 received lane counts)."""
    return (
        _user_query(user_id)
        .filter(
            Message.direction == "sent",
            Message.archived.is_(False),
            or_(
                Message.snoozed_until.is_(None),
                Message.snoozed_until <= now,
            ),
        )
        .count()
        or 0
    )


def _plain(value):
    """Un-escape Gmail's HTML entities so summaries read like real text."""
    import html as _html

    if value is None:
        return None
    return _html.unescape(str(value))


def _map_message(msg: Message, include_body: bool = False) -> dict:
    data = MessageResponse.model_validate(msg, from_attributes=True).model_dump(mode="json")
    # Gmail snippets arrive HTML-escaped (`&lt;`, `&amp;`, `&#39;`). Unescape on
    # the way out so the list, reader and drafts show the real characters.
    data["subject"] = _plain(msg.thread.subject) if msg.thread else ""
    data["snippet"] = _plain(data.get("snippet")) or ""
    data["summary"] = _plain(data.get("summary"))
    data["reason"] = _plain(data.get("reason"))
    data["asks"] = [_plain(a) for a in (data.get("asks") or [])]
    if include_body:
        # The reader needs the whole message, not the 2-line list preview.
        data["body"] = (msg.body_text or msg.clean_body or msg.body_excerpt or msg.snippet or "")
    return data


@bp.get("/mail")
@jwt_required()
def list_mail():
    user_id = get_jwt_identity()
    lane = request.args.get("lane", type=int)
    cursor = request.args.get("cursor")
    # "received" (default) feeds the 5 triage lanes, "sent" feeds the separate
    # Sent page and "all" returns both (used by integrations/debugging).
    direction = (request.args.get("direction") or "received").strip().lower()

    now = _active_now()
    q = _user_query(user_id).filter(Message.archived.is_(False))
    q = q.filter(
        or_(Message.snoozed_until.is_(None), Message.snoozed_until <= now)
    )

    if direction == "sent":
        q = q.filter(Message.direction == "sent")
    elif direction != "all":
        q = q.filter(Message.direction == "received")

    if lane is not None and direction != "sent":
        q = q.filter(Message.category == lane)

    q = q.order_by(Message.received_at.desc())

    if cursor:
        try:
            cursor_time = datetime.fromisoformat(cursor)
            q = q.filter(Message.received_at < cursor_time)
        except ValueError:
            pass

    per_page = 50
    messages = q.limit(per_page).all()

    lane_counts = _lane_counts_query(user_id, now)
    sent_count = _sent_count_query(user_id, now)

    next_cursor = None
    if len(messages) == per_page:
        next_cursor = messages[-1].received_at.isoformat()

    return jsonify(
        MailListResponse(
            messages=[_map_message(m) for m in messages],
            lane_counts=lane_counts,
            sent_count=sent_count,
            cursor=next_cursor,
        ).model_dump()
    ), 200


@bp.get("/mail/<string:message_id>")
@jwt_required()
def get_mail(message_id: str):
    user_id = get_jwt_identity()
    msg = _user_query(user_id).filter(Message.id == message_id).first()
    if not msg:
        return _err("not_found", "Message not found.", 404)

    # Auto-triage if not yet categorized
    if msg.confidence is None:
        result = triage_message(msg, user_id)
        msg.category = result["category"]
        msg.confidence = result["confidence"]
        db.session.add(msg)
        db.session.commit()

    data = _map_message(msg, include_body=True)
    data["body_truncated"] = bool(
        msg.body_text and len(msg.body_text) >= 60_000
    )
    latest_draft = (
        db.session.query(Draft)
        .filter(Draft.message_id == msg.id, Draft.user_id == user_id)
        .order_by(Draft.created_at.desc())
        .first()
    )
    data["draft_id"] = latest_draft.id if latest_draft else None
    return jsonify(data)


def _err(code: str, message: str, status: int = 400):
    return make_response(jsonify({"error": {"code": code, "message": message}}), status)


@bp.post("/mail/<string:message_id>/reclassify")
@jwt_required()
@limiter.limit("30 per minute")
def reclassify(message_id: str):
    user_id = get_jwt_identity()
    msg = _user_query(user_id).filter(Message.id == message_id).first()
    if not msg:
        return _err("not_found", "Message not found.", 404)

    try:
        data = ReclassifyRequest(**request.get_json(force=True) or {})
    except Exception as exc:
        return _err("invalid_request", str(exc) or "Invalid request body.", 400)

    old_category = msg.category
    msg.category = data.category
    db.session.add(msg)

    # Prompt 5: record correction for learned rules + sender stats
    from app.services.triage import record_triage_correction
    record_triage_correction(
        user_id,
        message_id,
        data.category,
        msg.from_email,
        msg.thread.subject if msg.thread else None,
        predicted_lane=old_category,
    )

    feedback = Feedback(
        user_id=user_id,
        target_type="message",
        target_id=message_id,
        rating=data.category,
    )
    db.session.add(feedback)
    db.session.commit()

    log_action(
        user_id, "reclassify",
        f"message {message_id}: category {old_category} -> {data.category}",
    )

    return jsonify(
        {"message": "Reclassified.", "category": data.category}
    ), 200


@bp.post("/mail/<string:message_id>/archive")
@jwt_required()
def archive(message_id: str):
    user_id = get_jwt_identity()
    msg = _user_query(user_id).filter(Message.id == message_id).first()
    if not msg:
        return _err("not_found", "Message not found.", 404)

    msg.archived = True
    db.session.add(msg)

    # Prompt 5: track archive without reading for sender stats
    from app.services.sender_stats import update_sender_stats
    update_sender_stats(user_id, msg.from_email, archived_without_reading=True)

    db.session.commit()

    undo_token = str(uuid.uuid4())
    UNDO_TOKENS[undo_token] = {
        "user_id": user_id,
        "message_id": message_id,
        "action": "archive",
        "original": {"archived": False},
        "created_at": _active_now().isoformat(),
    }

    log_action(user_id, "archive", f"message {message_id}")

    return jsonify(ArchiveResponse(undo_token=undo_token).model_dump()), 200


@bp.post("/mail/<string:message_id>/snooze")
@jwt_required()
def snooze(message_id: str):
    user_id = get_jwt_identity()
    msg = _user_query(user_id).filter(Message.id == message_id).first()
    if not msg:
        return _err("not_found", "Message not found.", 404)

    try:
        data = SnoozeRequest(**request.get_json(force=True) or {})
    except Exception as exc:
        return _err("invalid_request", str(exc) or "Invalid request body.", 400)

    until = datetime.fromisoformat(data.until)
    original_snoozed = msg.snoozed_until
    msg.snoozed_until = until
    db.session.add(msg)
    db.session.commit()

    undo_token = str(uuid.uuid4())
    UNDO_TOKENS[undo_token] = {
        "user_id": user_id,
        "message_id": message_id,
        "action": "snooze",
        "original": {"snoozed_until": original_snoozed.isoformat() if original_snoozed else None},
        "created_at": _active_now().isoformat(),
    }

    log_action(user_id, "snooze", f"message {message_id} until {data.until}")

    return jsonify(ArchiveResponse(undo_token=undo_token).model_dump()), 200


@bp.post("/mail/undo")
@jwt_required()
def undo():
    user_id = get_jwt_identity()
    try:
        data = UndoRequest(**request.get_json(force=True) or {})
    except Exception as exc:
        return _err("invalid_request", str(exc) or "Invalid request body.", 400)

    token = data.undo_token
    record = UNDO_TOKENS.get(token)
    if not record:
        return _err("invalid_token", "Undo token not found or already used.", 404)

    if record["user_id"] != user_id:
        return _err("not_found", "Message not found.", 404)

    # Token expires after 8 seconds
    created = datetime.fromisoformat(record["created_at"])
    if _active_now() - created > timedelta(seconds=8):
        del UNDO_TOKENS[token]
        return _err("window_closed", "The 8 second undo window has closed.", 409)

    msg = _user_query(user_id).filter(Message.id == record["message_id"]).first()
    if not msg:
        del UNDO_TOKENS[token]
        return _err("not_found", "Message not found.", 404)

    # Restore original state
    for field, value in record["original"].items():
        if field == "snoozed_until":
            msg.snoozed_until = datetime.fromisoformat(value) if value else None
        else:
            setattr(msg, field, value)
    db.session.add(msg)
    db.session.commit()

    del UNDO_TOKENS[token]

    log_action(user_id, "undo", f"message {record['message_id']}: {record['action']} undone")

    return jsonify({"message": "Undone."}), 200


@bp.get("/mail/stream")
@jwt_required()
def mail_stream():
    user_id = get_jwt_identity()

    def event_stream():
        q: queue.Queue = queue.Queue(maxsize=100)
        with _SSE_LOCK:
            _SSE_SUBSCRIBERS.setdefault(user_id, []).append(q)

        try:
            # Initial connected event
            yield f"data: {json.dumps({'type': 'connected'})}\n\n"

            while True:
                try:
                    item = q.get(timeout=25)
                    yield f"data: {json.dumps(item)}\n\n"
                except queue.Empty:
                    yield f": heartbeat\n\n"
        finally:
            with _SSE_LOCK:
                live = _SSE_SUBSCRIBERS.get(user_id, [])
                if q in live:
                    live.remove(q)
                if not live:
                    _SSE_SUBSCRIBERS.pop(user_id, None)

    return Response(
        stream_with_context(event_stream()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Label (training) endpoints ──────────────────────────────────────────

@bp.post("/labels")
@jwt_required()
def create_label():
    """Create a training label for a message (Settings -> Train)."""
    user_id = get_jwt_identity()
    try:
        data = request.get_json(force=True) or {}
        message_id = data.get("message_id")
        lane = data.get("lane")
        source = data.get("source", "train")
    except Exception:
        return _err("invalid_request", "Invalid request body.", 400)

    if not message_id or lane is None:
        return _err("invalid_request", "message_id and lane are required.", 400)

    msg = _user_query(user_id).filter(Message.id == message_id).first()
    if not msg:
        return _err("not_found", "Message not found.", 404)

    # Update message category, but remember the model's original guess so
    # accuracy can still be measured afterwards.
    original_lane = msg.category
    msg.category = lane
    msg.source = source
    db.session.add(msg)

    # Record as label + correction for learned rules + sender stats
    from app.services.triage import record_triage_correction
    record_triage_correction(
        user_id, message_id, lane, msg.from_email,
        msg.thread.subject if msg.thread else None,
        predicted_lane=original_lane,
    )

    db.session.commit()

    log_action(user_id, "label", f"message {message_id}: labeled as lane {lane}")

    return jsonify(
        {"message": "Label saved.", "label_id": message_id, "lane": lane}
    ), 200


@bp.get("/labels")
@jwt_required()
def list_labels():
    """Get all training labels for the current user."""
    user_id = get_jwt_identity()
    labels = (
        db.session.query(Label)
        .filter_by(user_id=user_id)
        .order_by(Label.created_at.desc())
        .all()
    )
    return jsonify({
        "labels": [
            {
                "id": l.id,
                "message_id": l.message_id,
                "lane": l.lane,
                "predicted_lane": l.predicted_lane,
                "source": l.source,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in labels
        ],
        "count": len(labels),
    }), 200


@bp.get("/labels/train")
@jwt_required()
def get_train_message():
    """Get an unlabeled message for training (Settings -> Train)."""
    user_id = get_jwt_identity()
    # Find a message that doesn't have a label yet
    labeled_ids = (
        db.session.query(Label.message_id)
        .filter_by(user_id=user_id)
        .all()
    )
    labeled_id_set = {row[0] for row in labeled_ids}

    # Messages the user skipped in this training session stay hidden until reload.
    skip_raw = request.args.get("skip", "") or ""
    skip_ids = [part.strip() for part in skip_raw.split(",") if part.strip()][:200]
    excluded = labeled_id_set | set(skip_ids)

    msg = (
        _user_query(user_id)
        .filter(Message.id.notin_(excluded) if excluded else True)
        .filter(Message.archived.is_(False))
        .order_by(Message.received_at.desc())
        .first()
    )

    if not msg:
        return jsonify({"message": None, "label_count": len(labeled_id_set)}), 200

    body = msg.body_text or msg.clean_body or msg.body_excerpt or ""
    return jsonify({
        "message": {
            "id": msg.id,
            "from_name": msg.from_name,
            "from_email": msg.from_email,
            "subject": msg.thread.subject if msg.thread else "",
            "snippet": msg.snippet,
            "body": body[:8_000],
            "category": msg.category,
        },
        "label_count": len(labeled_id_set),
    }), 200


__all__ = ["bp", "_sse_publish"]
