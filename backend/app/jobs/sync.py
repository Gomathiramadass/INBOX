"""Sync job — on-demand and scheduled Gmail sync.

Job progress is tracked in memory (single-process dev server) so the frontend
can poll ``GET /jobs/<id>`` for {state, percent}.
"""
from __future__ import annotations

import uuid

from app.extensions import db, scheduler
from app.models import Account, Settings
from app.services.sync import sync_account

# job_id -> {"state": "queued|running|completed|failed", "percent": int, "error": str|None}
SYNC_JOBS: dict[str, dict] = {}


def _set(job_id: str, **fields) -> None:
    job = SYNC_JOBS.get(job_id, {})
    job.update(fields)
    SYNC_JOBS[job_id] = job


def get_job(job_id: str) -> dict | None:
    return SYNC_JOBS.get(job_id)


def sync_account_job(app, user_id: str, account_id: str, job_id: str) -> None:
    """Background wrapper around sync_account that tracks progress."""
    with app.app_context():
        _set(job_id, state="running", percent=10, error=None)
        try:
            result = sync_account(app, user_id, account_id)
            if result.get("error"):
                _set(job_id, state="failed", percent=100, error=result["error"], synced=0)
            else:
                _set(job_id, state="completed", percent=100, synced=int(result.get("synced", 0)))
        except Exception as exc:  # never crash the scheduler
            _set(job_id, state="failed", percent=100, error=type(exc).__name__)


def schedule_sync(app, user_id: str, account_id: str) -> str:
    """Kick off a one-off sync job and return its id."""
    import uuid

    job_id = f"sync:{uuid.uuid4()}"
    _set(job_id, user_id=user_id, state="queued", percent=0)
    if scheduler.running:
        scheduler.add_job(
            sync_account_job,
            "date",
            args=[app, user_id, account_id, job_id],
            id=job_id,
            replace_existing=True,
        )
    else:
        sync_account_job(app, user_id, account_id, job_id)
    return job_id


def auto_sync_all(app) -> None:
    """Scheduled: sync every Google account with auto_sync on.

    Accounts are synced even when they are not the active one, so switching
    account never shows stale mail. ``needs_reconnect`` accounts are retried
    too: a transient token failure must heal itself instead of stopping live
    mail forever.
    """
    with app.app_context():
        accounts = (
            db.session.query(Account)
            .filter(
                Account.provider == "google",
                Account.auto_sync.is_(True),
                Account.status.in_(("connected", "needs_reconnect")),
            )
            .all()
        )
        for account in accounts:
            try:
                sync_account(app, account.user_id, account.id)
            except Exception:  # scheduled sync must never crash
                pass


def register_scheduler(app) -> None:
    """Register the recurring auto-sync job (only when not testing)."""
    if app.config.get("TESTING"):
        return
    minutes = float(app.config.get("SYNC_INTERVAL_MINUTES", 1) or 1)
    scheduler.add_job(
        auto_sync_all,
        "interval",
        seconds=max(30, int(minutes * 60)),
        args=[app],
        id="auto_sync_all",
        replace_existing=True,
    )
