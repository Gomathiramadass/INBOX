"""Account, Thread, Message models."""
from __future__ import annotations

from datetime import datetime, timezone
import uuid
from sqlalchemy import String, ForeignKey, DateTime, Enum, Integer, Boolean, JSON, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.extensions import db


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Account(db.Model):
    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(20), nullable=False)  # "demo" | "google"
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    token_enc: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    refresh_token_enc: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    scopes: Mapped[str | None] = mapped_column(String(512), nullable=True)
    sync_cursor: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="connected", nullable=False)  # connected | needs_reconnect
    last_sync: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    token_expiry: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    auto_sync: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    user = relationship("User", back_populates="accounts")
    threads: Mapped[list["Thread"]] = relationship(back_populates="account", cascade="all, delete-orphan")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "provider": self.provider,
            "email": self.email,
            "status": self.status,
            "scopes": self.scopes,
            "last_sync": self.last_sync.isoformat() if self.last_sync else None,
            "auto_sync": self.auto_sync,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Thread(db.Model):
    __tablename__ = "threads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    account_id: Mapped[str] = mapped_column(String(36), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_thread_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    summary: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    account = relationship("Account", back_populates="threads")
    messages: Mapped[list["Message"]] = relationship(back_populates="thread", cascade="all, delete-orphan")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "account_id": self.account_id,
            "subject": self.subject,
            "summary": self.summary,
            "last_message_at": self.last_message_at.isoformat() if self.last_message_at else None,
        }


class Message(db.Model):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    thread_id: Mapped[str] = mapped_column(String(36), ForeignKey("threads.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=True, index=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    body_excerpt: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    # Full plain-text body as received (quoted history included, capped on
    # write). `clean_body` holds the trimmed version used for AI + reading.
    body_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    from_name: Mapped[str] = mapped_column(String(200), nullable=False)
    from_email: Mapped[str] = mapped_column(String(320), nullable=False)
    snippet: Mapped[str] = mapped_column(String(1000), nullable=False)
    body_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)
    category: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    priority: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confidence: Mapped[float | None] = mapped_column(nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Persisted triage output (step 2) so the list/detail views do not need AI.
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    asks: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    deadline: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # ---------- v2 triage signals (captured at sync) ----------
    list_unsubscribe: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    precedence_bulk: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    auto_submitted: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    noreply_sender: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    has_calendar_invite: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    user_in_to: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    thread_message_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    user_replied_before: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    user_sent_last: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # ---------- v2 triage AI output ----------
    key_facts: Mapped[str | None] = mapped_column(Text, nullable=True)
    needs_reply: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sender_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source: Mapped[str | None] = mapped_column(String(10), nullable=True)  # "rule" | "ai"
    clean_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    direction: Mapped[str] = mapped_column(String(10), default="received", nullable=False)  # "received" | "sent"

    # ---------- accuracy signals (Prompt 5) ----------
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    lane_confidence_gap: Mapped[float | None] = mapped_column(nullable=True)
    rules_disagree: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    thread = relationship("Thread", back_populates="messages")
    user = relationship("User", back_populates="messages")
    drafts: Mapped[list["Draft"]] = relationship(back_populates="message", cascade="all, delete-orphan")
    tasks: Mapped[list["Task"]] = relationship(back_populates="message", cascade="all, delete-orphan")
    labels: Mapped[list["Label"]] = relationship(back_populates="message", cascade="all, delete-orphan")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "thread_id": self.thread_id,
            "user_id": self.user_id,
            "account_id": self.account_id,
            "provider_message_id": self.provider_message_id,
            "from_name": self.from_name,
            "from_email": self.from_email,
            "snippet": self.snippet,
            "body_excerpt": self.body_excerpt,
            "body_text": self.body_text,
            "category": self.category,
            "confidence": self.confidence,
            "needs_reply": self.needs_reply,
            "sender_type": self.sender_type,
            "reason": self.reason,
            "source": self.source,
            "needs_review": self.needs_review,
            "summary": self.summary,
            "asks": self.asks,
            "deadline": self.deadline,
            "received_at": self.received_at.isoformat() if self.received_at else None,
            "direction": self.direction,
            "archived": self.archived,
            "snoozed_until": self.snoozed_until.isoformat() if self.snoozed_until else None,
        }
