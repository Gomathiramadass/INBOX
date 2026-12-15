"""Delayed send job for the 8 second undo window.

`cancelled` is re-checked immediately before the write, never trusting the
delay alone. When ``REAL_SEND_ENABLED`` is true and the draft's account is a
connected Google account with the ``gmail.send`` scope, the reply is sent
through the real Gmail API; otherwise it lands in the local `outbox` table
(current demo behaviour).
"""
from __future__ import annotations

from datetime import datetime, timezone

from app.extensions import db, scheduler
from app.models import Account, Draft, Message, Outbox, PendingSend, User
from app.services.audit import log_action
from app.services.sync import send_gmail


def _real_send_enabled(app) -> bool:
    value = str(app.config.get("REAL_SEND_ENABLED", "false")).strip().lower()
    return value in ("1", "true", "yes", "on")


def _as_utc(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; treat stored values as UTC."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def send_pending(app, pending_id: str) -> None:
    """Send a queued draft at its `send_at` time unless cancelled."""
    with app.app_context():
        pending = db.session.get(PendingSend, pending_id)
        if not pending or pending.cancelled:
            return

        send_at = _as_utc(pending.send_at)
        now = datetime.now(timezone.utc)
        if send_at and now < send_at:
            # Fired early: wait for the real deadline instead of sending.
            if scheduler.running:
                scheduler.add_job(
                    send_pending,
                    "date",
                    run_date=send_at,
                    args=[app, pending_id],
                    id=f"send_pending:{pending_id}",
                    replace_existing=True,
                )
            return

        draft = db.session.get(Draft, pending.draft_id)
        if not draft or draft.status != "queued":
            return

        # Last-moment re-check: undo may have landed since this job started.
        db.session.refresh(pending)
        if pending.cancelled:
            return

        message = db.session.get(Message, draft.message_id)
        subject = draft.message.thread.subject if draft.message and draft.message.thread else ""
        if subject and not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"
        to = message.from_email if message else ""
        body = draft.body

        account = None
        if draft.account_id:
            account = db.session.get(Account, draft.account_id)

        real_send = (
            _real_send_enabled(app)
            and account is not None
            and account.provider == "google"
            and "gmail.send" in (account.scopes or "")
        )

        sent_via_gmail = False
        if real_send:
            sent_via_gmail = send_gmail(app, account, to, subject, body)

        if sent_via_gmail:
            draft.status = "sent"
            db.session.add(draft)
            # Create a new message record for the sent reply so it appears in
            # the inbox with direction="sent" (distinct from the original
            # received message). Only create one if we don't already have a
            # sent message for this draft.
            if message and message.account_id:
                existing_sent = db.session.query(Message).filter(
                    Message.account_id == message.account_id,
                    Message.user_id == draft.user_id,
                    Message.thread_id == message.thread_id,
                    Message.direction == "sent",
                    Message.from_email == message.from_email,
                ).first()
                if not existing_sent:
                    user = db.session.get(User, draft.user_id)
                    sent_message = Message(
                        thread_id=message.thread_id,
                        user_id=draft.user_id,
                        account_id=message.account_id,
                        provider_message_id=None,
                        from_name=user.name if user else "You",
                        from_email=user.email if user else "",
                        snippet=body[:1000] if body else "",
                        body_text=body,
                        received_at=datetime.now(timezone.utc),
                        archived=False,
                        direction="sent",
                    )
                    db.session.add(sent_message)
                    db.session.flush()
            action_detail = f"Sent reply via Gmail to {message.from_name if message else 'unknown'} (draft {draft.id})"
        else:
            outbox = Outbox(
                user_id=draft.user_id,
                draft_id=draft.id,
                to=to,
                subject=subject,
                body=body,
            )
            db.session.add(outbox)
            draft.status = "sent"
            db.session.add(draft)
            action_detail = f"Sent reply to {message.from_name if message else 'unknown'} (draft {draft.id})"

        log_action(
            draft.user_id,
            "send",
            action_detail,
            approved_by_user=True,
        )
        db.session.commit()
