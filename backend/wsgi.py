"""WSGI entry point for gunicorn / flask run."""
from __future__ import annotations

from app import create_app
from app.extensions import scheduler

app = create_app()

# Create tables on startup for the SQLite dev database.
with app.app_context():
    from app.extensions import db

    db.create_all()

    # Auto-run migration for accounts with no shell access (e.g. Render free tier)
    from sqlalchemy import inspect, text
    inspector = inspect(db.engine)
    if "messages" in inspector.get_table_names():
        columns = {col["name"] for col in inspector.get_columns("messages")}
        if "direction" not in columns:
            with db.engine.connect() as conn:
                conn.execute(
                    text(
                        "ALTER TABLE messages ADD COLUMN direction VARCHAR(10) DEFAULT 'received'"
                    )
                )
                conn.commit()
                print("Added 'direction' column to messages table")

if not app.config.get("TESTING"):
    from app.jobs.digest import build_digests
    from app.jobs.purge import purge_expired
    from app.jobs.reminders import check_followups
    from app.jobs.sync import register_scheduler

    scheduler.add_job(
        purge_expired,
        "cron",
        hour=3,
        minute=0,
        args=[app],
        id="purge_expired",
        replace_existing=True,
    )
    scheduler.add_job(
        build_digests,
        "cron",
        day_of_week="mon-fri",
        hour=7,
        minute=30,
        args=[app],
        id="build_digests",
        replace_existing=True,
    )
    scheduler.add_job(
        check_followups,
        "interval",
        hours=1,
        args=[app],
        id="check_followups",
        replace_existing=True,
    )
    register_scheduler(app)
    scheduler.start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
