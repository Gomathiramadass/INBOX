"""Draft generation job.

Runs in an APScheduler worker thread, so it takes the Flask app and opens its
own application context. The AI provider only returns text; nothing is sent
from here.
"""
from __future__ import annotations

import re

from app.extensions import db
from app.models import Draft, Message
from app.services.ai import get_provider
from app.services.audit import log_action


def _plain_text(body: str) -> str:
    """Draft bodies are plain text only (no HTML)."""
    text = re.sub(r"<[^>]*>", "", body or "")
    return text.strip()


def _fallback_body(message: Message | None, user_name: str = "") -> str:
    name = message.from_name.split(" ")[0] if message and message.from_name else "there"
    signature = f"\n{user_name.strip()}" if user_name and user_name.strip() else ""
    return (
        f"Hi {name},\n\n"
        "Thanks for your note. I'll get back to you shortly.\n\n"
        f"Best,{signature}"
    )


def generate_draft(app, draft_id: str, style: str = "default") -> None:
    """Fill a draft body from the thread context and set it to `proposed`."""
    with app.app_context():
        draft = db.session.get(Draft, draft_id)
        if not draft or draft.status != "generating":
            return

        message = db.session.get(Message, draft.message_id)
        thread = message.thread if message else None

        thread_ctx = {
            "subject": thread.subject if thread else "",
            "from_name": message.from_name if message else "",
            "from_email": message.from_email if message else "",
            "snippet": message.snippet if message else "",
        }
        context = {
            "user_name": draft.user.name if draft.user else "",
            "asks": message.asks or [],
            "deadline": message.deadline,
        }

        try:
            body = _plain_text(get_provider().draft(thread_ctx, style, context))
            if not body:
                body = _fallback_body(message, context["user_name"])
        except Exception as exc:  # provider failure must not break the queue
            body = _fallback_body(message, context["user_name"])
            log_action(
                draft.user_id,
                "draft_error",
                f"draft {draft_id}: {type(exc).__name__}",
            )

        draft.body = body
        draft.status = "proposed"
        db.session.add(draft)

        log_action(
            draft.user_id,
            "draft_generated",
            f"draft {draft_id}: style={style} chars={len(body)}",
        )
        db.session.commit()
