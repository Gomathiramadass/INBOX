"""Pydantic v2 schemas for settings endpoints."""
from __future__ import annotations

from pydantic import BaseModel, Field


class SettingsResponse(BaseModel):
    user_id: str
    user_name: str = ""
    access_level: str
    learn_style: bool
    track_replies: bool
    retention: str
    reduce_motion: bool
    followup_days: int = 3
    active_account_id: str | None = None


class SettingsPatchRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    access_level: str | None = Field(default=None, pattern="^(read_only|read_draft|read_draft_send)$")
    learn_style: bool | None = None
    track_replies: bool | None = None
    retention: str | None = Field(default=None, pattern="^(24h|7d|30d)$")
    reduce_motion: bool | None = None


class ExportResponse(BaseModel):
    export_url: str | None = None
    message: str


class DeleteDataRequest(BaseModel):
    confirm_email: str
