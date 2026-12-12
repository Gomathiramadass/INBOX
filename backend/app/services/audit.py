"""Audit service — convenience wrapper around models.audit.log_action."""
from __future__ import annotations

from app.extensions import db
from app.models.audit import log_action as _log_action


def log_action(user_id: str, action: str, detail: str | None = None, approved_by_user: bool = False) -> None:
    """Write an audit row and commit it so it survives the request teardown."""
    _log_action(db.session, user_id, action, detail, approved_by_user)
    db.session.commit()
