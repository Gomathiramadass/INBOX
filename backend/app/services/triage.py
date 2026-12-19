"""Triage service — rules first, then AI via the v2 prompt.

Prompt 5 accuracy layers:
- Deterministic rules (sender stats, learned rules, VIP, calendar, urgent)
- Similar-corrections few-shot in the AI prompt
- needs_review flag for uncertain classifications
- Verifier promotion for dangerous lane 3/4 cases
- Asymmetric costs: tuned for urgent recall
"""
from __future__ import annotations

from app.extensions import db
from app.models import Message
from app.services.ai import get_provider
from app.services.ai_schemas import TriageResult
from app.services.body_cleaner import clean_body
from app.services.learned_rules import get_learned_rule, record_correction
from app.services.prompts import load_prompt, prompt_version
from app.services.sender_stats import (
    get_sender_stats,
    is_important_sender,
    update_sender_stats,
)
from app.services.triage_rules import triage_rules
from app.services.audit import log_action

CAT_NAMES = {0: "urgent", 1: "needs_reply", 2: "fyi", 3: "newsletter", 4: "low"}

# Thresholds
NEEDS_REVIEW_CONFIDENCE = 0.6
NEEDS_REVIEW_GAP = 0.15  # top two lanes within this much = needs review
URGENT_RECALL_BOOST = 0.05  # boost urgent category confidence slightly


def _body_source(message: Message) -> str:
    """Best available full text for a message (body_text > excerpt > snippet)."""
    return (
        getattr(message, "body_text", None)
        or getattr(message, "body_excerpt", None)
        or message.snippet
        or ""
    )


def _summary_from_body(text: str, limit: int = 10_000) -> str:
    """Return cleaned body text for the reader summary.

    Returns ALL sentences (not just the first 3) up to ``limit`` chars, so the
    full mail content shows instead of being cut off mid-sentence.
    """
    import re

    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if not cleaned:
        return ""
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    out = ""
    for sentence in parts:  # all sentences, not just first 3
        if not sentence:
            continue
        if out and len(out) + len(sentence) > limit:
            break
        out = f"{out} {sentence}".strip()
    return (out or cleaned)[:limit]


