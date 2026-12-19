"""Pydantic v2 schemas for mail endpoints."""
from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, Field


class MessageResponse(BaseModel):
    id: str
    thread_id: str
    user_id: str
    account_id: str | None = None
    from_name: str
    from_email: str
    snippet: str
    category: int
    confidence: float | None = None
    source: str | None = None
    reason: str | None = None
    needs_review: bool = False
    received_at: datetime | None = None
    direction: str = "received"
    archived: bool
    snoozed_until: datetime | None = None
    summary: str | None = None
    asks: list[str] | None = None
    deadline: str | None = None
    draft_id: str | None = None
    body: str | None = None
    subject: str | None = None


class MailListResponse(BaseModel):
    messages: list[MessageResponse]
    lane_counts: list[int]
    sent_count: int = 0
    cursor: str | None = None


class ReclassifyRequest(BaseModel):
    category: int = Field(ge=0, le=4)


class ArchiveResponse(BaseModel):
    undo_token: str


class UndoRequest(BaseModel):
    undo_token: str


class SnoozeRequest(BaseModel):
    until: str
