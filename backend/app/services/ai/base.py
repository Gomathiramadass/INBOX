"""Pluggable AI provider interface."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any


class AIProvider(ABC):
    """Interface for triage, draft generation, and task extraction."""

    @abstractmethod
    def triage(self, msg: dict) -> dict:
        """Return {category, confidence, summary, asks, deadline}."""

    @abstractmethod
    def draft(self, thread: dict, style: str, context: dict) -> str:
        """Return plain-text draft body."""

    @abstractmethod
    def extract_tasks(self, msg: dict) -> list[dict]:
        """Return list of {title, due_at, confidence}."""
