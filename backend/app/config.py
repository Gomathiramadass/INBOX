"""Application configuration — env-based, validated at create_app time."""
from __future__ import annotations

import os
from datetime import timedelta

from dotenv import load_dotenv

# Load .env from the backend directory so `flask` and `python -m app` work.
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))


def _get(key: str, default=None, required: bool = False):
    value = os.environ.get(key, default)
    if required and not value:
        raise RuntimeError(f"Required environment variable {key} is not set")
    return value


class Config:
    SECRET_KEY = _get("SECRET_KEY", "dev-secret-key-change-me")
    JWT_SECRET_KEY = _get("JWT_SECRET_KEY", "dev-jwt-secret-change-me")
    DATABASE_URL = _get("DATABASE_URL", "sqlite:///inboxpilot.db")
    FRONTEND_ORIGIN = _get("FRONTEND_ORIGIN", "http://localhost:5000")

    AI_PROVIDER = _get("AI_PROVIDER", "mock")
    CALENDAR_PROVIDER = _get("CALENDAR_PROVIDER", "mock")

    # College demo login (opt-in). The password is only ever read from the
    # environment so it is never hardcoded in the repo.
    DEMO_MODE = _get("DEMO_MODE", "false")
    DEMO_EMAIL = _get("DEMO_EMAIL", "admin@inboxpilot.demo")
    DEMO_PASSWORD = _get("DEMO_PASSWORD", "")

    OLLAMA_URL = _get("OLLAMA_URL", "http://localhost:11434")
    OLLAMA_MODEL = _get("OLLAMA_MODEL", "")
    ANTHROPIC_API_KEY = _get("ANTHROPIC_API_KEY", "")
    GEMINI_API_KEY = _get("GEMINI_API_KEY", "")
    GEMINI_MODEL = _get("GEMINI_MODEL", "gemini-flash-latest")
    # Drafts benefit from the stronger model; falls back to GEMINI_MODEL.
    GEMINI_DRAFT_MODEL = _get("GEMINI_DRAFT_MODEL", GEMINI_MODEL)
    GEMINI_DAILY_BUDGET = _get("GEMINI_DAILY_BUDGET", "80")

    TOKEN_ENCRYPTION_KEY = _get("TOKEN_ENCRYPTION_KEY", "")
    GOOGLE_CLIENT_ID = _get("GOOGLE_CLIENT_ID", "")
    GOOGLE_CLIENT_SECRET = _get("GOOGLE_CLIENT_SECRET", "")
    GOOGLE_REDIRECT_URI = _get("GOOGLE_REDIRECT_URI", "")

    # Real Gmail sending (opt-in). When false, sends write to the local Outbox
    # table only (current behavior). Real send additionally requires a google
    # account, read_draft_send access and the gmail.send scope.
    REAL_SEND_ENABLED = _get("REAL_SEND_ENABLED", "false")

    # How many messages to fetch on each sync.
    SYNC_LIMIT = _get("SYNC_LIMIT", "20")
    # How often the background job refreshes connected inboxes (minutes).
    SYNC_INTERVAL_MINUTES = _get("SYNC_INTERVAL_MINUTES", "0.5")

    SQLALCHEMY_DATABASE_URI = DATABASE_URL
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    JWT_TOKEN_LOCATION = ["cookies"]
    # This is a single-user local app. Keep the signed-in session for a month so
    # a reload after lunch, a server restart or even a browser restart never
    # bounces the user back to the login screen (the cookie max-age follows).
    SESSION_LIFETIME_DAYS = int(_get("SESSION_LIFETIME_DAYS", "30") or 30)
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(days=SESSION_LIFETIME_DAYS)
    JWT_COOKIE_SECURE = False
    JWT_COOKIE_SAMESITE = "Lax"
    # JWT cookie must be available on root reload/navigation, not only under
    # /api/v1/. This prevents refresh from showing the login modal.
    JWT_ACCESS_COOKIE_PATH = "/"
    JWT_REFRESH_COOKIE_PATH = "/api/v1/"
    # Persistent cookie (not a session cookie): closing and reopening the
    # browser must keep the user signed in for the full lifetime.
    JWT_SESSION_COOKIE = False
    JWT_COOKIE_CSRF_PROTECT = True
    JWT_CSRF_METHODS = ["POST", "PUT", "PATCH", "DELETE"]

    RATELIMIT_STORAGE_URL = "memory://"
    RATELIMIT_DEFAULT = "600 per minute"
    RATELIMIT_HEADERS_ENABLED = True
    # Disable rate limiting for local development so polling/SSE works reliably.
    # Re-enable in production by setting RATELIMIT_ENABLED=true in .env.
    RATELIMIT_ENABLED = _get("RATELIMIT_ENABLED", "false").lower() == "true"

    CORS_ORIGINS = [FRONTEND_ORIGIN]

    SCHEDULER_API_ENABLED = True

    @classmethod
    def validate(cls) -> None:
        """Fail fast if required production settings are missing."""
        if os.environ.get("FLASK_ENV", "development") == "production":
            required = [
                "SECRET_KEY",
                "JWT_SECRET_KEY",
                "DATABASE_URL",
                "TOKEN_ENCRYPTION_KEY",
            ]
            missing = [k for k in required if not _get(k)]
            if missing:
                raise RuntimeError(
                    f"Production requires env vars: {', '.join(missing)}"
                )
