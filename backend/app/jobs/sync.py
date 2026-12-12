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
                _set(job_id, state="failed", percent=100, error=result["error"])
            else:
                _set(job_id, state="completed", percent=100)
        except Exception as exc:  # never crash the scheduler
            _set(job_id, state="failed", percent=100, error=type(exc).__name__)


def schedule_sync(app, user_id: str, account_id: str) -> str:
    """Kick off a one-off sync job and return its id."""
    import uuid

    job_id = f"sync:{uuid.uuid4()}"
    _set(job_id, state="queued", percent=0)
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
    """Scheduled: sync every account that has auto_sync enabled."""
    with app.app_context():
        accounts = (
            db.session.query(Account)
            .filter(Account.provider == "google", Account.auto_sync.is_(True))
            .all()
        )
        for account in accounts:
            user_id = account.user_id
            settings = db.session.get(Settings, user_id)
            if settings is None or not settings.active_account_id:
                continue
            try:
                sync_account(app, user_id, account.id)
            except Exception:  # scheduled sync must never crash
                pass


def register_scheduler(app) -> None:
    """Register the recurring auto-sync job (only when not testing)."""
    if app.config.get("TESTING"):
        return
    scheduler.add_job(
        auto_sync_all,
        "interval",
        minutes=15,
        args=[app],
        id="auto_sync_all",
        replace_existing=True,
    )
