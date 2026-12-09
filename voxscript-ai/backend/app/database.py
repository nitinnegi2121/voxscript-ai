"""
Motor (async MongoDB) client management.

Lifecycle:
  - connect_db()  called in FastAPI lifespan startup
  - close_db()    called in FastAPI lifespan shutdown
  - get_database() returns the active AsyncIOMotorDatabase instance

Index creation is idempotent — safe to call on every startup.

Retry behavior:
  - connect_db() retries on transient connection failures (max 3 attempts)
  - _create_indexes() retries on transient failures (idempotent operation)
  - Exponential backoff: 1s → 2s → 4s
"""
from __future__ import annotations

import logging
from typing import Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING, IndexModel

from app.core.config import get_settings
from app.core.retry import retry_async

logger = logging.getLogger(__name__)

_client: Optional[AsyncIOMotorClient] = None
_database: Optional[AsyncIOMotorDatabase] = None


@retry_async(max_attempts=3, initial_delay=1.0)
async def connect_db() -> None:
    """
    Open the Motor client and create collection indexes.
    
    Retries on transient connection failures with exponential backoff.
    Max 3 attempts with delays of 1s, 2s between retries.
    
    Safety: Closes any partially initialized client before retry to prevent
    connection leaks.
    """
    global _client, _database
    settings = get_settings()

    # Close any existing client before attempting connection
    # (important for retry safety - prevents connection leaks)
    if _client is not None:
        _client.close()
        _client = None
        _database = None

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


@retry_async(max_attempts=3, initial_delay=1.0)
async def _create_indexes() -> None:
    """
    Create all required indexes. All IndexModel calls are idempotent.
    
    Retries on transient connection failures (safe because index creation
    is idempotent - MongoDB handles duplicate index creation gracefully).
    """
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
            # Fast per-user listing
            IndexModel(
                [("user_id", ASCENDING), ("created_at", DESCENDING)],
                name="transcriptions_user_created",
            ),
            # Full-text search over title + content
            IndexModel(
                [("title", "text"), ("content", "text")],
                name="transcriptions_text_search",
            ),
            # Date-range filtering
            IndexModel([("created_at", DESCENDING)], name="transcriptions_created_at"),
        ]
    )

    logger.info("MongoDB indexes ensured.")
