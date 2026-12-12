"""Live Gemini smoke test — run manually, never collected by pytest.

Usage:
    python scripts/gemini_smoke.py

What it does:
* seeds the six demo emails into a throwaway SQLite database (triage forced to
  the mock provider so seeding costs zero Gemini calls),
* picks the urgent demo email and runs triage, draft and task extraction,
* calls triage a second time to prove the per-message cache,
* prints latency, first-try JSON status and the number of Gemini calls used.

The API key is read from GEMINI_API_KEY and is never printed.
"""
from __future__ import annotations

import logging
import os
import sys
import tempfile
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

logging.basicConfig(level=logging.WARNING, format="log: %(levelname)s %(message)s")


def _ms(start: float) -> int:
    return int(round((time.perf_counter() - start) * 1000))


def _label(provider) -> str:
    return "fallback" if provider.last_fallback else "success"


def _reason(provider) -> str:
    return f" reason={provider.last_fallback}" if provider.last_fallback else ""


def main() -> int:
    import app.services.ai as ai
    from app import create_app
    from app.cli import seed_database
    from app.extensions import db
    from app.models import Message
    from app.services.ai.budget import daily_budget, used_today
    from app.services.ai.gemini import GeminiProvider

    api_key = os.environ.get("GEMINI_API_KEY", "")
    print(f"key present: {'yes' if api_key else 'no'}")
    if not api_key:
        print("GEMINI_API_KEY is empty; the provider will fall back to mock.")

    tmpdir = tempfile.mkdtemp(prefix="gemini_smoke_")
    db_path = os.path.join(tmpdir, "smoke.db")
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///" + db_path.replace("\\", "/"),
            "RATELIMIT_ENABLED": False,
        }
    )

    user_id = None
    message_payload = None
    with app.app_context():
        db.create_all()

        # Seeding runs triage six times; force the mock so it costs no calls.
        previous_provider = os.environ.get("AI_PROVIDER")
        os.environ["AI_PROVIDER"] = "mock"
        ai._PROVIDER = None
        try:
            user = seed_database("gemini-smoke@example.com")
            user_id = user.id
        finally:
            if previous_provider is None:
                os.environ.pop("AI_PROVIDER", None)
            else:
                os.environ["AI_PROVIDER"] = previous_provider
            ai._PROVIDER = None

        message = (
            db.session.query(Message)
            .filter_by(user_id=user_id, category=0)
            .order_by(Message.received_at.desc())
            .first()
        )
        if not message:
            print("No urgent demo message found.")
            return 1
        message_payload = {
            "id": message.id,
            "subject": message.thread.subject if message.thread else "",
            "from_name": message.from_name,
            "from_email": message.from_email,
            "snippet": message.snippet,
        }

    provider = GeminiProvider(api_key, os.environ.get("GEMINI_MODEL", "gemini-2.0-flash"))
    print(f"budget start: {used_today()} / {daily_budget()} calls today")
    print(f"message: {message_payload['subject']!r} (id={message_payload['id']})")

    # The provider opens the app context itself so the triage cache can persist.
    with app.app_context():
        start = time.perf_counter()
        triage = provider.triage(message_payload)
        db.session.commit()
        print(
            f"triage       {_label(provider):8} {_ms(start):5} ms  "
            f"first-try JSON: {provider.last_json_first_try}  "
            f"category={triage.get('category')} confidence={triage.get('confidence')}"
            f"{_reason(provider)}"
        )

        calls_before_cache = provider.calls_made
        start = time.perf_counter()
        cached = provider.triage(message_payload)
        print(
            f"triage(cached) {_label(provider):8} {_ms(start):5} ms  "
            f"same result: {cached == triage}  extra calls: {provider.calls_made - calls_before_cache}"
        )

        start = time.perf_counter()
        body = provider.draft(
            {
                "subject": message_payload["subject"],
                "from_name": message_payload["from_name"],
                "from_email": message_payload["from_email"],
                "snippet": message_payload["snippet"],
            },
            "default",
            {"user_name": "Test User", "asks": triage.get("asks", [])},
        )
        print(
            f"draft        {_label(provider):8} {_ms(start):5} ms  "
            f"first-try JSON: n/a  chars={len(body)}{_reason(provider)}"
        )

        start = time.perf_counter()
        tasks = provider.extract_tasks(message_payload)
        print(
            f"extract_tasks {_label(provider):8} {_ms(start):5} ms  "
            f"first-try JSON: {provider.last_json_first_try}  tasks={len(tasks)}"
            f"{_reason(provider)}"
        )

    print(f"invalid JSON prompts: {provider.invalid_json or 'none'}")
    print(f"Gemini calls this run: {provider.calls_made}")
    print(f"budget end: {used_today()} / {daily_budget()} calls today")

    with app.app_context():
        db.session.remove()
        db.engine.dispose()
    try:
        os.unlink(db_path)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
