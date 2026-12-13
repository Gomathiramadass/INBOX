"""Pydantic v2 schemas for the accounts (OAuth) endpoints."""
from __future__ import annotations

from pydantic import BaseModel, Field


class ConnectResponse(BaseModel):
    auth_url: str
    state: str


class AccountOut(BaseModel):
    id: str
    provider: str
    email: str
    status: str
    scopes: str | None = None
    last_sync: str | None = None
    auto_sync: bool = False
    message_count: int = 0
    is_google: bool = False


class ActivateRequest(BaseModel):
    account_id: str


class SyncResponse(BaseModel):
    job_id: str


class JobResponse(BaseModel):
    state: str
    percent: int
    error: str | None = None
    synced: int = 0
