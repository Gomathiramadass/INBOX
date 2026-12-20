"""Mock AI provider — deterministic keyword rules, no model needed."""
from __future__ import annotations

import re
from typing import Any
from .base import AIProvider
from ..body_cleaner import (
    extract_asks_from_text,
    normalize_text_key,
    unescape_html,
)

_WS_RE = re.compile(r"\s+")
_REPLY_BOILERPLATE_RE = re.compile(
    r"(?i)\b(?:i['’]?ll review\b|i['’]?ve read\b|"
    r"thanks for your (?:message|email)|you mentioned)\b"
)
_REQUEST_HINTS = (
    "please",
    "can you",
    "could you",
    "send",
    "confirm",
    "sign",
    "reply",
    "?",
)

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
        # Extract unique asks from the message, never repeated snippet/body copies.
        asks = extract_asks_from_text(text, limit=3)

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

    @staticmethod
    def _tidy(value: Any) -> str:
        return _WS_RE.sub(" ", unescape_html(str(value or ""))).strip()

    @classmethod
    def _clean_request(cls, raw: Any) -> str:
        """Reduce an ask/sentence to one clean request, dropping leaked boilerplate."""
        text = cls._tidy(raw).strip(" .,;:-")
        if not text:
            return ""
        # Old generated replies can leak back via synced drafts, and stored asks
        # may still contain that boilerplate. Keep only the actual request part.
        text = _REPLY_BOILERPLATE_RE.split(text, maxsplit=1)[0].strip(" .,;:-")
        clauses = [
            c.strip(" .,;:-")
            for c in re.split(r"\s*:\s*", text)
            if c.strip(" .,;:-")
        ]
        if clauses:
            text = next(
                (c for c in clauses if any(h in c.lower() for h in _REQUEST_HINTS)),
                clauses[0],
            )
        # Drop a leaked sender/quote prefix before "regarding ...".
        if re.search(r"(?i)\bregarding\s+", text) and not text.lower().startswith("regarding "):
            prefix, rest = re.split(r"(?i)\bregarding\s+", text, maxsplit=1)
            if not any(h in prefix.lower() for h in _REQUEST_HINTS):
                text = rest
        while text.lower().startswith("regarding "):
            text = text[len("regarding "):].strip()
        text = re.split(r"(?i),\s*(?:hi|hello|dear)\b", text, maxsplit=1)[0]
        text = re.split(r"(?i)\b(?:hi|hello|dear)\s+[a-z]+$", text, maxsplit=1)[0]
        text = text.strip(" .,;:-")
        low = text.lower()
        if (
            len(text) < 3
            or low.startswith(("hi ", "hello ", "dear ", "thanks", "thank you"))
            or low in {"please", "please send me", "can you", "could you"}
        ):
            return ""
        return text[:160]

    @classmethod
    def _requests_for(
        cls, asks: list | None, full_body: str, limit: int = 2
    ) -> list[str]:
        """Return unique, non-repeating request phrases for the draft."""
        candidates: list[str] = []
        for raw in asks or []:
            cleaned = cls._clean_request(raw)
            if cleaned:
                candidates.append(cleaned)
        if not candidates and full_body:
            for raw in extract_asks_from_text(full_body, limit=3):
                cleaned = cls._clean_request(raw)
                if cleaned:
                    candidates.append(cleaned)

        result: list[str] = []
        seen: list[str] = []
        for item in candidates:
            key = normalize_text_key(item)
            if not key:
                continue
            if any(key == prev for prev in seen):
                continue
            # A shorter prefix of an existing request adds nothing.
            if any(len(key) < len(prev) and prev.startswith(key) for prev in seen):
                continue
            # Replace a shorter earlier prefix with the more complete request.
            replaced = False
            for i, prev in enumerate(seen):
                if len(prev) < len(key) and key.startswith(prev):
                    seen[i] = key
                    result[i] = item
                    replaced = True
                    break
            if replaced:
                continue
            seen.append(key)
            result.append(item)
        return result[:limit]

    def draft(self, thread: dict, style: str, context: dict) -> dict:
        """Create a short, coherent draft from the complete mail.

        This mock provider is used in local/offline mode and on the free live
        deployment. It must never dump the incoming message back, repeat the
        same ask multiple times, or echo generated boilerplate.
        """
        first_name = (self._tidy(thread.get("from_name")) or "there").split(" ")[0]
        subject = self._tidy(thread.get("subject"))
        full_body = self._tidy(thread.get("body") or context.get("body"))
        user_name = self._tidy(context.get("user_name"))
        asks = context.get("asks") or thread.get("asks") or []
        deadline = self._tidy(context.get("deadline") or thread.get("deadline"))
        requests = self._requests_for(asks, full_body, limit=2)

        about = f" about “{subject}”" if subject else ""
        if style == "short":
            if requests:
                main = (
                    "I've noted your request: "
                    + "; ".join(requests)
                    + ". I'll follow up with the details."
                )
            else:
                main = f"Thanks for your email{about}."
        else:
            parts = [f"Thanks for your email{about}."]
            if requests:
                parts.append("I've noted your request: " + "; ".join(requests) + ".")
                parts.append("I'll review the details and confirm with you.")
            else:
                parts.append("I've read the details you shared.")
            if deadline:
                parts.append(f"I'll prioritize this and respond by {deadline}.")
            main = "\n\n".join(parts)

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
            "answers_all_asks": bool(requests),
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
