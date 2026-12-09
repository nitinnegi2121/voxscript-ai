"""
Pydantic v2 request/response schemas for transcription endpoints.
"""
from __future__ import annotations

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.sanitization import (
    sanitize_multiline,
    sanitize_search_query,
    sanitize_single_line,
)


TranscriptionStatus = Literal["active", "completed", "error"]


# ── Request bodies ────────────────────────────────────────────────────────────

class CreateTranscriptionRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200, examples=["Team standup – 2024-06-01"])
    content: str = Field(..., min_length=1, examples=["Hello everyone, aaj hum discuss karenge…"])
    language: str = Field(default="en", max_length=20, examples=["en", "hi", "hinglish"])
    duration_seconds: float = Field(..., ge=0, examples=[42.5])

    @field_validator("title")
    @classmethod
    def sanitize_title(cls, v: str) -> str:
        """Remove control characters and normalize whitespace from title."""
        sanitized = sanitize_single_line(v)
        if not sanitized:
            raise ValueError("title must not be blank after sanitization")
        return sanitized

    @field_validator("content")
    @classmethod
    def sanitize_content(cls, v: str) -> str:
        """Remove control characters while preserving newlines in content."""
        sanitized = sanitize_multiline(v)
        if not sanitized:
            raise ValueError("content must not be blank after sanitization")
        return sanitized


class UpdateTranscriptionRequest(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    content: Optional[str] = Field(None, min_length=1)

    @field_validator("title")
    @classmethod
    def sanitize_title(cls, v: Optional[str]) -> Optional[str]:
        """Remove control characters and normalize whitespace from title."""
        if v is None:
            return None
        sanitized = sanitize_single_line(v)
        if not sanitized:
            raise ValueError("title must not be blank after sanitization")
        return sanitized

    @field_validator("content")
    @classmethod
    def sanitize_content(cls, v: Optional[str]) -> Optional[str]:
        """Remove control characters while preserving newlines in content."""
        if v is None:
            return None
        sanitized = sanitize_multiline(v)
        if not sanitized:
            raise ValueError("content must not be blank after sanitization")
        return sanitized


# ── Response bodies ───────────────────────────────────────────────────────────

class TranscriptionResponse(BaseModel):
    id: str
    user_id: str
    title: str
    content: str
    language: str
    duration_seconds: float
    status: TranscriptionStatus
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PaginatedTranscriptionsResponse(BaseModel):
    items: List[TranscriptionResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


# ── Query params ──────────────────────────────────────────────────────────────

class TranscriptionQueryParams(BaseModel):
    """Validated query parameters for listing transcriptions."""
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    search: Optional[str] = Field(default=None, max_length=200)
    sort: Literal["newest", "oldest"] = "newest"
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None

    @field_validator("search")
    @classmethod
    def sanitize_search(cls, v: Optional[str]) -> Optional[str]:
        """Sanitize search query to remove control characters."""
        if v is None:
            return None
        sanitized = sanitize_search_query(v)
        # Return None if search becomes empty after sanitization
        return sanitized if sanitized else None


# ── Dashboard stats ───────────────────────────────────────────────────────────

class LanguageCount(BaseModel):
    language: str
    count: int


class DashboardStatsResponse(BaseModel):
    total_transcriptions: int
    total_duration_seconds: float
    total_words: int
    average_duration_seconds: float
    languages: List[LanguageCount]
    recent: List[TranscriptionResponse]
