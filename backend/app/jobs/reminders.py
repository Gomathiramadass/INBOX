"""Follow-up reminders — hourly check for sent mail without a reply."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.extensions import db
from app.models import Draft, Message, Outbox, Reminder, Settings, User


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _active_account_id(user_id: str) -> str | None:
    settings = db.session.get(Settings, user_id)
    return settings.active_account_id if settings else None


def check_followups_for_user(
    user_id: str, now: datetime | None = None
) -> list[str]:
    """Create at most one no-reply reminder per sent message for one user.

    Returns the ids of the reminders that were created. Calling this again is
    safe: an existing reminder for the same message is left untouched.
    """
    current = now or datetime.now(timezone.utc)

    settings = db.session.get(Settings, user_id)
    if settings is None:
        return []

    window_days = max(0, int(settings.followup_days or 0))
    if window_days == 0:
        return []

    active_account_id = _active_account_id(user_id)

    rows = (
        db.session.query(Outbox, Draft, Message)
        .join(Draft, Outbox.draft_id == Draft.id)
        .join(Message, Draft.message_id == Message.id)
        .filter(Draft.user_id == user_id, Message.user_id == user_id)
        .all()
    )

    created: list[str] = []
    for outbox, _draft, message in rows:
        if active_account_id is not None and message.account_id != active_account_id:
            continue

        sent_at = _as_utc(outbox.created_at)
        if sent_at is None:
            continue

        deadline = sent_at + timedelta(days=window_days)
        if current < deadline:
            continue

        # Any later inbound message in the same thread counts as a reply. The
        # message this draft replied to is never itself a reply.
        replied = (
            db.session.query(Message)
            .filter(
                Message.thread_id == message.thread_id,
                Message.id != message.id,
                Message.received_at > outbox.created_at,
            )
            .first()
        )
        if replied is not None:
            continue

        existing = (
            db.session.query(Reminder)
            .filter_by(message_id=message.id, type="no_reply")
            .first()
        )
        if existing is not None:
            continue

        reminder = Reminder(
            message_id=message.id,
            remind_at=deadline,
            type="no_reply",
        )
        db.session.add(reminder)
        db.session.flush()
        created.append(reminder.id)

    if created:
        db.session.commit()
    return created


def check_followups(app) -> None:
    """Hourly job: check every user for sent mail that needs a nudge."""
    with app.app_context():
        user_ids = db.session.execute(select(User.id)).scalars().all()
        for user_id in user_ids:
            check_followups_for_user(user_id)
