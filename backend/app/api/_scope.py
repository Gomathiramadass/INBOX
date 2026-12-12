"""Active-account scoping for multi-account inboxes.

When a user has set an active account (Settings.active_account_id), list/detail
queries return only that account's data. When none is set (single-account /
demo setups, or before an account is chosen), queries fall back to the user's
own rows so existing behaviour is unchanged.
"""
from __future__ import annotations

from app.extensions import db
from app.models import Settings


def active_account_criterion(model, user_id: str):
    """Return a SQLAlchemy criterion for the active account, or None.

    ``None`` means "no additional account filter" — the caller is expected to
    already scope by ``user_id`` (the single-account fallback).
    """
    settings = db.session.get(Settings, user_id)
    active = settings.active_account_id if settings else None
    if active:
        return model.account_id == active
    return None
