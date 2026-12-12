"""Draft and PendingSend models."""
from __future__ import annotations

from datetime import datetime, timezone
import uuid
from sqlalchemy import String, ForeignKey, DateTime, Enum, Text, Integer, Boolean
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.extensions import db


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Draft(db.Model):
    __tablename__ = "drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    message_id: Mapped[str] = mapped_column(String(36), ForeignKey("messages.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    account_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("accounts.id", ondelete="CASCADE"), nullable=True, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Enum("generating", "proposed", "edited", "queued", "sent", "discarded", name="draft_status_enum"),
        default="generating",
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    # Placeholders ([...] tokens) extracted from the draft body; send is
    # blocked while any remain.
    placeholders: Mapped[str | None] = mapped_column(Text, nullable=True)
    warnings: Mapped[str | None] = mapped_column(Text, nullable=True)
    assumptions: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Prompt 5: final user-edited text and edit distance vs generated draft.
    final_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    edit_distance: Mapped[int | None] = mapped_column(Integer, nullable=True)

    message = relationship("Message", back_populates="drafts")
    user = relationship("User", back_populates="drafts")
    pending_send: Mapped["PendingSend"] = relationship(back_populates="draft", uselist=False, cascade="all, delete-orphan")
    edits: Mapped[list["DraftEdit"]] = relationship(back_populates="draft", cascade="all, delete-orphan")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "message_id": self.message_id,
            "user_id": self.user_id,
            "account_id": self.account_id,
            "version": self.version,
            "body": self.body,
            "status": self.status,
            "placeholders": self.placeholders,
            "warnings": self.warnings,
            "assumptions": self.assumptions,
            "final_text": self.final_text,
            "edit_distance": self.edit_distance,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class PendingSend(db.Model):
    __tablename__ = "pending_sends"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    draft_id: Mapped[str] = mapped_column(String(36), ForeignKey("drafts.id", ondelete="CASCADE"), nullable=False, unique=True)
    send_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    draft = relationship("Draft", back_populates="pending_send")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "draft_id": self.draft_id,
            "send_at": self.send_at.isoformat() if self.send_at else None,
            "cancelled": self.cancelled,
        }


class Outbox(db.Model):
    """Local stand-in for a real send (step 3): the mail that would leave."""

    __tablename__ = "outbox"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    draft_id: Mapped[str] = mapped_column(String(36), ForeignKey("drafts.id", ondelete="CASCADE"), nullable=False, index=True)
    to: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "draft_id": self.draft_id,
            "to": self.to,
            "subject": self.subject,
            "body": self.body,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
