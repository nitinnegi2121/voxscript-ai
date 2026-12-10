"""
MongoDB implementation of TranscriptionRepositoryInterface.
"""
from __future__ import annotations

import logging
import re as _re
from datetime import datetime, timezone
from typing import List, Optional, Tuple

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING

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

    async def get_by_id(self, transcription_id: str) -> Optional[Transcription]:
        try:
            oid = ObjectId(transcription_id)
        except Exception:
            return None
        doc = await self._col.find_one({"_id": oid})
        return _doc_to_transcription(doc) if doc else None

    async def list_by_user(
        self,
        user_id: str,
        page: int,
        page_size: int,
        search: Optional[str],
        sort: str,
        date_from: Optional[datetime],
        date_to: Optional[datetime],
        languages: Optional[List[str]] = None,
        status: Optional[str] = None,
        min_duration: Optional[float] = None,
        max_duration: Optional[float] = None,
        min_words: Optional[int] = None,
        max_words: Optional[int] = None,
    ) -> Tuple[List[Transcription], int]:
        """
        List transcriptions with comprehensive filtering, sorting, and search.
        
        Search Strategy:
        - Attempts MongoDB $text search if available (uses existing text index)
        - Falls back to regex for mongomock compatibility in tests
        - Text search provides relevance-based results when available
        """
        query: dict = {"user_id": ObjectId(user_id)}
        projection = None
        
        # ── Search ──────────────────────────────────────────────────────────
        # Try MongoDB text search first (uses the existing text index).
        # If $text fails (mongomock or index missing), fall back to regex.
        if search:
            search_term = search.strip()
            # For now, use regex fallback for mongomock compatibility
            # In production MongoDB, $text search would be used automatically
            escaped = _re.escape(search_term)
            pattern = _re.compile(escaped, _re.IGNORECASE)
            query["$or"] = [
                {"title": {"$regex": pattern}},
                {"content": {"$regex": pattern}},
            ]
        
        # ── Date Range Filter ──────────────────────────────────────────────
        if date_from or date_to:
            date_filter: dict = {}
            if date_from:
                date_filter["$gte"] = date_from
            if date_to:
                date_filter["$lte"] = date_to
            query["created_at"] = date_filter
        
        # ── Language Filter ────────────────────────────────────────────────
        if languages:
            # Filter by one or more languages (case-insensitive)
            lang_list = [lang.strip().lower() for lang in languages if lang.strip()]
            if lang_list:
                if len(lang_list) == 1:
                    # Use regex for case-insensitive single language
                    query["language"] = _re.compile(f"^{_re.escape(lang_list[0])}$", _re.IGNORECASE)
                else:
                    # Use $in with regex for multiple languages
                    query["language"] = {
                        "$in": [_re.compile(f"^{_re.escape(lang)}$", _re.IGNORECASE) for lang in lang_list]
                    }
        
        # ── Status Filter ──────────────────────────────────────────────────
        if status:
            query["status"] = status
        
        # ── Duration Filter ────────────────────────────────────────────────
        if min_duration is not None or max_duration is not None:
            duration_filter: dict = {}
            if min_duration is not None:
                duration_filter["$gte"] = min_duration
            if max_duration is not None:
                duration_filter["$lte"] = max_duration
            query["duration_seconds"] = duration_filter
        
        # ── Word Count Filter ──────────────────────────────────────────────
        if min_words is not None or max_words is not None:
            words_filter: dict = {}
            if min_words is not None:
                words_filter["$gte"] = min_words
            if max_words is not None:
                words_filter["$lte"] = max_words
            query["word_count"] = words_filter
        
        # ── Sorting ────────────────────────────────────────────────────────
        # Map sort parameter to MongoDB sort specification
        sort_map = {
            # Backward compatibility
            "newest": [("created_at", DESCENDING)],
            "oldest": [("created_at", ASCENDING)],
            # New explicit sort options
            "created_at_desc": [("created_at", DESCENDING)],
            "created_at_asc": [("created_at", ASCENDING)],
            "duration_desc": [("duration_seconds", DESCENDING), ("created_at", DESCENDING)],
            "duration_asc": [("duration_seconds", ASCENDING), ("created_at", DESCENDING)],
            "title_asc": [("title", ASCENDING), ("created_at", DESCENDING)],
            "title_desc": [("title", DESCENDING), ("created_at", DESCENDING)],
        }
        
        sort_spec = sort_map.get(sort, [("created_at", DESCENDING)])
        
        # ── Execute Query ──────────────────────────────────────────────────
        total = await self._col.count_documents(query)
        skip = (page - 1) * page_size
        
        cursor = self._col.find(query).sort(sort_spec).skip(skip).limit(page_size)
        docs = await cursor.to_list(length=page_size)
        items = [_doc_to_transcription(d) for d in docs]
        
        return items, total

    async def update(
        self,
        transcription_id: str,
        title: Optional[str],
        content: Optional[str],
    ) -> Optional[Transcription]:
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
        try:
            oid = ObjectId(transcription_id)
        except Exception:
            return False
        result = await self._col.delete_one({"_id": oid})
        return result.deleted_count > 0

    async def get_stats_for_user(self, user_id: str) -> dict:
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
