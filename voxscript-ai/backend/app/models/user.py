"""
Pure-Python domain model for a user.

This dataclass has zero database dependencies — it is what the
service layer works with.  Repositories are responsible for
converting between this model and the MongoDB document format.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class User:
    id: str                          # str representation of ObjectId
    name: str
    email: str
    hashed_password: str
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def to_safe_dict(self) -> dict:
        """Return a dict safe to expose in API responses (no password)."""
        return {
            "id": self.id,
            "name": self.name,
            "email": self.email,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }
