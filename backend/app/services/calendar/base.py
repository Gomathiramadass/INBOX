"""Pluggable calendar provider interface.

The AI layer is deliberately separate: a calendar provider can propose times
and create an event, but only the scheduling API calls it, and only after the
user explicitly confirms a slot.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime


class CalendarProvider(ABC):
    """Interface used by the scheduling endpoints."""

    @abstractmethod
    def free_slots(self, user: dict, days: int = 5) -> list[dict]:
        """Return up to three ranked free slots for a user.

        Each slot is a dict with ``start``/``end`` ISO strings, a display
        ``day``/``time`` pair, and the user and contact time zones.
        """

    @abstractmethod
    def create_event(
        self,
        user: dict,
        start: datetime,
        end: datetime,
        attendees: str | None = None,
    ) -> dict:
        """Create a calendar event and return its serialized form."""
