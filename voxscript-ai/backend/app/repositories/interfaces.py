"""
Abstract repository interfaces.

All database implementations (MongoDB today, SQLAlchemy tomorrow)
must satisfy these contracts.  Services depend only on these ABCs —
never on Motor or any other driver directly.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import List, Optional, Tuple


class UserRepositoryInterface(ABC):

    @abstractmethod
    async def create(
        self,
        name: str,
        email: str,
        hashed_password: str,
    ):
        """Persist a new user and return the created User domain object."""
        ...

    @abstractmethod
    async def get_by_id(self, user_id: str):
        """Return a User by primary key, or None if not found."""
        ...

    @abstractmethod
    async def get_by_email(self, email: str):
        """Return a User by email address, or None if not found."""
        ...

    @abstractmethod
    async def email_exists(self, email: str) -> bool:
        """Return True if the email is already registered."""
        ...


class TranscriptionRepositoryInterface(ABC):

    @abstractmethod
    async def create(
        self,
        user_id: str,
        title: str,
        content: str,
        language: str,
        duration_seconds: float,
    ):
        """Persist a new transcription and return the domain object."""
        ...

    @abstractmethod
    async def get_by_id(self, transcription_id: str):
        """Return a Transcription by id, or None."""
        ...

    @abstractmethod
    async def list_by_user(
        self,
        user_id: str,
        page: int,
        page_size: int,
        search: Optional[str],
        sort: str,
        date_from: Optional[datetime],
        date_to: Optional[datetime],
        languages: Optional[List[str]],
        status: Optional[str],
        min_duration: Optional[float],
        max_duration: Optional[float],
        min_words: Optional[int],
        max_words: Optional[int],
    ) -> Tuple[List, int]:
        """
        Return (items, total_count) for the given filters.
        items is a list of Transcription domain objects.
        
        Parameters:
        - user_id: Filter transcriptions by owner
        - page, page_size: Pagination
        - search: Text search on title and content
        - sort: Sort order (newest, oldest, created_at_desc, created_at_asc, etc.)
        - date_from, date_to: Filter by created_at date range
        - languages: Filter by list of language codes (e.g. ["en", "hi"])
        - status: Filter by status (active, completed, error)
        - min_duration, max_duration: Filter by duration in seconds
        - min_words, max_words: Filter by word count
        """
        ...

    @abstractmethod
    async def update(
        self,
        transcription_id: str,
        title: Optional[str],
        content: Optional[str],
    ):
        """Apply partial updates and return the updated domain object, or None."""
        ...

    @abstractmethod
    async def delete(self, transcription_id: str) -> bool:
        """Delete by id; return True if a document was removed."""
        ...

    @abstractmethod
    async def get_stats_for_user(self, user_id: str) -> dict:
        """
        Return aggregate stats for the dashboard:
          total_transcriptions, total_duration_seconds,
          average_duration_seconds, recent (last 5 items)
        """
        ...
