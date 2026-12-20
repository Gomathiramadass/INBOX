"""Email body cleaner — prepares raw message text for AI consumption.

Strips quoted reply history, signature blocks, legal footers and collapse
whitespace, then caps at a safe char limit. The cleaned text is what goes to
the AI provider; the original is preserved in the database.
"""
from __future__ import annotations

import html
import re

# Common signature delimiters. Kept narrow: a line that merely ends with a
# dash (a bullet, "12 -") is real content, not a signature.
_SIG_DELIMS = [
    r"^--\s*$",
    r"^__+\s*$",
    r"^-\s*$",
    r"^\s*sent from my (iphone|ipad|android)\.?",
    r"^\s*get outlook for",
    r"^\s*this email was scanned",
]

# Legal/footer boilerplate starters (case-insensitive match at line start).
_FOOTER_STARTS = (
    "this email and any files",
    "confidentiality notice",
    "privileged and confidential",
    "if you are not the intended recipient",
    "virus-free.",
    "www.",
    "http://",
    "https://",
    "unsubscribe",
    "preferences",
    "update your profile",
    "view in browser",
    "powered by",
    "sent from",
    "disclaimer:",
    "this message is intended",
)

_MAX_CHARS = 1500
_WS_RE = re.compile(r"\s+")
_QUOTE_HEADER_RE = re.compile(r"(?i)(?:^|(?<=[.!?])\s+)On\s+.{0,200}?\bwrote:\s*")
_ASK_TRIGGERS = ("can you", "could you", "please", "?", "sign", "reply")
_ASK_NOISE_STARTS = (
    "thanks for your message",
    "thanks for your email",
    "you mentioned",
    "i've read through",
)


def unescape_html(text: str | None) -> str:
    """Decode Gmail-style HTML entities, including double-encoded text."""
    if not text:
        return ""
    out = str(text)
    for _ in range(2):
        decoded = html.unescape(out)
        if decoded == out:
            break
        out = decoded
    return out


def normalize_text_key(text: str | None) -> str:
    """Case/punctuation-insensitive key used to spot repeated content."""
    s = _WS_RE.sub(" ", unescape_html(text)).strip().lower()
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    # Collapse accidental doubled words ("regarding regarding").
    s = re.sub(r"\b(\w+)(?:\s+\1)+\b", r"\1", s)
    return s


def unique_strings(items: list[str] | None, limit: int = 5, max_len: int = 200) -> list[str]:
    """Return unique, non-empty strings (normalized duplicates removed)."""
    seen: set[str] = set()
    deduped: list[str] = []
    for item in items or []:
        text = _WS_RE.sub(" ", unescape_html(item)).strip()
        if not text:
            continue
        # Old stored asks / synced drafts can be truncated quote headers.
        if re.search(r"\bwrote:\s*$", text, re.I):
            continue
        key = normalize_text_key(text)
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(text[:max_len])

    # Drop a shorter ask when a later one is the same request with more detail.
    keys = [normalize_text_key(s) for s in deduped]
    kept: list[str] = []
    kept_keys: list[str] = []
    for text, key in zip(deduped, keys):
        is_prefix = any(
            key != other and other.startswith(key) and len(key.split()) >= 3
            for other in keys
        )
        if is_prefix:
            continue
        kept.append(text)
        kept_keys.append(key)
        if len(kept) >= limit:
            break
    return kept


def extract_asks_from_text(text: str | None, limit: int = 5) -> list[str]:
    """Extract unique request sentences from a message, without duplicates."""
    cleaned = _strip_quoted_history(unescape_html(text))
    asks: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", cleaned):
        s = _WS_RE.sub(" ", sentence).strip(" -:;,")
        if len(s) < 3:
            continue
        low = s.lower()
        if not any(w in low for w in _ASK_TRIGGERS):
            continue
        if any(low.startswith(noise) for noise in _ASK_NOISE_STARTS):
            continue
        asks.append(low.rstrip(".!?"))
    return unique_strings(asks, limit=limit, max_len=80)


def _is_quoted_header(stripped: str) -> bool:
    """True for the header line that starts quoted reply history.

    Only real headers: "On Sat, Dec 12, 2026, 6:28 PM X <x@y> wrote:" or an
    "-----Original Message-----" separator. A sentence like "On Monday we
    launch" must NOT trigger it (that used to delete the rest of the mail).
    """
    low = stripped.lower()
    if re.search(r"^-{2,}\s*(original message|forwarded message)\s*-{2,}$", low):
        return True
    if not re.search(r"\bwrote:\s*$", low):
        return False
    return low.startswith("on ") or bool(re.search(r"\b(19|20)\d{2}\b", low))


def _strip_quoted_history(text: str) -> str:
    """Remove quoted reply history ("> lines" and the "On ... wrote:" tail)."""
    lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(">"):
            continue
        # Gmail sometimes puts the quote header inline after a short reply.
        match = _QUOTE_HEADER_RE.search(line)
        if match:
            before = line[: match.start()].rstrip()
            if before:
                lines.append(before)
            break
        if _is_quoted_header(stripped):
            # Everything after the header is the quoted message.
            break
        lines.append(line)
    return "\n".join(lines)


def _strip_signature(text: str) -> str:
    """Cut everything from the first signature delimiter onward."""
    lines = text.splitlines()
    cut = len(lines)
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        for delim in _SIG_DELIMS:
            if re.search(delim, stripped, re.I):
                cut = i
                break
        if cut == i:
            break
    return "\n".join(lines[:cut])


def _strip_footers(text: str) -> str:
    """Drop trailing lines that look like legal/footer boilerplate."""
    lines = text.splitlines()
    keep = len(lines)
    for i in range(len(lines) - 1, -1, -1):
        stripped = lines[i].strip().lower()
        if not stripped:
            continue
        if any(stripped.startswith(fs) for fs in _FOOTER_STARTS):
            keep = i
        else:
            break
    return "\n".join(lines[:keep])


def clean_body(raw: str | None, max_chars: int = _MAX_CHARS) -> str:
    """Return cleaned, AI-safe body text (default ~1500 chars).

    Drafts pass a larger ``max_chars`` so the model reads the whole mail.
    """
    if not raw:
        return ""
    text = unescape_html(raw)
    text = _strip_quoted_history(text)
    text = _strip_signature(text)
    text = _strip_footers(text)
    # Collapse whitespace.
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = text.strip()
    if len(text) > max_chars:
        text = text[: max_chars - 3].rstrip() + "..."
    return text
