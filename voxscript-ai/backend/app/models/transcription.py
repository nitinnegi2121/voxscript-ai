"""
Pure-Python domain model for a transcription.

Status values:
  - "active"    : recording in progress (not yet persisted)
  - "completed" : saved, full content available
  - "error"     : session ended with an error
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal

TranscriptionStatus = Literal["active", "completed", "error"]


@dataclass
class Transcription:
    id: str                              # str representation of ObjectId
    user_id: str                         # owner
    title: str
    content: str
    language: str                        # e.g. "en", "hi", "hinglish"
    duration_seconds: float
    status: TranscriptionStatus = "completed"
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "title": self.title,
            "content": self.content,
            "language": self.language,
            "duration_seconds": self.duration_seconds,
            "status": self.status,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
