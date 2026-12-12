"""Morning digest job — weekdays at 07:30 server local time."""
from __future__ import annotations

from sqlalchemy import select

from app.extensions import db
from app.models import Settings, User
from app.services.audit import log_action
from app.services.digest import build_digest_payload


def build_digests(app) -> None:
    """Precompute each user's brief and record it in the activity log."""
    with app.app_context():
        user_ids = db.session.execute(select(User.id)).scalars().all()
        for user_id in user_ids:
            if db.session.get(Settings, user_id) is None:
                continue
            payload = build_digest_payload(user_id)
            summary = (
                f"{len(payload['urgent'])} urgent, "
                f"{len(payload['meetings'])} meetings, "
                f"{len(payload['followups'])} follow-ups"
            )
            log_action(user_id, "digest_built", summary)
