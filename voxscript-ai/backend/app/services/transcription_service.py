"""
Transcription business logic.

The service layer owns all rules — ownership checks, title
generation, pagination math, and stats aggregation.  It coordinates
the repository but never touches Motor documents directly.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Optional

from app.models.transcription import Transcription
from app.repositories.interfaces import TranscriptionRepositoryInterface
from app.schemas.transcription import (
    CreateTranscriptionRequest,
    PaginatedTranscriptionsResponse,
    TranscriptionQueryParams,
    TranscriptionResponse,
    UpdateTranscriptionRequest,
)

logger = logging.getLogger(__name__)


class TranscriptionNotFoundError(Exception):
    """Raised when the transcription does not exist."""


class TranscriptionOwnershipError(Exception):
    """Raised when the transcription belongs to another user."""


def generate_title(content: str, created_at: Optional[datetime] = None) -> str:
    """
    Build a human-friendly title from the transcript content.

    Uses the first few words of the transcript, falling back to a
    timestamped label for empty/whitespace-only content.
    """
    words = content.strip().split()
    if words:
        preview = " ".join(words[:7])
        if len(preview) > 60:
            preview = preview[:57].rstrip() + "..."
        return preview

    ts = created_at or datetime.now(timezone.utc)
    return f"Session – {ts.strftime('%Y-%m-%d %H:%M')}"


class TranscriptionService:
    def __init__(self, transcription_repo: TranscriptionRepositoryInterface) -> None:
        self._transcriptions = transcription_repo

    # ── Create ───────────────────────────────────────────────────────────────

    async def create(
        self,
        user_id: str,
        content: str,
        language: str = "en",
        duration_seconds: float = 0.0,
        title: Optional[str] = None,
    ) -> Transcription:
        """
        Persist a completed transcription.

        Title is auto-generated from the content when not provided
        (used by the WebSocket session pipeline).
        """
        final_title = (title or "").strip() or generate_title(content)
        transcription = await self._transcriptions.create(
            user_id=user_id,
            title=final_title,
            content=content,
            language=language,
            duration_seconds=duration_seconds,
        )
        logger.info(
            "Transcription created id=%s user=%s chars=%d",
            transcription.id, user_id, len(content),
        )
        return transcription

    async def create_from_request(
        self,
        user_id: str,
        data: CreateTranscriptionRequest,
    ) -> Transcription:
        """Create from a validated API request body."""
        return await self.create(
            user_id=user_id,
            content=data.content,
            language=data.language,
            duration_seconds=data.duration_seconds,
            title=data.title,
        )

    # ── Read ─────────────────────────────────────────────────────────────────

    async def _get_owned(self, user_id: str, transcription_id: str) -> Transcription:
        """
        Fetch a transcription and verify ownership.
        Raises TranscriptionNotFoundError / TranscriptionOwnershipError.
        """
        transcription = await self._transcriptions.get_by_id(transcription_id)
        if transcription is None:
            raise TranscriptionNotFoundError(
                f"Transcription '{transcription_id}' was not found."
            )
        if transcription.user_id != user_id:
            raise TranscriptionOwnershipError(
                "You do not have access to this transcription."
            )
        return transcription

    async def get_for_user(self, user_id: str, transcription_id: str) -> Transcription:
        return await self._get_owned(user_id, transcription_id)

    async def list_for_user(
        self,
        user_id: str,
        params: TranscriptionQueryParams,
    ) -> PaginatedTranscriptionsResponse:
        # Parse languages parameter (comma-separated string to list)
        languages = None
        if params.languages:
            languages = [lang.strip() for lang in params.languages.split(",") if lang.strip()]
        
        items, total = await self._transcriptions.list_by_user(
            user_id=user_id,
            page=params.page,
            page_size=params.page_size,
            search=params.search,
            sort=params.sort,
            date_from=params.date_from,
            date_to=params.date_to,
            languages=languages,
            status=params.status,
            min_duration=params.min_duration,
            max_duration=params.max_duration,
            min_words=params.min_words,
            max_words=params.max_words,
        )
        return PaginatedTranscriptionsResponse(
            items=[self.to_response(t) for t in items],
            total=total,
            page=params.page,
            page_size=params.page_size,
            total_pages=math.ceil(total / params.page_size) if total else 0,
        )

    async def get_stats(self, user_id: str) -> dict:
        stats = await self._transcriptions.get_stats_for_user(user_id)
        # Normalize recent items into response models
        recent = [
            TranscriptionResponse(
                id=r["id"],
                user_id=r["user_id"],
                title=r["title"],
                content=r["content"],
                language=r["language"],
                duration_seconds=r["duration_seconds"],
                status=r["status"],
                created_at=r["created_at"],
                updated_at=r["updated_at"],
            )
            for r in stats.get("recent", [])
        ]
        stats["recent"] = recent
        return stats

    # ── Update ───────────────────────────────────────────────────────────────

    async def update_for_user(
        self,
        user_id: str,
        transcription_id: str,
        data: UpdateTranscriptionRequest,
    ) -> Transcription:
        await self._get_owned(user_id, transcription_id)
        updated = await self._transcriptions.update(
            transcription_id=transcription_id,
            title=data.title,
            content=data.content,
        )
        if updated is None:
            raise TranscriptionNotFoundError(
                f"Transcription '{transcription_id}' was not found."
            )
        logger.info(
            "Transcription updated id=%s user=%s", transcription_id, user_id
        )
        return updated

    # ── Delete ────────────────────────────────────────────────────────────────

    async def delete_for_user(self, user_id: str, transcription_id: str) -> None:
        await self._get_owned(user_id, transcription_id)
        deleted = await self._transcriptions.delete(transcription_id)
        if not deleted:
            raise TranscriptionNotFoundError(
                f"Transcription '{transcription_id}' was not found."
            )
        logger.info(
            "Transcription deleted id=%s user=%s", transcription_id, user_id
        )

    # ── Helpers ───────────────────────────────────────────────────────────────

    @staticmethod
    def to_response(t: Transcription) -> TranscriptionResponse:
        return TranscriptionResponse(
            id=t.id,
            user_id=t.user_id,
            title=t.title,
            content=t.content,
            language=t.language,
            duration_seconds=t.duration_seconds,
            status=t.status,
            created_at=t.created_at,
            updated_at=t.updated_at,
        )
