"""Pydantic schemas for validating AI triage/draft output.

Validates the model's JSON against the schemas in PROMPTS_v2.md. On invalid
JSON the caller retries once, then falls back to lane 1 / confidence 0.
"""
from __future__ import annotations

from pydantic import BaseModel, Field, validator


class TriageResult(BaseModel):
    category: int = Field(ge=0, le=4)
    confidence: float = Field(ge=0.0, le=1.0)
    needs_reply: bool
    sender_type: str = Field(pattern="^(person|business|automated|marketing)$")
    summary: str
    asks: list[str]
    deadline: str | None = None
    key_facts: list[str]
    reason: str

    @validator("asks", "key_facts", pre=True)
    def _list_or_empty(cls, v):
        if v is None:
            return []
        if isinstance(v, list):
            return v
        return [str(v)]

    @validator("summary", "reason", pre=True)
    def _str_or_empty(cls, v):
        return str(v) if v is not None else ""


class DraftResult(BaseModel):
    draft: str
    placeholders: list[str] = []
    assumptions: list[str] = []
    answers_all_asks: bool = True
    warnings: list[str] = []

    @validator("placeholders", "assumptions", "warnings", pre=True)
    def _list_or_empty(cls, v):
        if v is None:
            return []
        if isinstance(v, list):
            return v
        return [str(v)]