def _msg_dict(message: Message, user_profile: dict | None = None) -> dict:
    subject = message.thread.subject if message.thread else ""
    cleaned = clean_body(_body_source(message), max_chars=6000) or clean_body(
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
    body_text = clean_body(_body_source(message), max_chars=6000)
    message.summary = _summary_from_body(body_text) or (message.snippet or "")[:2000] or None
    import re

    subject = message.thread.subject if message.thread else ""
    text = f"{subject} {message.snippet or ''} {body_text}".lower()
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
    message.needs_review = bool(result.get("needs_review", False))
    db.session.add(message)
    log_action(
        user_id,
        "triage",
        f"message {message.id}: category={message.category} source=rule "
        f"({result.get('reason')}) needs_review={message.needs_review}",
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
        "needs_review": message.needs_review,
    }


def _apply_ai_result(message: Message, result: TriageResult, user_id: str) -> dict:
    message.category = result.category
    message.confidence = result.confidence
    message.summary = result.summary[:10000] or None
    message.asks = [str(a)[:200] for a in (result.asks or [])[:5]] or None
    message.deadline = result.deadline[:64] if result.deadline else None
    message.key_facts = (
        ", ".join(str(k)[:80] for k in (result.key_facts or [])[:5]) or None
    )
    message.needs_reply = bool(result.needs_reply)
    message.sender_type = result.sender_type
    message.reason = result.reason[:120] or None
    message.source = "ai"
    message.needs_review = _should_need_review(result, message)
    db.session.add(message)
    log_action(
        user_id,
        "triage",
        f"message {message.id}: category={result.category} source=ai "
        f"({result.reason}) needs_review={message.needs_review}",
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
        "needs_review": message.needs_review,
    }


def _should_need_review(result: TriageResult, message: Message) -> bool:
    """Determine if a message needs human review."""
    conf = result.confidence
    cat = result.category

    # Low confidence
    if conf < NEEDS_REVIEW_CONFIDENCE:
        return True

    # Top two lanes close together (we don't have the second lane from AI,
    # but we can check if confidence is in the uncertain zone)
    if 0.5 <= conf < 0.7:
        return True

    # Urgent with low confidence is always needs review
    if cat == 0 and conf < 0.7:
        return True

    return False


def _is_dangerous_low_lane(message: Message, category: int) -> bool:
    """Check if a lane 3 or 4 mail might actually need action (dangerous to
    classify as FYI/low)."""
    if category not in (3, 4):
        return False
    text = _msg_text(message)
    # Real person sender (not noreply)
    sender = (message.from_email or "").lower()
    is_noreply = any(
        s in sender for s in ("no-reply@", "noreply@", "no_reply@", "accounts.google.com", "mailer@")
    )
    if is_noreply:
        return False
    # Has a question mark, deadline word, or money amount
    has_question = "?" in text
    has_deadline = any(kw in text for kw in ("deadline", "today", "asap", "by friday", "urgent", "renewal", "signed"))
    has_money = any(kw in text for kw in ("₹", "rs", "inr", "$", "payment", "invoice", "bill", "pay"))
    return has_question or has_deadline or has_money


def _msg_text(message: Message) -> str:
    subject = message.thread.subject if message.thread else ""
    snippet = message.snippet or ""
    body = _body_source(message)
    return f"{subject} {snippet} {body}".lower()


def _verifier_promote(
    message: Message,
    user_id: str,
    provider,
    prompt_text: str,
    prompt_ver: str,
    current_result: TriageResult,
) -> TriageResult:
    """Second opinion for dangerous lane 3/4 cases."""
    from app.services.ai_schemas import TriageResult as TR

    user = (
        f"Subject: {message.thread.subject if message.thread else ''}\n"
        f"From: {message.from_name or ''} <{message.from_email or ''}>\n"
        f"Snippet: {message.snippet or ''}\n"
        f"Body: {clean_body(_body_source(message), max_chars=3000)}\n"
        f"Current classification: lane {current_result.category} "
        f"({CAT_NAMES.get(current_result.category, '?')})\n"
        f"Question: Could this need the user's action within 48 hours? "
        f"Reply with JSON only: {{\"needs_action\": true|false, \"reason\": \"short\"}}"
    )

    try:
        raw = provider._generate(
            "You are a safety verifier for email triage. "
            "Determine if an email classified as FYI (3) or Low (4) actually "
            "needs the user's action or reply within 48 hours. "
            "Consider: questions, deadlines, money amounts, urgent keywords. "
            "Output JSON only.",
            user,
            temperature=0.0,
        )
        if not raw:
            return current_result
        import json as _json
        data = _json.loads(raw)
        if isinstance(data, dict) and data.get("needs_action"):
            # Promote to lane 1 (needs_reply)
            return TR(
                category=1,
                confidence=0.7,
                needs_reply=True,
                sender_type="person",
                summary=current_result.summary,
                asks=current_result.asks,
                deadline=current_result.deadline,
                key_facts=current_result.key_facts,
                reason=f"verifier promoted: {data.get('reason', 'needs action')}",
            )
    except Exception:
        pass
    return current_result


def _fallback_result(message: Message, user_id: str) -> dict:
    """Safe deterministic fallback if the AI provider raises or returns invalid output."""
    from app.services.ai.mock import MockProvider

    raw = MockProvider().triage(_msg_dict(message))
    return _apply_rule_result(message, raw, user_id)


def triage_message(message: Message, user_id: str, user_profile: dict | None = None) -> dict:
    """Run triage: deterministic rules first, then the v2 AI prompt.

    Persists the result on the message and returns a dict the caller can use.
    """
    if user_profile is None:
        from app.models import Settings, User

        user_obj = db.session.get(User, user_id)
        settings_obj = db.session.get(Settings, user_id)
        user_profile = {
            "name": user_obj.name if user_obj else "",
            "email": user_obj.email if user_obj else "",
            "knowledge_profile": settings_obj.knowledge_profile if settings_obj else None,
        }

    # Clean body and persist it (full text, so drafts and the reader see it).
    cleaned = clean_body(_body_source(message), max_chars=8000) or clean_body(
        message.snippet or ""
    )
    message.clean_body = cleaned or None
    db.session.add(message)
    db.session.flush()

    msg_dict = _msg_dict(message, user_profile)

    # --- Prompt 5: sender stats ---
    stats = get_sender_stats(user_id, message.from_email or "")
    if stats is None:
        from app.services.sender_stats import update_sender_stats
        stats = update_sender_stats(user_id, message.from_email or "", received=True)
    msg_dict["sender_importance"] = stats.sender_importance if stats else 0.0

    # --- Prompt 5: learned rule ---
    learned_rule = get_learned_rule(user_id, message.from_email or "", message.thread.subject if message.thread else "")
    msg_dict["learned_rule"] = learned_rule

    # --- Step 1: deterministic rules (no AI call) ---
    rule_result = triage_rules(msg_dict, user_profile)
    if rule_result is not None:
        return _apply_rule_result(message, rule_result, user_id)

    # --- Step 2: AI provider with the v2 triage prompt ---
    provider = get_provider()
    prompt_text = load_prompt("triage_v2.md")
    prompt_ver = prompt_version("triage_v2.md")

    # Inject similar-corrections few-shot into the prompt
    corrections = _get_similar_corrections(user_id, message)
    few_shot = ""
    if corrections:
        few_shot = "\n\nSimilar past corrections:\n"
        for c in corrections:
            few_shot += f"- Subject: {c.get('subject','')} | From: {c.get('sender_domain','')} | Lane: {c.get('lane')}\n"

    ai_input = dict(msg_dict)
    ai_input["_prompt"] = prompt_text + few_shot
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
                continue
            result = None

    if result is None:
        return _fallback_result(message, user_id)

    # --- Prompt 5: verifier promotion for dangerous lane 3/4 ---
    if _is_dangerous_low_lane(message, result.category):
        result = _verifier_promote(message, user_id, provider, prompt_text, prompt_ver, result)

    return _apply_ai_result(message, result, user_id)


def _get_similar_corrections(user_id: str, message: Message, limit: int = 3) -> list[dict]:
    """Get the most similar corrected mails for few-shot prompting."""
    from app.models import CorrectedMail

    corrections = (
        db.session.query(CorrectedMail)
        .filter_by(user_id=user_id)
        .order_by(CorrectedMail.created_at.desc())
        .limit(20)
        .all()
    )
    if not corrections:
        return []

    # Simple keyword-overlap similarity on subject + sender domain
    msg_text = _msg_text(message).lower()
    scored = []
    for c in corrections:
        c_text = f"{c.subject or ''} {c.sender_domain or ''} {c.body_text or ''}".lower()
        msg_words = set(msg_text.split())
        c_words = set(c_text.split())
        if msg_words and c_words:
            overlap = len(msg_words & c_words) / len(msg_words | c_words)
        else:
            overlap = 0.0
        scored.append((overlap, c))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {"subject": c.subject, "sender_domain": c.sender_domain, "lane": c.lane}
        for _, c in scored[:limit]
        if _ > 0.1
    ]


def record_triage_correction(
    user_id: str,
    message_id: str,
    new_lane: int,
    from_email: str | None = None,
    subject: str | None = None,
    predicted_lane: int | None = None,
) -> None:
    """Record a user correction to triage (reclassification)."""
    from app.services.sender_stats import update_sender_stats

    # Update sender stats (reclassified)
    if from_email:
        update_sender_stats(user_id, from_email, reclassified=True)

    record_correction(
        user_id, message_id, new_lane, from_email, subject,
        predicted_lane=predicted_lane,
    )

    # Update the message's category
    msg = db.session.get(Message, message_id)
    if msg:
        msg.category = new_lane
        msg.source = "correct"
        db.session.add(msg)
