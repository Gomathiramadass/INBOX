"""Triage service — rules first, then AI via the v2 prompt.

Persists the full v2 triage output on the message: category, confidence,
summary, asks, deadline, key_facts, needs_reply, sender_type, reason, source
("rule" | "ai") and clean_body.
"""
from __future__ import annotations

from app.extensions import db
from app.models import Message
from app.services.ai import get_provider
from app.services.ai_schemas import TriageResult
from app.services.body_cleaner import clean_body
from app.services.prompts import load_prompt, prompt_version
from app.services.triage_rules import triage_rules
from app.services.audit import log_action

CAT_NAMES = {0: "urgent", 1: "needs_reply", 2: "fyi", 3: "newsletter", 4: "low"}


def _msg_dict(message: Message, user_profile: dict | None = None) -> dict:
    subject = message.thread.subject if message.thread else ""
    cleaned = clean_body(getattr(message, "body_excerpt", "") or "") or clean_body(
        message.snippet or ""
    )
    return {
        "id": message.id,
        "user_name": (user_profile or {}).get("name", "") if user_profile else "",
        "user_email": (user_profile or {}).get("email", "") if user_profile else "",
        "now": None,
        "from_name": message.from_name or "",
        "from_email": message.from_email or "",
        "user_in_to": bool(getattr(message, "user_in_to", True)),
        "subject": subject or "",
        "body": cleaned,
        "snippet": message.snippet or "",
        "clean_body": cleaned,
        "signals": {
            "list_unsubscribe": bool(getattr(message, "list_unsubscribe", False)),
            "precedence_bulk": bool(getattr(message, "precedence_bulk", False)),
            "auto_submitted": bool(getattr(message, "auto_submitted", False)),
            "noreply_sender": bool(getattr(message, "noreply_sender", False)),
            "has_calendar_invite": bool(getattr(message, "has_calendar_invite", False)),
        },
        "thread": {
            "messages": [],
            "user_replied_before": bool(getattr(message, "user_replied_before", False)),
            "user_sent_last": bool(getattr(message, "user_sent_last", False)),
        },
    }


def _apply_rule_result(message: Message, result: dict, user_id: str) -> dict:
    message.category = int(result["category"])
    message.confidence = float(result["confidence"])
    # Rules generate a simple summary from the snippet and extract asks
    # from question sentences, so the list/detail views always have content.
    snippet = message.snippet or ""
    message.summary = snippet[:500] or None
    import re

    subject = message.thread.subject if message.thread else ""
    text = f"{subject} {snippet}".lower()
    asks: list[str] = []
    for sentence in re.split(r"[.!?]", text):
        s = sentence.strip()
        if any(w in s for w in ("can you", "could you", "please", "?", "sign", "reply")):
            asks.append(s[:80])
    message.asks = [str(a)[:200] for a in asks[:5]] or None
    message.deadline = str(result.get("deadline"))[:64] if result.get("deadline") else None
    message.key_facts = (
        ", ".join(str(k)[:80] for k in (result.get("key_facts") or [])[:5]) or None
    )
    message.needs_reply = bool(result.get("needs_reply", False))
    message.sender_type = result.get("sender_type")
    message.reason = (result.get("reason") or "")[:120] or None
    message.source = "rule"
    db.session.add(message)
    log_action(
        user_id,
        "triage",
        f"message {message.id}: category={message.category} source=rule "
        f"({result.get('reason')})",
    )
    return {
        "category": message.category,
        "confidence": message.confidence,
        "needs_reply": message.needs_reply,
        "sender_type": message.sender_type,
        "summary": message.summary or "",
        "asks": message.asks or [],
        "deadline": message.deadline,
        "key_facts": (message.key_facts or "").split(", ") if message.key_facts else [],
        "reason": message.reason or "",
        "source": "rule",
    }


def _apply_ai_result(message: Message, result: TriageResult, user_id: str) -> dict:
    message.category = result.category
    message.confidence = result.confidence
    message.summary = result.summary[:500] or None
    message.asks = [str(a)[:200] for a in (result.asks or [])[:5]] or None
    message.deadline = result.deadline[:64] if result.deadline else None
    message.key_facts = (
        ", ".join(str(k)[:80] for k in (result.key_facts or [])[:5]) or None
    )
    message.needs_reply = bool(result.needs_reply)
    message.sender_type = result.sender_type
    message.reason = result.reason[:120] or None
    message.source = "ai"
    db.session.add(message)
    log_action(
        user_id,
        "triage",
        f"message {message.id}: category={result.category} source=ai "
        f"({result.reason})",
    )
    return {
        "category": result.category,
        "confidence": result.confidence,
        "needs_reply": result.needs_reply,
        "sender_type": result.sender_type,
        "summary": result.summary,
        "asks": result.asks or [],
        "deadline": result.deadline,
        "key_facts": result.key_facts or [],
        "reason": result.reason,
        "source": "ai",
    }


def _fallback_result(message: Message, user_id: str) -> dict:
    """Last resort when the AI provider fails entirely: lane 1, confidence 0."""
    message.category = 1
    message.confidence = 0.0
    message.summary = None
    message.asks = None
    message.deadline = None
    message.key_facts = None
    message.needs_reply = True
    message.sender_type = "person"
    message.reason = "provider failed, default needs_reply"
    message.source = "ai"
    db.session.add(message)
    log_action(user_id, "triage_error", f"message {message.id}: provider fallback")
    return {
        "category": 1,
        "confidence": 0.0,
        "needs_reply": True,
        "sender_type": "person",
        "summary": "",
        "asks": [],
        "deadline": None,
        "key_facts": [],
        "reason": "provider failed, default needs_reply",
        "source": "ai",
    }


def triage_message(message: Message, user_id: str, user_profile: dict | None = None) -> dict:
    """Run triage: deterministic rules first, then the v2 AI prompt.

    Persists the result on the message and returns a dict the caller can use.
    """
    # Clean body and persist it.
    cleaned = clean_body(getattr(message, "body_excerpt", "") or "") or clean_body(
        message.snippet or ""
    )
    message.clean_body = cleaned[:1500] if cleaned else None
    db.session.add(message)
    db.session.flush()

    msg_dict = _msg_dict(message, user_profile)

    # --- Step 1: deterministic rules (no AI call) ---
    rule_result = triage_rules(msg_dict, user_profile)
    if rule_result is not None:
        return _apply_rule_result(message, rule_result, user_id)

    # --- Step 2: AI provider with the v2 triage prompt ---
    provider = get_provider()
    prompt_text = load_prompt("triage_v2.md")
    prompt_ver = prompt_version("triage_v2.md")

    # Inject the prompt + structured input into the call where supported.
    ai_input = dict(msg_dict)
    ai_input["_prompt"] = prompt_text
    ai_input["_prompt_version"] = prompt_ver

    result = None
    for attempt in range(2):
        try:
            raw = provider.triage(ai_input)
            if isinstance(raw, TriageResult):
                result = raw
            elif isinstance(raw, dict):
                result = TriageResult(**raw)
            else:
                result = TriageResult(**dict(raw))
            break
        except Exception:
            if attempt == 0:
                # Retry once with the same input.
                continue
            result = None

    if result is None:
        return _fallback_result(message, user_id)

    return _apply_ai_result(message, result, user_id)
