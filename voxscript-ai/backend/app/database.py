"""
Motor (async MongoDB) client management.

Lifecycle:
  - connect_db()  called in FastAPI lifespan startup
  - close_db()    called in FastAPI lifespan shutdown
  - get_database() returns the active AsyncIOMotorDatabase instance

Index creation is idempotent — safe to call on every startup.
"""
from __future__ import annotations

import logging
from typing import Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING, IndexModel

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_client: Optional[AsyncIOMotorClient] = None
_database: Optional[AsyncIOMotorDatabase] = None


async def connect_db() -> None:
    """Open the Motor client and create collection indexes."""
    global _client, _database
    settings = get_settings()

    logger.info("Connecting to MongoDB …")
    _client = AsyncIOMotorClient(
        settings.mongodb_url,
        serverSelectionTimeoutMS=5_000,
        connectTimeoutMS=5_000,
    )
    _database = _client[settings.mongodb_db_name]

    # Verify connectivity before proceeding
    await _client.admin.command("ping")
    logger.info("MongoDB connected — db: %s", settings.mongodb_db_name)

    await _create_indexes()


async def close_db() -> None:
    """Close the Motor client gracefully."""
    global _client, _database
    if _client is not None:
        _client.close()
        _client = None
        _database = None
        logger.info("MongoDB connection closed.")


def get_database() -> AsyncIOMotorDatabase:
    """
    Return the active database instance.
    Raises RuntimeError if called before connect_db().
    """
    if _database is None:
        raise RuntimeError(
            "Database is not initialised. "
            "Call connect_db() during application startup."
        )
    return _database


async def _create_indexes() -> None:
    """Create all required indexes.  All IndexModel calls are idempotent."""
    db = get_database()

    # ── users ─────────────────────────────────────────────
    await db.users.create_indexes(
        [
            IndexModel([("email", ASCENDING)], unique=True, name="users_email_unique"),
            IndexModel([("created_at", DESCENDING)], name="users_created_at"),
        ]
    )

    # ── transcriptions ────────────────────────────────────
    await db.transcriptions.create_indexes(
        [
            # Fast per-user listing sorted by date (most common query)
            IndexModel(
                [("user_id", ASCENDING), ("created_at", DESCENDING)],
                name="transcriptions_user_created",
            ),
            # Full-text search over title + content
            IndexModel(
                [("title", "text"), ("content", "text")],
                name="transcriptions_text_search",
            ),
            # Date-range filtering (standalone queries)
            IndexModel([("created_at", DESCENDING)], name="transcriptions_created_at"),
            # Language filtering with date sort (e.g., "show me all Hindi transcriptions")
            IndexModel(
                [("user_id", ASCENDING), ("language", ASCENDING), ("created_at", DESCENDING)],
                name="transcriptions_user_lang_created",
            ),
            # Duration filtering/sorting (e.g., "show me long recordings")
            IndexModel(
                [("user_id", ASCENDING), ("duration_seconds", DESCENDING), ("created_at", DESCENDING)],
                name="transcriptions_user_duration_created",
            ),
            # Word count filtering (e.g., "find short transcripts")
            IndexModel(
                [("user_id", ASCENDING), ("word_count", DESCENDING)],
                name="transcriptions_user_wordcount",
            ),
        ]
    )

    logger.info("MongoDB indexes ensured.")
