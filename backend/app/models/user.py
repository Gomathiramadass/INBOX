"""User and Settings models."""
from __future__ import annotations

from datetime import datetime, timezone
import uuid
from sqlalchemy import String, Boolean, DateTime, Enum, ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.extensions import db


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(db.Model):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    onboarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    settings: Mapped["Settings"] = relationship(back_populates="user", cascade="all, delete-orphan")
    accounts: Mapped[list["Account"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    messages: Mapped[list["Message"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    drafts: Mapped[list["Draft"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    tasks: Mapped[list["Task"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    activity_logs: Mapped[list["ActivityLog"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    feedback: Mapped[list["Feedback"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    sender_stats: Mapped[list["SenderStats"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    learned_rules: Mapped[list["LearnedRule"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    labels: Mapped[list["Label"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    corrected_mails: Mapped[list["CorrectedMail"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    voice_profile: Mapped["VoiceProfile"] = relationship(back_populates="user", cascade="all, delete-orphan", uselist=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "email": self.email,
            "name": self.name,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "onboarded_at": self.onboarded_at.isoformat() if self.onboarded_at else None,
            "is_active": self.is_active,
        }


class Settings(db.Model):
    __tablename__ = "settings"

    user_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    access_level: Mapped[str] = mapped_column(
        Enum("read_only", "read_draft", "read_draft_send", name="access_level_enum"),
        default="read_draft",
        nullable=False,
    )
    learn_style: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    track_replies: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    retention: Mapped[str] = mapped_column(String(10), default="24h", nullable=False)
    reduce_motion: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Days after a sent reply before a no-reply follow-up reminder is created.
    followup_days: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    # Active account id for multi-account inbox switching. NULL means "all
    # the user's accounts" (fallback) — normally set to one account.
    active_account_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True
    )
    # Knowledge profile for the v2 draft prompt (JSON text).
    knowledge_profile: Mapped[str | None] = mapped_column(Text, nullable=True)

    user: Mapped["User"] = relationship(back_populates="settings")

    def to_dict(self) -> dict:
        return {
            "user_id": self.user_id,
            "access_level": self.access_level,
            "learn_style": self.learn_style,
            "track_replies": self.track_replies,
            "retention": self.retention,
            "reduce_motion": self.reduce_motion,
            "followup_days": self.followup_days,
            "active_account_id": self.active_account_id,
            "knowledge_profile": self.knowledge_profile,
        }
