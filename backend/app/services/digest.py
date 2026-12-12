"""Digest builder shared by `GET /digest` and the morning digest job."""
from __future__ import annotations

from datetime import datetime, timezone

from ..extensions import db
from ..models import CalendarEvent, Message, Reminder, Settings, Task
from ..models.account import Account


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _active_account_id(user_id: str) -> str | None:
    settings = db.session.get(Settings, user_id)
    return settings.active_account_id if settings else None


def build_digest_payload(user_id: str) -> dict:
    """Urgent items, upcoming meetings and follow-ups for one user."""
    now = datetime.now(timezone.utc)
    active_account_id = _active_account_id(user_id)

    messages = (
        db.session.query(Message)
        .filter(Message.user_id == user_id, Message.archived.is_(False))
        .order_by(Message.received_at.desc())
        .limit(50)
        .all()
    )
    if active_account_id is not None:
        messages = [m for m in messages if m.account_id == active_account_id]

    urgent_items: list[str] = []
    for message in messages:
        if message.category != 0:
            continue
        snoozed = _utc(message.snoozed_until)
        if snoozed is not None and snoozed > now:
            continue
        subject = message.thread.subject if message.thread else ""
        urgent_items.append(
            f"{message.from_name}: {subject}" if subject else message.from_name
        )
        if len(urgent_items) >= 5:
            break

    accounts = (
        db.session.query(Account).filter(Account.user_id == user_id).all()
    )
    account_ids = [a.id for a in accounts]
    meetings: list[str] = []
    if account_ids:
        events = (
            db.session.query(CalendarEvent)
            .filter(
                CalendarEvent.account_id.in_(account_ids),
                CalendarEvent.start >= now,
            )
            .order_by(CalendarEvent.start.asc())
            .limit(5)
            .all()
        )
        for event in events:
            start = _utc(event.start)
            label = event.attendees or "Meeting"
            meetings.append(
                f"{start.strftime('%H:%M')}  {label}" if start else label
            )

    followups = []
    reminder_rows = (
        db.session.query(Reminder, Message)
        .join(Message, Reminder.message_id == Message.id)
        .filter(Message.user_id == user_id)
        .order_by(Reminder.remind_at.asc())
        .limit(10)
        .all()
    )
    if active_account_id is not None:
        reminder_rows = [(r, m) for r, m in reminder_rows if m.account_id == active_account_id]
    for _reminder, message in reminder_rows:
        subject = message.thread.subject if message.thread else ""
        label = f"Follow up with {message.from_name}"
        if subject:
            label = f"{label}: {subject}"
        followups.append(label)

    followups.extend(
        task.title
        for task in db.session.query(Task)
        .filter(Task.user_id == user_id, Task.status.in_(("suggested", "open")))
        .order_by(Task.created_at.desc())
        .limit(10)
        .all()
        if active_account_id is None or task.account_id == active_account_id
    )

    return {
        "urgent": urgent_items,
        "meetings": meetings,
        "followups": followups,
        "generated_at": now.isoformat(),
    }
