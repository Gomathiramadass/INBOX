"""Sender behavior statistics for triage accuracy.

Tracks per-sender signals (messages received, replies, archives without reading,
reclassifications) and derives sender_importance (0 to 1). A sender the user
replies to quickly is never classified below lane 1 (needs_reply).
"""
from __future__ import annotations

from app.extensions import db
from app.models import SenderStats, Message


def _domain(email: str | None) -> str:
    if not email or "@" not in email:
        return ""
    return email.split("@")[-1].lower()


def _importance(stats: SenderStats) -> float:
    """Derive sender_importance (0 to 1) from behavior signals."""
    received = stats.messages_received or 0
    if received == 0:
        return 0.0
    reply_rate = (stats.times_replied or 0) / received
    archive_rate = (stats.times_archived_without_reading or 0) / received
    reclass_rate = (stats.times_reclassified or 0) / received

    # High reply rate = important sender. High archive rate = not important.
    # Fast replies = important. Reclassifications suggest misclassification.
    score = 0.0
    score += min(reply_rate * 2.0, 0.6)          # up to 0.6 for reply rate
    score -= min(archive_rate * 0.5, 0.3)        # down to -0.3 for archive rate
    score -= min(reclass_rate * 0.3, 0.2)        # down to -0.2 for reclass rate
    # Fast reply time bonus
    if stats.avg_reply_time_seconds is not None and stats.avg_reply_time_seconds < 3600:
        score += 0.2                              # replies within an hour
    return max(0.0, min(1.0, score))


def update_sender_stats(
    user_id: str,
    from_email: str,
    *,
    received: bool = False,
    replied: bool = False,
    archived_without_reading: bool = False,
    reclassified: bool = False,
    reply_time_seconds: float | None = None,
) -> SenderStats | None:
    """Update or create sender stats for a user/sender pair."""
    if not from_email:
        return None
    domain = _domain(from_email)
    stats = (
        db.session.query(SenderStats)
        .filter_by(user_id=user_id, sender_email=from_email.lower())
        .first()
    )
    if stats is None:
        stats = SenderStats(
            user_id=user_id,
            sender_email=from_email.lower(),
            sender_domain=domain,
        )
        db.session.add(stats)
        db.session.flush()

    if received:
        stats.messages_received = (stats.messages_received or 0) + 1
    if replied:
        stats.times_replied = (stats.times_replied or 0) + 1
        if reply_time_seconds is not None:
            prev = stats.avg_reply_time_seconds or 0.0
            count = stats.times_replied
            stats.avg_reply_time_seconds = (
                (prev * (count - 1) + reply_time_seconds) / count
            )
    if archived_without_reading:
        stats.times_archived_without_reading = (
            (stats.times_archived_without_reading or 0) + 1
        )
    if reclassified:
        stats.times_reclassified = (stats.times_reclassified or 0) + 1

    stats.sender_importance = _importance(stats)
    stats.last_updated = db.func.now()
    db.session.add(stats)
    return stats


def get_sender_stats(user_id: str, from_email: str) -> SenderStats | None:
    """Get sender stats for a user/sender pair."""
    if not from_email:
        return None
    return (
        db.session.query(SenderStats)
        .filter_by(user_id=user_id, sender_email=from_email.lower())
        .first()
    )


def is_important_sender(user_id: str, from_email: str, threshold: float = 0.5) -> bool:
    """Check if a sender is important enough to never be below lane 1."""
    stats = get_sender_stats(user_id, from_email)
    if stats is None:
        return False
    return (stats.sender_importance or 0.0) >= threshold
