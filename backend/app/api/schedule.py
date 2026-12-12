"""Scheduling blueprint — mock calendar slots, send options, confirm.

The provider interface lives in ``app.services.calendar``. This module only
guards access, persists proposals, and routes the two human-approval actions:

* ``send-options`` queues a normal draft through the 8 second send path and
  never touches the calendar;
* ``confirm`` is the only route that creates a CalendarEvent.
"""
from __future__ import annotations

from datetime import datetime, timezone

from flask import Blueprint, jsonify

from flask_jwt_extended import get_jwt_identity, jwt_required

from ..extensions import db
from ..models import Account, Draft, Message, SlotProposal, User
from ..services.audit import log_action
from ..services.calendar import get_calendar
from .drafts import _access_level, _rank, queue_send_for_draft
from ._scope import active_account_criterion

bp = Blueprint("schedule", __name__)


def _err(code: str, message: str, status: int = 400):
    return jsonify({"error": {"code": code, "message": message}}), status


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _has_level(user_id: str, minimum: str) -> bool:
    return _rank(_access_level(user_id)) >= _rank(minimum)


def _message_for(user_id: str, message_id: str) -> Message | None:
    q = (
        db.session.query(Message)
        .filter(Message.id == message_id, Message.user_id == user_id)
    )
    criterion = active_account_criterion(Message, user_id)
    if criterion is not None:
        q = q.filter(criterion)
    return q.first()


def _slot_for(user_id: str, slot_id: str) -> SlotProposal | None:
    """Slot lookups are user-scoped through the owning message."""
    q = (
        db.session.query(SlotProposal)
        .join(Message, SlotProposal.message_id == Message.id)
        .filter(SlotProposal.id == slot_id, Message.user_id == user_id)
    )
    criterion = active_account_criterion(Message, user_id)
    if criterion is not None:
        q = q.filter(criterion)
    return q.first()


def _account_for(user_id: str) -> Account:
    account = (
        db.session.query(Account).filter(Account.user_id == user_id).first()
    )
    if account is not None:
        return account

    user = db.session.get(User, user_id)
    account = Account(
        user_id=user_id,
        provider="demo",
        email=user.email if user else "",
        status="active",
    )
    db.session.add(account)
    db.session.commit()
    return account


def _options_body(message: Message, proposals: list[SlotProposal], user_name: str = "") -> str:
    name = message.from_name or "there"
    lines = [f"Hi {name},", "", "Here are a few times that work for me:"]
    for proposal in proposals:
        start = _as_utc(proposal.start)
        end = _as_utc(proposal.end)
        if start is None or end is None:
            continue
        lines.append(
            f"- {start.strftime('%a %d %b, %H:%M')}\u2013{end.strftime('%H:%M')} "
            f"({proposal.tz})"
        )
    lines += ["", "Let me know which works best.", "", "Thanks,"]
    if user_name and user_name.strip():
        lines.append(user_name.strip())
    return "\n".join(lines)


@bp.post("/mail/<string:message_id>/slots")
@jwt_required()
def get_slots(message_id: str):
    user_id = get_jwt_identity()

    message = _message_for(user_id, message_id)
    if not message:
        return _err("not_found", "Message not found.", 404)

    if not _has_level(user_id, "read_draft"):
        return _err(
            "access_denied",
            "Your access level does not allow proposing meeting times.",
            403,
        )

    user = db.session.get(User, user_id)
    provider = get_calendar()
    slots = provider.free_slots(
        {
            "id": user_id,
            "email": user.email if user else "",
            "name": user.name if user else "",
        },
        days=5,
    )

    # Replace any previous unchosen proposals so re-opening the panel does not
    # accumulate stale rows. A confirmed choice is left alone.
    db.session.query(SlotProposal).filter(
        SlotProposal.message_id == message.id,
        SlotProposal.chosen.is_(False),
    ).delete(synchronize_session=False)

    saved: list[tuple[SlotProposal, dict]] = []
    for slot in slots[:3]:
        proposal = SlotProposal(
            message_id=message.id,
            account_id=message.account_id,
            start=datetime.fromisoformat(slot["start"]),
            end=datetime.fromisoformat(slot["end"]),
            tz=slot["tz"],
            note=slot["note"],
            chosen=False,
        )
        db.session.add(proposal)
        saved.append((proposal, slot))
    db.session.commit()

    payload = []
    for proposal, slot in saved:
        item = dict(slot)
        item["id"] = proposal.id
        item["message_id"] = message.id
        payload.append(item)

    return jsonify({"slots": payload}), 200


@bp.post("/slots/<string:slot_id>/send-options")
@jwt_required()
def send_options(slot_id: str):
    user_id = get_jwt_identity()

    proposal = _slot_for(user_id, slot_id)
    if not proposal:
        return _err("not_found", "Slot not found.", 404)

    if not _has_level(user_id, "read_draft_send"):
        return _err(
            "access_denied",
            "Sending needs the read, draft and send access level.",
            403,
        )

    message = db.session.get(Message, proposal.message_id)
    if not message:
        return _err("not_found", "Message not found.", 404)

    proposals = (
        db.session.query(SlotProposal)
        .filter(SlotProposal.message_id == message.id)
        .order_by(SlotProposal.start.asc())
        .all()
    )

    user = db.session.get(User, user_id)
    draft = Draft(
        message_id=message.id,
        user_id=user_id,
        account_id=message.account_id,
        body=_options_body(message, proposals, user.name if user else ""),
        status="proposed",
        version=1,
    )
    db.session.add(draft)
    db.session.commit()

    # This is the normal Draft -> PendingSend -> Outbox path. No calendar row.
    pending, send_at = queue_send_for_draft(draft)

    log_action(
        user_id,
        "meeting_options_queued",
        f"message {message.id}: options for slot {proposal.id} (draft {draft.id})",
        approved_by_user=True,
    )

    return jsonify(
        {
            "draft_id": draft.id,
            "undo_token": pending.id,
            "send_at": send_at.isoformat(),
        }
    ), 200


@bp.post("/slots/<string:slot_id>/confirm")
@jwt_required()
def confirm_slot(slot_id: str):
    user_id = get_jwt_identity()

    proposal = _slot_for(user_id, slot_id)
    if not proposal:
        return _err("not_found", "Slot not found.", 404)

    if not _has_level(user_id, "read_draft_send"):
        return _err(
            "access_denied",
            "Confirming a meeting needs the read, draft and send access level.",
            403,
        )

    message = db.session.get(Message, proposal.message_id)
    if not message:
        return _err("not_found", "Message not found.", 404)

    user = db.session.get(User, user_id)
    account = _account_for(user_id)
    start = _as_utc(proposal.start)
    end = _as_utc(proposal.end)
    attendees = (
        f"{message.from_name} <{message.from_email}>" if message else None
    )

    provider = get_calendar()
    event = provider.create_event(
        {
            "id": user_id,
            "account_id": account.id,
            "email": user.email if user else "",
        },
        start,
        end,
        attendees,
    )

    proposal.chosen = True
    db.session.add(proposal)
    db.session.commit()

    log_action(
        user_id,
        "calendar_event_created",
        f"slot {proposal.id}: {start.isoformat() if start else ''} ({proposal.tz})",
        approved_by_user=True,
    )

    return jsonify({"event": event, "slot_id": proposal.id}), 201
