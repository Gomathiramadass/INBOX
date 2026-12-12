"""Mock calendar provider — weekdays, seeded busy blocks, no network.

Everything here is deterministic for a given user id so the demo is stable and
tests never need a real calendar. Busy blocks are regenerated on demand from a
hash of the user id; confirmed events are stored in the real
``calendar_events`` table.
"""
from __future__ import annotations

import hashlib
from datetime import date, datetime, time, timedelta, timezone

from .base import CalendarProvider

# The user works in UTC; the other party is shown in a fixed US Eastern offset
# so the UI demonstrates that both zones are returned.
USER_TZ = timezone.utc
USER_TZ_LABEL = "UTC"
CONTACT_TZ = timezone(timedelta(hours=-5))
CONTACT_TZ_LABEL = "UTC-05:00"

WORK_START = time(9, 0)
WORK_END = time(17, 0)
SLOT_MINUTES = 30
ADJACENCY_MARGIN = timedelta(minutes=30)


def _weekdays(start: date, count: int) -> list[date]:
    """Return the next ``count`` weekdays starting at ``start`` (inclusive)."""
    days: list[date] = []
    cursor = start
    while len(days) < count:
        if cursor.weekday() < 5:  # Monday..Friday
            days.append(cursor)
        cursor += timedelta(days=1)
    return days


def _busy_blocks(user_id: str) -> list[tuple[datetime, datetime]]:
    """A small, deterministic set of fake busy blocks for one user."""
    seed = int(hashlib.sha256(user_id.encode("utf-8")).hexdigest(), 16)
    today = datetime.now(timezone.utc).date()
    days = _weekdays(today + timedelta(days=1), 5)

    blocks: list[tuple[datetime, datetime]] = []
    for i in range(3):
        day = days[(seed >> (i * 3)) % len(days)]
        hour = 9 + ((seed >> (i * 5 + 1)) % 7)  # 09:00..15:00
        minute = 30 if ((seed >> i) & 1) else 0
        start = datetime.combine(day, time(hour, minute), tzinfo=USER_TZ)
        blocks.append((start, start + timedelta(minutes=60)))
    return blocks


def _conflicts(start: datetime, end: datetime, busy: list[tuple[datetime, datetime]]) -> bool:
    """True when a slot overlaps, or sits directly next to, a busy block."""
    for busy_start, busy_end in busy:
        if start < busy_end + ADJACENCY_MARGIN and end > busy_start - ADJACENCY_MARGIN:
            return True
    return False


class MockCalendarProvider(CalendarProvider):
    name = "mock"

    def free_slots(self, user: dict, days: int = 5) -> list[dict]:
        user_id = str(user.get("id") or user.get("email") or "demo")
        busy = _busy_blocks(user_id)
        today = datetime.now(timezone.utc).date()

        candidates: list[tuple[datetime, datetime]] = []
        for day in _weekdays(today + timedelta(days=1), days):
            cursor = datetime.combine(day, WORK_START, tzinfo=USER_TZ)
            end_of_day = datetime.combine(day, WORK_END, tzinfo=USER_TZ)
            while cursor + timedelta(minutes=SLOT_MINUTES) <= end_of_day:
                slot_end = cursor + timedelta(minutes=SLOT_MINUTES)
                if not _conflicts(cursor, slot_end, busy):
                    candidates.append((cursor, slot_end))
                cursor = slot_end

        # Rank by day, then by closeness to 10:00 (a popular meeting time).
        def rank(pair: tuple[datetime, datetime]) -> tuple[date, float]:
            start = pair[0]
            preferred = start.replace(hour=10, minute=0, second=0, microsecond=0)
            return (start.date(), abs((start - preferred).total_seconds()))

        candidates.sort(key=rank)
        return [self._slot_dict(start, end) for start, end in candidates[:3]]

    def _slot_dict(self, start: datetime, end: datetime) -> dict:
        contact_start = start.astimezone(CONTACT_TZ)
        contact_end = end.astimezone(CONTACT_TZ)
        return {
            "day": start.strftime("%a %d %b"),
            "time": f"{start.strftime('%H:%M')}\u2013{end.strftime('%H:%M')}",
            "start": start.isoformat(),
            "end": end.isoformat(),
            "tz": USER_TZ_LABEL,
            "contact_start": contact_start.isoformat(),
            "contact_end": contact_end.isoformat(),
            "contact_tz": CONTACT_TZ_LABEL,
            "busy_ascii": "\u2591\u2593\u2593\u2591\u2591\u2591",
            "note": "\u2713 free",
        }

    def create_event(
        self,
        user: dict,
        start: datetime,
        end: datetime,
        attendees: str | None = None,
    ) -> dict:
        from app.extensions import db
        from app.models import CalendarEvent

        event = CalendarEvent(
            account_id=user["account_id"],
            start=start,
            end=end,
            attendees=attendees,
        )
        db.session.add(event)
        db.session.commit()
        return event.to_dict()
