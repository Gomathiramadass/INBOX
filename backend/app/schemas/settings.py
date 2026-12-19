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
    retention: str | None = Field(default=None, pattern="^(24h|7d|30d|sum)$")
    reduce_motion: bool | None = None


class KnowledgeProfile(BaseModel):
    name: str | None = None
    role: str | None = None
    signature: str | None = None
    default_tone: str | None = Field(default=None, pattern="^(friendly|neutral|formal)$")
    language: str | None = None
    timezone: str | None = None
    working_hours: str | None = None
    vip_senders: list[str] = []
    never_urgent: list[str] = []
    facts_you_may_use: list[str] = []
    reply_snippets: list[str] = []
    dont: list[str] = []


class SettingsProfilePatchRequest(BaseModel):
    profile: KnowledgeProfile | None = None


class ExportResponse(BaseModel):
    export_url: str | None = None
    message: str


class DeleteDataRequest(BaseModel):
    confirm_email: str
