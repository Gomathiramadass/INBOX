"""Email body cleaner — prepares raw message text for AI consumption.

Strips quoted reply history, signature blocks, legal footers and collapse
whitespace, then caps at a safe char limit. The cleaned text is what goes to
the AI provider; the original is preserved in the database.
"""
from __future__ import annotations

import re

# Common signature delimiters.
_SIG_DELIMS = [
    r"--\s*$",
    r"__\s*$",
    r"___\s*$",
    r"-\s*$",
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


def _strip_quoted_history(text: str) -> str:
    """Remove quoted reply history (lines starting with > and "On ... wrote:" blocks)."""
    lines: list[str] = []
    skip_block = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(">"):
            continue
        # "On Mon, Jan 1, at 9:00 AM, Name <email> wrote:" style headers.
        if re.search(r"\bwrote:?\s*$", stripped, re.I) or re.search(
            r"\bons?\s+(mon|tue|wed|thu|fri|sat|sun)\b", stripped, re.I
        ):
            skip_block = True
            continue
        if skip_block:
            if stripped == "":
                skip_block = False
            continue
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


def clean_body(raw: str | None) -> str:
    """Return a cleaned, AI-safe body string (max ~1500 chars)."""
    if not raw:
        return ""
    text = _strip_quoted_history(raw)
    text = _strip_signature(text)
    text = _strip_footers(text)
    # Collapse whitespace.
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = text.strip()
    if len(text) > _MAX_CHARS:
        text = text[: _MAX_CHARS - 3].rstrip() + "..."
    return text
