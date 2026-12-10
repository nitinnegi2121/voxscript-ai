"""
Pydantic v2 request/response schemas for transcription endpoints.
"""
from __future__ import annotations

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, model_validator


TranscriptionStatus = Literal["active", "completed", "error"]


# ── Request bodies ────────────────────────────────────────────────────────────

class CreateTranscriptionRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200, examples=["Team standup – 2024-06-01"])
    content: str = Field(..., min_length=1, examples=["Hello everyone, aaj hum discuss karenge…"])
    language: str = Field(default="en", max_length=20, examples=["en", "hi", "hinglish"])
    duration_seconds: float = Field(..., ge=0, examples=[42.5])


class UpdateTranscriptionRequest(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=200)
    content: Optional[str] = Field(None, min_length=1)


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
    
    # Sorting: support both old and new values for backward compatibility
    sort: Literal[
        "newest", "oldest",  # backward compatibility
        "created_at_desc", "created_at_asc",
        "duration_desc", "duration_asc",
        "title_asc", "title_desc"
    ] = "newest"
    
    # Date filtering (existing)
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    
    # Language filtering (comma-separated list)
    languages: Optional[str] = Field(default=None, max_length=100)
    
    # Status filtering
    status: Optional[Literal["active", "completed", "error"]] = None
    
    # Duration filtering (in seconds)
    min_duration: Optional[float] = Field(default=None, ge=0)
    max_duration: Optional[float] = Field(default=None, ge=0)
    
    # Word count filtering
    min_words: Optional[int] = Field(default=None, ge=0)
    max_words: Optional[int] = Field(default=None, ge=0)
    
    @model_validator(mode='after')
    def validate_ranges(self) -> 'TranscriptionQueryParams':
        """Validate min/max ranges."""
        if self.min_duration is not None and self.max_duration is not None:
            if self.min_duration > self.max_duration:
                raise ValueError("min_duration cannot be greater than max_duration")
        
        if self.min_words is not None and self.max_words is not None:
            if self.min_words > self.max_words:
                raise ValueError("min_words cannot be greater than max_words")
        
        return self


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
