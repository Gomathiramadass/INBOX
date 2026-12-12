"""Pydantic v2 schemas for task endpoints."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class TaskResponse(BaseModel):
    id: str
    user_id: str
    source_message_id: str | None = None
    title: str
    due_at: datetime | None = None
    confidence: int | None = None
    status: str
    created_at: datetime | None = None


class TaskCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=500)
    due_at: str | None = None
    from_message: str | None = None


class TaskPatchRequest(BaseModel):
    title: str | None = Field(default=None, max_length=500)
    due_at: str | None = None
    status: str | None = Field(default=None, pattern="^(suggested|open|done|dismissed)$")
