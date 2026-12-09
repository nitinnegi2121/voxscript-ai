"""
MongoDB implementation of TranscriptionRepositoryInterface.

Retry behavior:
  - Read operations (get_by_id, list_by_user, get_stats_for_user) retry on transient failures
  - Write operations (create, update, delete) do NOT retry due to:
    * create: Risk of duplicate transcriptions
    * update: Ambiguous outcome after timeout (may have succeeded)
    * delete: Ambiguous outcome after timeout (may have succeeded)
"""
from __future__ import annotations

import logging
import re as _re
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING

from app.core.retry import retry_async
from app.models.transcription import Transcription
from app.repositories.interfaces import TranscriptionRepositoryInterface

logger = logging.getLogger(__name__)


def _doc_to_transcription(doc: dict) -> Transcription:
    return Transcription(
        id=str(doc["_id"]),
        user_id=str(doc["user_id"]),
        title=doc["title"],
        content=doc["content"],
        language=doc.get("language", "en"),
        duration_seconds=doc.get("duration_seconds", 0.0),
        status=doc.get("status", "completed"),
        created_at=doc.get("created_at", datetime.now(timezone.utc)),
        updated_at=doc.get("updated_at", datetime.now(timezone.utc)),
    )


class MongoTranscriptionRepository(TranscriptionRepositoryInterface):

    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self._col = db["transcriptions"]

    async def create(
        self,
        user_id: str,
        title: str,
        content: str,
        language: str,
        duration_seconds: float,
    ) -> Transcription:
        """
        Create a new transcription.
        
        NOT RETRIED: Creating a transcription is non-idempotent. If a network
        timeout occurs after the insert succeeds but before the response arrives,
        retrying would create duplicate transcriptions.
        """
        now = datetime.now(timezone.utc)
        doc = {
            "user_id": ObjectId(user_id),
            "title": title,
            "content": content,
            "language": language,
            "duration_seconds": duration_seconds,
            "word_count": len(content.split()),
            "status": "completed",
            "created_at": now,
            "updated_at": now,
        }
        result = await self._col.insert_one(doc)
        doc["_id"] = result.inserted_id
        return _doc_to_transcription(doc)

    @retry_async(max_attempts=3, initial_delay=1.0)
    async def get_by_id(self, transcription_id: str) -> Optional[Transcription]:
        """
        Fetch transcription by ID.
        
        RETRIED: Read operation is safe to retry on transient failures.
        """
        try:
            oid = ObjectId(transcription_id)
        except Exception:
            return None
        doc = await self._col.find_one({"_id": oid})
        return _doc_to_transcription(doc) if doc else None

    @retry_async(max_attempts=3, initial_delay=1.0)
    async def list_by_user(
        self,
        user_id: str,
        page: int,
        page_size: int,
        search: Optional[str],
        sort: str,
        date_from: Optional[datetime],
        date_to: Optional[datetime],
    ) -> Tuple[List[Transcription], int]:
        """
        List transcriptions for a user with filtering.
        
        RETRIED: Read operation is safe to retry on transient failures.
        """
        query: dict = {"user_id": ObjectId(user_id)}

        # Substring search on title and content (regex, case-insensitive).
        # Avoids a dependency on the MongoDB text index and works against
        # any backend, including the in-memory test double.
        if search:
            escaped = _re.escape(search.strip())
            pattern = _re.compile(escaped, _re.IGNORECASE)
            query["$or"] = [
                {"title": {"$regex": pattern}},
                {"content": {"$regex": pattern}},
            ]

        # Date range
        if date_from or date_to:
            date_filter: dict = {}
            if date_from:
                date_filter["$gte"] = date_from
            if date_to:
                date_filter["$lte"] = date_to
            query["created_at"] = date_filter

        sort_direction = DESCENDING if sort == "newest" else ASCENDING
        sort_spec = [("created_at", sort_direction)]

        total = await self._col.count_documents(query)
        skip = (page - 1) * page_size

        cursor = (
            self._col.find(query)
            .sort(sort_spec)
            .skip(skip)
            .limit(page_size)
        )
        docs = await cursor.to_list(length=page_size)
        items = [_doc_to_transcription(d) for d in docs]
        return items, total

    async def update(
        self,
        transcription_id: str,
        title: Optional[str],
        content: Optional[str],
    ) -> Optional[Transcription]:
        """
        Update a transcription.
        
        NOT RETRIED: After a network timeout, we cannot know if the update
        succeeded on the server. Retrying could apply the update twice or
        overwrite intervening changes from other requests.
        """
        try:
            oid = ObjectId(transcription_id)
        except Exception:
            return None

        updates: dict = {"updated_at": datetime.now(timezone.utc)}
        if title is not None:
            updates["title"] = title
        if content is not None:
            updates["content"] = content
            updates["word_count"] = len(content.split())

        doc = await self._col.find_one_and_update(
            {"_id": oid},
            {"$set": updates},
            return_document=True,  # pymongo ReturnDocument.AFTER == True
        )
        return _doc_to_transcription(doc) if doc else None

    async def delete(self, transcription_id: str) -> bool:
        """
        Delete a transcription.
        
        NOT RETRIED: After a network timeout, we cannot know if the delete
        succeeded on the server. Retrying could attempt to delete a
        non-existent document or mask the original error.
        """
        try:
            oid = ObjectId(transcription_id)
        except Exception:
            return False
        result = await self._col.delete_one({"_id": oid})
        return result.deleted_count > 0

    @retry_async(max_attempts=3, initial_delay=1.0)
    async def get_stats_for_user(self, user_id: str) -> dict:
        """
        Get aggregate statistics for a user.
        
        RETRIED: Aggregation is a read operation, safe to retry on transient failures.
        """
        owner = {"user_id": ObjectId(user_id)}

        # Totals via a simple $group (mongomock-compatible, no $facet)
        totals_cursor = self._col.aggregate([
            {"$match": owner},
            {
                "$group": {
                    "_id": None,
                    "total_transcriptions": {"$sum": 1},
                    "total_duration_seconds": {"$sum": "$duration_seconds"},
                    "total_words": {"$sum": "$word_count"},
                }
            },
        ])
        totals_docs = await totals_cursor.to_list(length=1)
        totals = totals_docs[0] if totals_docs else {}

        # Language breakdown
        lang_cursor = self._col.aggregate([
            {"$match": owner},
            {
                "$group": {
                    "_id": "$language",
                    "count": {"$sum": 1},
                }
            },
            {"$sort": {"count": -1}},
        ])
        lang_docs = await lang_cursor.to_list(length=50)
        languages = [
            {"language": d["_id"] or "en", "count": d["count"]}
            for d in lang_docs
        ]

        # Recent 5 items
        recent_docs = await (
            self._col.find(owner)
            .sort("created_at", DESCENDING)
            .limit(5)
            .to_list(length=5)
        )

        total_transcriptions = totals.get("total_transcriptions", 0)
        total_duration = totals.get("total_duration_seconds", 0.0) or 0.0
        average_duration = (
            total_duration / total_transcriptions
            if total_transcriptions else 0.0
        )

        return {
            "total_transcriptions": total_transcriptions,
            "total_duration_seconds": round(total_duration, 2),
            "total_words": totals.get("total_words", 0) or 0,
            "average_duration_seconds": round(average_duration, 2),
            "languages": languages,
            "recent": [_doc_to_transcription(d).to_dict() for d in recent_docs],
        }
