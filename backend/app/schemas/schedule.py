"""Pydantic v2 schemas for scheduling endpoints."""
from __future__ import annotations

from pydantic import BaseModel


class SlotProposalResponse(BaseModel):
    id: str
    message_id: str
    start: str
    end: str
    tz: str
    note: str | None = None
    chosen: bool


class SlotsResponse(BaseModel):
    slots: list[SlotProposalResponse]


class ConfirmResponse(BaseModel):
    event_id: str | None = None
    message: str
