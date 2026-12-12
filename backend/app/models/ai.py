"""Cache of AI triage results, keyed by message id.

Guarantees that re-triaging the same message never spends a second provider
call, even if the message is opened again or the job is retried.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import String, Text, DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AiTriageCache(db.Model):
    __tablename__ = "ai_triage_cache"

    message_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    payload: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(String(20), nullable=False, default="gemini")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
