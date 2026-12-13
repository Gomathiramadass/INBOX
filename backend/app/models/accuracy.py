"""Accuracy and voice models (Prompt 5).

SenderStats, LearnedRule, Label, CorrectedMail, VoiceProfile — all live in the
local DB and are deleted by DELETE /settings/data and DELETE /accounts/<id>.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from sqlalchemy import String, ForeignKey, DateTime, Enum, Integer, Boolean, Float, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.extensions import db


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class SenderStats(db.Model):
    """Per-sender behavior signals used to derive sender_importance."""
    __tablename__ = "sender_stats"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    sender_email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    sender_domain: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    messages_received: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    times_replied: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    avg_reply_time_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    times_archived_without_reading: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    times_reclassified: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    sender_importance: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    last_updated: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("user_id", "sender_email", name="uq_sender_stats_user_email"),
    )

    user = relationship("User", back_populates="sender_stats")


class LearnedRule(db.Model):
    """(sender or domain, subject_pattern) -> lane after 2 consistent corrections."""
    __tablename__ = "learned_rule"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(20), nullable=False)  # "sender" | "domain"
    target_value: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    subject_pattern: Mapped[str | None] = mapped_column(String(500), nullable=True)
    lane: Mapped[int] = mapped_column(Integer, nullable=False)
    correction_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    confirmed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="0")
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("user_id", "target_type", "target_value", "subject_pattern", name="uq_learned_rule"),
    )

    user = relationship("User", back_populates="learned_rules")


class Label(db.Model):
    """User training labels: message_id -> lane, source="train"."""
    __tablename__ = "label"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    message_id: Mapped[str] = mapped_column(String(36), ForeignKey("messages.id", ondelete="CASCADE"), nullable=False, index=True)
    lane: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_lane: Mapped[int | None] = mapped_column(Integer, nullable=True)  # model's guess before the label
    source: Mapped[str] = mapped_column(String(20), nullable=False)  # "train" | "correct"
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("message_id", name="uq_label_message"),
    )

    user = relationship("User", back_populates="labels")
    message = relationship("Message", back_populates="labels")


class CorrectedMail(db.Model):
    """Corrected mails used for few-shot similarity in triage."""
    __tablename__ = "corrected_mail"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    message_id: Mapped[str] = mapped_column(String(36), ForeignKey("messages.id", ondelete="CASCADE"), nullable=False, index=True)
    lane: Mapped[int] = mapped_column(Integer, nullable=False)
    subject: Mapped[str | None] = mapped_column(String(500), nullable=True)
    sender_domain: Mapped[str | None] = mapped_column(String(255), nullable=True)
    body_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="corrected_mails")


class VoiceProfile(db.Model):
    """Per-user voice calibration for draft generation."""
    __tablename__ = "voice_profile"

    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    greeting: Mapped[str | None] = mapped_column(String(200), nullable=True)
    sign_off: Mapped[str | None] = mapped_column(String(200), nullable=True)
    average_length: Mapped[int | None] = mapped_column(Integer, nullable=True)
    formality: Mapped[str | None] = mapped_column(String(20), nullable=True)  # friendly | neutral | formal
    uses_contractions: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="0")
    favourite_phrases: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array
    never_write: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON array
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    user = relationship("User", back_populates="voice_profile")


class DraftEdit(db.Model):
    """Track edits the user makes to generated drafts."""
    __tablename__ = "draft_edit"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    draft_id: Mapped[str] = mapped_column(String(36), ForeignKey("drafts.id", ondelete="CASCADE"), nullable=False, index=True)
    final_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    edit_distance: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    draft = relationship("Draft", back_populates="edits")

