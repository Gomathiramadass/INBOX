"""Email body cleaner — prepares raw message text for AI consumption.

Strips quoted reply history, signature blocks, legal footers and collapse
whitespace, then caps at a safe char limit. The cleaned text is what goes to
the AI provider; the original is preserved in the database.
"""
from __future__ import annotations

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
    text = _strip_quoted_history(raw)
    text = _strip_signature(text)
    text = _strip_footers(text)
    # Collapse whitespace.
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = text.strip()
    if len(text) > max_chars:
        text = text[: max_chars - 3].rstrip() + "..."
    return text
