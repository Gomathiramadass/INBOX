"""Prompt loading — reads prompt templates from ``backend/prompts/`` and logs
the version with every AI call so we know exactly which prompt produced a
result.
"""
from __future__ import annotations

import hashlib
import logging
from pathlib import Path

_PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"
_cache: dict[str, str] = {}
_versions: dict[str, str] = {}


def load_prompt(name: str) -> str:
    """Load a prompt file by name (e.g. ``triage_v2.md``), cached in memory."""
    if name not in _cache:
        path = _PROMPTS_DIR / name
        if not path.exists():
            raise FileNotFoundError(f"Prompt file not found: {path}")
        _cache[name] = path.read_text(encoding="utf-8")
        _versions[name] = hashlib.sha256(_cache[name].encode("utf-8")).hexdigest()[:12]
    return _cache[name]


def prompt_version(name: str) -> str:
    """Return a short content hash for the prompt (for logging)."""
    load_prompt(name)
    return _versions[name]


logger = logging.getLogger(__name__)
