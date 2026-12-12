"""Mock AI provider — deterministic keyword rules, no model needed."""
from __future__ import annotations

import re
from typing import Any
from .base import AIProvider

# Priority order: urgent → newsletter → FYI → low → needs_reply → default(needs_reply low confidence)
URGENT_KEYWORDS = [
    "deadline", "today", "asap", "urgent", "renewal", "signed", "by friday",
    "overdue", "critical", "emergency", "action required",
]
NEEDS_REPLY_KEYWORDS = [
    "?", "can you", "could you", "please confirm", "available",
    "please reply", "respond", "thoughts", "input", "feedback",
]
NEWSLETTER_KEYWORDS = [
    "unsubscribe", "newsletter", "digest", "launches you missed",
    "this week in product",
]
FYI_KEYWORDS = [
    "receipt", "notification", "payout", "initiated",
    "purchase verification", "verification", "sign-in", "sign in", "new sign-in",
    "account recovered", "security", "changes to", "terms of service",
]
LOW_KEYWORDS = [
    "poll", "lunch",
]

# Automated/system senders (no human to reply to) always go to FYI unless urgent.
SYSTEM_SENDERS = [
    "no-reply@", "noreply@", "no_reply@",
    "accounts.google.com", "googleplay-noreply@",
    "mailer@", "noreply-no-reply@",
]


def _is_system_sender(msg: dict) -> bool:
    sender = f"{msg.get('from_name','')} {msg.get('from_email','')}".lower()
    return any(s in sender for s in SYSTEM_SENDERS)


class MockProvider(AIProvider):
    name = "mock"

    def triage(self, msg: dict) -> dict:
        # triage_rules runs first; this is only reached for edge cases.
        text = f"{msg.get('subject','')} {msg.get('snippet','')} {msg.get('body','')}".lower()
        asks: list[str] = []

        # 1. Urgent — highest priority
        for kw in URGENT_KEYWORDS:
            if kw in text:
                return self._result(0, 0.9, msg, asks, text)

        # 2. Newsletter
        for kw in NEWSLETTER_KEYWORDS:
            if kw in text:
                return self._result(3, 0.85, msg, asks, text)

        # 3. FYI — system/notification emails and FYI keywords
        if _is_system_sender(msg):
            return self._result(2, 0.85, msg, asks, text)
        for kw in FYI_KEYWORDS:
            if kw in text:
                return self._result(2, 0.8, msg, asks, text)

        # 4. Low priority
        for kw in LOW_KEYWORDS:
            if kw in text:
                return self._result(4, 0.7, msg, asks, text)

        # 5. Needs reply
        for kw in NEEDS_REPLY_KEYWORDS:
            if kw in text:
                return self._result(1, 0.75, msg, asks, text)

        # 6. Default: low confidence → needs_reply, never low
        return self._result(1, 0.0, msg, asks, text)

    def _result(self, category: int, confidence: float, msg: dict, asks: list[str], text: str) -> dict:
        # Extract simple asks from question sentences
        for sentence in re.split(r"[.!?]", text):
            s = sentence.strip()
            if any(w in s for w in ("can you", "could you", "please", "?", "sign", "reply")):
                asks.append(s[:80])

        return {
            "category": category,
            "confidence": round(confidence, 2),
            "needs_reply": bool("?" in text or "can you" in text or "could you" in text or "please" in text),
            "sender_type": "person",
            "summary": msg.get("snippet", "")[:120],
            "asks": asks[:3],
            "deadline": None,
            "key_facts": [],
            "reason": "mock provider fallback",
        }

    def draft(self, thread: dict, style: str, context: dict) -> dict:
        to = thread.get("from_name", "there")
        subject = thread.get("subject", "")
        user_name = str(context.get("user_name") or "").strip()
        subject_ref = f' about "{subject}"' if subject else ""

        asks = context.get("asks") or []
        deadline = context.get("deadline")
        deadline_ref = f" by {deadline}" if deadline else ""

        openings = {
            "default": f"Hi {to},\n\n",
            "short": f"Hi {to},\n\n",
            "formal": f"Dear {to},\n\n",
        }
        bodies = {
            "default": (
                f"Thanks for your email{subject_ref}."
                + (f" I'll get back to you soon{deadline_ref}." if deadline else " I'll get back to you soon.")
                + (f"\n\nRegarding: {', '.join(asks[:2])}" if asks else "")
            ),
            "short": (
                f"Got your email{subject_ref}. Replying shortly{deadline_ref}."
                + (f"\n\nQuick answers: {', '.join(asks[:2])}" if asks else "")
            ),
            "formal": (
                f"Thank you for your email{subject_ref}."
                + (f" I will respond shortly{deadline_ref}." if deadline else " I will respond shortly.")
                + (f"\n\nIn response to: {', '.join(asks[:2])}" if asks else "")
            ),
        }
        closes = {
            "default": "Thanks,",
            "short": "",
            "formal": "Kind regards,",
        }
        body = openings.get(style, openings["default"])
        body += bodies.get(style, bodies["default"])
        close = closes.get(style, closes["default"])
        if close:
            body += f"\n\n{close}"
        if user_name:
            body += f"\n{user_name}"

        return {
            "draft": body,
            "placeholders": [],
            "assumptions": [],
            "answers_all_asks": True,
            "warnings": [],
        }

    def extract_tasks(self, msg: dict) -> list[dict]:
        text = f"{msg.get('subject','')} {msg.get('snippet','')}".lower()
        tasks: list[dict] = []
        if any(w in text for w in ("invoice", "payment", "pay", "bill")):
            tasks.append({"title": f"Follow up on invoice: {msg.get('subject','')}", "due_at": None, "confidence": 0.8})
        if any(w in text for w in ("meet", "meeting", "call", "schedule")):
            tasks.append({"title": f"Schedule: {msg.get('subject','')}", "due_at": None, "confidence": 0.7})
        if not tasks and any(w in text for w in ("can you", "could you", "please")):
            tasks.append({"title": f"Reply to: {msg.get('subject','')}", "due_at": None, "confidence": 0.5})
        return tasks
