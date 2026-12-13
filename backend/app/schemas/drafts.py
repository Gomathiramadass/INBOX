"""Pydantic v2 schemas for draft endpoints."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class DraftCreateRequest(BaseModel):
    style: str = Field(default="default", pattern="^(default|short|formal)$")


class DraftResponse(BaseModel):
    id: str
    message_id: str
    user_id: str
    version: int
    body: str
    status: str
    created_at: datetime | None = None
    placeholders: str | list[str] | None = None
    warnings: str | list[str] | None = None
    assumptions: str | list[str] | None = None


class DraftSendResponse(BaseModel):
    undo_token: str
    send_at: str


class DraftPatchRequest(BaseModel):
    body: str
