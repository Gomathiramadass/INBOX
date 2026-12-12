"""Triage service — classify and summarize messages via the AI provider."""
from __future__ import annotations

from app.extensions import db
from app.models import Message
from app.services.ai import get_provider
from app.services.audit import log_action


def triage_message(message: Message, user_id: str) -> dict:
    """Run triage on a message and persist category/summary/asks."""
    provider = get_provider()

    # Subject lives on the Thread, not the Message
    subject = message.thread.subject if message.thread else ""

    msg_dict = {
        "id": message.id,
        "subject": subject or "",
        "from_name": message.from_name or "",
        "from_email": message.from_email or "",
        "snippet": message.snippet or "",
        "body": getattr(message, "body", "") or "",
    }

    result = provider.triage(msg_dict)

    # Normalize category bounds
    category = int(result.get("category", 1))
    category = max(0, min(4, category))
    confidence = float(result.get("confidence", 0.0))

    # Rule 5: low confidence -> needs_reply, never low
    if confidence < 0.5:
        category = 1
        confidence = 0.0

    message.category = category
    message.confidence = confidence
    message.summary = (result.get("summary") or "").strip() or None

    asks = result.get("asks") or []
    if not isinstance(asks, list):
        asks = []
    message.asks = [str(item)[:200] for item in asks[:5]] or None

    deadline = result.get("deadline")
    message.deadline = str(deadline)[:64] if isinstance(deadline, str) and deadline else None

    db.session.add(message)

    log_action(
        user_id,
        "triage",
        f"message {message.id}: category={category} confidence={confidence}",
    )

    return {
        "category": category,
        "confidence": confidence,
        "summary": message.summary or "",
        "asks": message.asks or [],
        "deadline": message.deadline,
    }
