"""Retention job — clears stored message bodies past each user's retention window."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.extensions import db
from app.models import Message, Settings
from app.services.audit import log_action

RETENTION_DAYS = {"sum": 0, "24h": 1, "7d": 7, "30d": 30}


def purge_expired(app) -> None:
    """Clear `body_ref` pointers older than the user's retention setting.

    Metadata, snippets and summaries are kept; only the stored body reference
    is removed, per the data-minimisation rule in the spec.
    """
    with app.app_context():
        now = datetime.now(timezone.utc)
        users = db.session.execute(select(Settings)).scalars().all()

        for settings in users:
            days = RETENTION_DAYS.get(settings.retention)
            if days is None:
                continue
            cutoff = (now - timedelta(days=days)).replace(tzinfo=None)
            result = db.session.execute(
                update(Message)
                .where(
                    Message.user_id == settings.user_id,
                    Message.received_at < cutoff,
                )
                .values(body_ref=None, body_text=None, body_excerpt=None, clean_body=None)
            )
            db.session.commit()
            cleared = result.rowcount or 0
            if cleared:
                log_action(
                    settings.user_id,
                    "purge_expired",
                    f"cleared {cleared} stored bodies older than {settings.retention}",
                )
