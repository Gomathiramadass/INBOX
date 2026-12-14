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
        """Create a practical draft from the complete mail, not the subject.

        This mock provider is used in local/offline mode and must never reduce a
        mail to a subject-only generic acknowledgement. It reads subject,
        sender, full body, asks and deadline, then answers concrete questions.
        """
        to = str(thread.get("from_name") or "there").strip()
        first_name = to.split(" ")[0] if to else "there"
        subject = str(thread.get("subject") or "").strip()
        full_body = str(thread.get("body") or context.get("body") or "").strip()
        user_name = str(context.get("user_name") or "").strip()
        asks = context.get("asks") or thread.get("asks") or []
        deadline = context.get("deadline") or thread.get("deadline")

        # Clean full-body sentences and quotes; keep real requests, not only the
        # subject. Quoted history is already removed by clean_body upstream.
        import re

        sent = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", full_body).strip())
        useful = []
        seen = set()
        low_subject = subject.lower()
        for s in sent:
            clean = s.strip()
            low = clean.lower()
            if not clean or len(clean) < 3:
                continue
            if clean.lower() in seen:
                continue
            seen.add(clean.lower())
            if low_subject and low_subject in low and len(clean) < 80:
                continue
            useful.append(clean)
        useful = useful[:6]

        # Explicit, sentence-level answers to questions/requests found in the
        # body. If there is no question, acknowledge the actual requested action.
        answer_lines: list[str] = []
        for ask in asks[:4]:
            ask_text = str(ask).strip().strip(".?")
            if ask_text:
                answer_lines.append(f"Regarding {ask_text.lower()}: I'll review and confirm this with you.")

        if useful:
            body_summary = " ".join(useful[:3])
            if len(body_summary) > 600:
                body_summary = body_summary[:597].rstrip() + "..."
            about = f"{(' about ' + '“' + subject + '”') if subject else ''}"
            main = f"Thanks for your message{about}. I've read through the full details you shared.\n\n"
            main += "You mentioned: " + body_summary
        else:
            main = f"Thanks for your email{(' regarding ' + '“' + subject + '”') if subject else ''}."

        if deadline:
            main += f"\n\nI'll prioritize this and respond by {deadline}."

        if answer_lines:
            main += "\n\n" + "\n".join(answer_lines)

        opening = "Dear " if style == "formal" else "Hi "
        closing = "Kind regards," if style == "formal" else ("" if style == "short" else "Thanks,")

        draft = opening + first_name + ",\n\n" + main
        if closing:
            draft += "\n\n" + closing
        if user_name:
            draft += "\n" + user_name

        return {
            "draft": draft,
            "placeholders": [],
            "assumptions": [],
            "answers_all_asks": bool(asks),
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
