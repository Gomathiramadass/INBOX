"""Draft generation job — v2 pipeline.

Builds the draft input from the user profile, knowledge snippet, cleaned
thread and latest message; calls the AI provider with the v2 draft prompt;
validates output; runs guards; persists body, placeholders, warnings and
assumptions.
"""
from __future__ import annotations

import json

from app.extensions import db
from app.models import Draft, Message
from app.services.ai import get_provider
from app.services.ai_schemas import DraftResult
from app.services.body_cleaner import clean_body, unique_strings
from app.services.draft_guard import guard_draft
from app.services.prompts import load_prompt, prompt_version
from app.services.audit import log_action


def _fallback_body(message: Message | None, user_name: str = "") -> str:
    name = message.from_name.split(" ")[0] if message and message.from_name else "there"
    signature = (user_name.strip() or "Kothaa")
    thread = getattr(message, "thread", None)
    subject = (thread.subject if thread else getattr(message, "subject", "") if message else "") or "your email"
    full_body = _full_body(message)

    # Build a useful local reply even if Gemini is unavailable; never return an
    # empty draft or generic placeholder-only text.
    first_line = ""
    if full_body:
        first_line = " ".join(full_body.split())[:500]
        if first_line:
            first_line = f"Content received: {first_line}"

    return (
        f"Hi {name},\n\n"
        f"I've reviewed your email{(' about ' + subject) if subject else ''}.\n\n"
        + (f"{first_line}\n\n" if first_line else "")
        + f"I'll follow up on the details and next steps above.\n\n"
        + f"Best,\n{signature}"
    )


def _knowledge_snippets(user_profile: dict | None) -> str:
    if not user_profile:
        return ""
    kp = user_profile.get("knowledge_profile")
    if not kp:
        return ""
    if isinstance(kp, str):
        try:
            kp = json.loads(kp)
        except Exception:
            return ""
    if not isinstance(kp, dict):
        return ""
    parts = []
    facts = kp.get("facts_you_may_use") or []
    if facts:
        parts.append("FACTS YOU MAY USE:\n- " + "\n- ".join(str(f) for f in facts[:8]))
    snips = kp.get("reply_snippets") or []
    if snips:
        parts.append("REPLY SNIPPETS:\n- " + "\n- ".join(str(s) for s in snips[:8]))
    donts = kp.get("dont") or []
    if donts:
        parts.append("DON'T:\n- " + "\n- ".join(str(d) for d in donts[:8]))
    return "\n\n".join(parts)


def _style_examples(user_id: str, limit: int = 3) -> list[str]:
    """Last sent drafts from the active account as voice examples (learn_style)."""
    from app.models import Settings

    settings = db.session.get(Settings, user_id)
    if not settings or not settings.learn_style:
        return []
    rows = (
        db.session.query(Draft.body)
        .filter(Draft.user_id == user_id, Draft.status == "sent")
        .order_by(Draft.created_at.desc())
        .limit(limit)
        .all()
    )
    return [r[0] for r in rows if r[0]]


def _full_body(message: Message | None) -> str:
    """Whole readable mail for the draft model (cleaned, generous cap)."""
    if message is None:
        return ""
    source = (
        getattr(message, "body_text", None)
        or getattr(message, "body_excerpt", None)
        or getattr(message, "snippet", "")
        or ""
    )
    return clean_body(source, max_chars=6000)


def generate_draft(app, draft_id: str, style: str = "default") -> None:
    """Fill a draft body from the thread context and set it to `proposed`."""
    with app.app_context():
        draft = db.session.get(Draft, draft_id)
        if not draft or draft.status != "generating":
            return

        message = db.session.get(Message, draft.message_id)
        thread = message.thread if message else None
        user = draft.user
        full_body = _full_body(message)
        clean_asks = unique_strings((message.asks or []) if message else [], limit=5, max_len=200)

        thread_ctx = {
            "subject": thread.subject if thread else "",
            "from_name": message.from_name if message else "",
            "from_email": message.from_email if message else "",
            "snippet": message.snippet if message else "",
            "body": full_body,
            "asks": clean_asks,
            "deadline": message.deadline if message else None,
            "category": message.category if message else None,
            "summary": (message.summary or "") if message else "",
        }

        user_profile = {
            "name": user.name if user else "",
            "email": user.email if user else "",
        }
        if user and user.settings:
            kp = user.settings.knowledge_profile
            if kp:
                user_profile["knowledge_profile"] = kp

        context = {
            "user_name": user.name if user else "",
            "asks": clean_asks,
            "deadline": message.deadline if message else None,
            "summary": (message.summary or "") if message else "",
            "body": full_body,
            "knowledge_snippets": _knowledge_snippets(user_profile),
            "style_examples": _style_examples(user.id if user else ""),
            "free_slots": [],
            "user_instruction": None,
        }

    # Run provider + guards inside the request context is not needed here;
    # but we need the app context for DB. Re-open if provider needs it.
    try:
        prompt_text = load_prompt("draft_v2.md")
        prompt_ver = prompt_version("draft_v2.md")
        ai_input = {
            "thread": thread_ctx,
            "latest_message": {
                "from_name": message.from_name if message else "",
                "from_email": message.from_email if message else "",
                "snippet": message.snippet if message else "",
                "body": full_body,
                "asks": clean_asks,
                "deadline": message.deadline if message else None,
            },
            "user_profile": user_profile,
            "knowledge_snippets": context["knowledge_snippets"],
            "style_examples": context["style_examples"],
            "style": style,
            "user_instruction": context["user_instruction"],
            "free_slots": context["free_slots"],
            "_prompt": prompt_text,
            "_prompt_version": prompt_ver,
        }
        context["_prompt"] = prompt_text
        context["_prompt_version"] = prompt_ver
        raw = get_provider().draft(thread_ctx, style, context)
        if isinstance(raw, DraftResult):
            result = raw
        elif isinstance(raw, dict):
            result = DraftResult(**raw)
        else:
            result = DraftResult(**dict(raw))
    except Exception as exc:  # provider failure -> fallback
        log_action(
            draft.user_id,
            "draft_error",
            f"draft {draft_id}: {type(exc).__name__}",
        )
        result = None

    with app.app_context():
        draft = db.session.get(Draft, draft_id)
        if not draft:
            return

        if result is not None:
            body = (result.draft or "").strip()
            if not body:
                body = _fallback_body(message, context["user_name"])
            placeholders = ", ".join(result.placeholders or [])
            warnings = ", ".join(result.warnings or [])
            assumptions = ", ".join(result.assumptions or [])
        else:
            body = _fallback_body(message, context["user_name"])
            placeholders = ""
            warnings = ""
            assumptions = ""

        # Run guards on the produced body.
        allowed = "\n".join(
            p for p in (
                thread_ctx["subject"],
                thread_ctx["snippet"],
                thread_ctx["body"],
                context["knowledge_snippets"],
            ) if p
        )
        guarded = guard_draft(
            body,
            thread_ctx["subject"],
            thread_ctx["body"] or thread_ctx["snippet"],
            allowed,
        )
        body = guarded["body"]
        if not placeholders:
            placeholders = ", ".join(guarded["placeholders"])
        if not warnings:
            warnings = ", ".join(guarded["warnings"])

        draft.body = body
        draft.placeholders = placeholders or None
        draft.warnings = warnings or None
        draft.assumptions = assumptions or None
        draft.status = "proposed"
        db.session.add(draft)

        log_action(
            draft.user_id,
            "draft_generated",
            f"draft {draft_id}: style={style} chars={len(body)} placeholders={len(guarded['placeholders'])}",
        )
        db.session.commit()
