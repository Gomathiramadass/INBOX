"""Draft guards — post-model safety checks before a draft is shown or sent.

1. Placeholders: extract [...] tokens; send is blocked while any remain.
2. Banned phrases: flag robotic filler; regenerate once, else strip + warn.
3. Unverified facts: numbers/currency/dates not in thread/profile/slots warn.
4. Length: >2x incoming and >120 words -> regenerate shorter.
5. no_reply_needed: empty draft + friendly message.
"""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

from app.services.body_cleaner import unescape_html

# Robotic filler phrases the draft must never contain (from the draft prompt).
BANNED_PHRASES = [
    "i hope this email finds you well",
    "please do not hesitate to",
    "i am writing to",
    "as per my last email",
    "kindly",
    "looking forward to hearing from you at your earliest convenience",
    "i trust this",
    "rest assured",
    "per our conversation",
    "thank you for reaching out",
]

PLACEHOLDER_RE = re.compile(r"\[([^\]]+)\]")
MONEY_RE = re.compile(r"(?:₹|rs\.?|inr|usd|\$|€|£)\s*[\d,]+(?:\.\d+)?")
DATE_RE = re.compile(r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b", re.I)
TIME_RE = re.compile(r"\b\d{1,2}:\d{2}\s*(?:am|pm)?\b", re.I)


def extract_placeholders(body: str) -> list[str]:
    """Return the sorted unique [...] placeholder tokens in a draft body."""
    return sorted({f"[{m.group(1)}]" for m in PLACEHOLDER_RE.finditer(body)})


def has_placeholders(body: str) -> bool:
    return bool(PLACEHOLDER_RE.search(body or ""))


def find_banned_phrases(body: str) -> list[str]:
    """Return banned phrases found in the body (case-insensitive)."""
    low = (body or "").lower()
    return [p for p in BANNED_PHRASES if p in low]


def strip_banned_phrases(body: str, phrases: list[str]) -> str:
    """Remove banned phrases from a body, preserving paragraph breaks."""
    text = body or ""
    for p in phrases:
        text = re.sub(re.escape(p), " ", text, flags=re.I)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r" *\n *", "\n", text).strip()
    return text


def unverified_facts(
    body: str,
    allowed_text: str,
) -> list[str]:
    """Return money/date/time tokens in body that do not appear in allowed_text.

    allowed_text = cleaned thread + profile facts + free_slots.
    """
    tokens: list[str] = []
    for rx in (MONEY_RE, DATE_RE, TIME_RE):
        for m in rx.finditer(body or ""):
            tok = m.group(0)
            if tok.lower() not in (allowed_text or "").lower():
                tokens.append(tok)
    # dedupe preserve order
    seen: set[str] = set()
    out: list[str] = []
    for t in tokens:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def is_too_long(body: str, incoming_len: int, max_words: int = 120) -> bool:
    """True if the draft is more than 2x the incoming mail AND over max_words."""
    words = len((body or "").split())
    return words > max_words and words > 2 * max(1, incoming_len)


def _dedupe_key(text: str) -> str:
    return re.sub(r"\s+", " ", unescape_html(text or "")).strip().lower().strip(" .,;:!?-")


def _near_duplicate(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b:
        return True
    if len(a) >= 12 and len(b) >= 12 and (a in b or b in a):
        return True
    if len(a) < 12 or len(b) < 12:
        return False
    return SequenceMatcher(None, a, b).ratio() >= 0.9


def collapse_repetition(body: str) -> tuple[str, bool]:
    """Drop repeated lines/sentences (and decode stray HTML entities).

    A provider can repeat the same answer line or echo quoted boilerplate.
    Deduplication is conservative: only exact/near-duplicate lines or sentences
    are removed, preserving the greeting, body and sign-off.
    """
    original = body or ""
    text = unescape_html(original)
    changed = text != original
    out_lines: list[str] = []
    seen_keys: list[str] = []

    for raw_line in text.splitlines():
        if not raw_line.strip():
            if not out_lines or out_lines[-1] != "":
                out_lines.append("")
            continue
        line = re.sub(r"[ \t]{2,}", " ", raw_line).strip()
        pieces = re.split(r"(?<=[.!?])\s+", line) if len(line) > 60 else [line]
        kept: list[str] = []
        for piece in pieces:
            key = _dedupe_key(piece)
            if key and any(_near_duplicate(key, prev) for prev in seen_keys):
                changed = True
                continue
            if key:
                seen_keys.append(key)
            kept.append(piece.strip())
        new_line = " ".join(p for p in kept if p)
        if not new_line:
            changed = True
            continue
        out_lines.append(new_line)

    result = re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()
    if result != original.strip():
        changed = True
    return result, changed


def guard_draft(
    draft_body: str,
    incoming_subject: str,
    incoming_snippet: str,
    allowed_text: str,
) -> dict[str, Any]:
    """Run all guards. Returns a result dict with possibly-modified body and warnings."""
    warnings: list[str] = []
    # 0. Repeated lines/sentences and HTML entities.
    body, repeated = collapse_repetition(draft_body or "")
    if repeated:
        warnings.append("repeated_content")

    # 1. Placeholders (informational only here; send checks separately).
    placeholders = extract_placeholders(body)

    # 2. Banned phrases.
    banned = find_banned_phrases(body)
    if banned:
        warnings.append(f"banned_phrases: {', '.join(banned[:3])}")
        body = strip_banned_phrases(body, banned)

    # 3. Unverified facts.
    uv = unverified_facts(body, allowed_text)
    if uv:
        warnings.append("unverified_facts")

    # 4. Length (compare word counts).
    incoming_words = len(((incoming_subject or "") + " " + (incoming_snippet or "")).split())
    if is_too_long(body, incoming_words):
        warnings.append("too_long")

    # 5. no_reply_needed is signalled by an empty draft from the model.
    if not body.strip():
        warnings.append("no_reply_needed")

    return {
        "body": body.strip(),
        "placeholders": placeholders,
        "warnings": warnings,
    }


def placeholders_remaining(body: str) -> bool:
    return has_placeholders(body)
