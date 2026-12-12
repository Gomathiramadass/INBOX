"""Calendar provider factory (same pattern as the AI provider)."""
from __future__ import annotations

import os

from .base import CalendarProvider
from .mock import MockCalendarProvider

_PROVIDER: CalendarProvider | None = None


def get_calendar() -> CalendarProvider:
    """Return the configured calendar provider (singleton)."""
    global _PROVIDER
    if _PROVIDER is not None:
        return _PROVIDER

    provider_name = os.environ.get("CALENDAR_PROVIDER", "mock")
    if provider_name == "mock":
        _PROVIDER = MockCalendarProvider()
    else:
        # Only the mock provider exists today; unknown values stay offline.
        _PROVIDER = MockCalendarProvider()
    return _PROVIDER


__all__ = ["CalendarProvider", "MockCalendarProvider", "get_calendar"]
