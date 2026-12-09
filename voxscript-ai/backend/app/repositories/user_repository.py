"""
MongoDB implementation of UserRepositoryInterface.

All Motor calls are isolated here.  The service layer receives
plain User domain objects and never touches Motor documents.

Retry behavior:
  - Read operations (get_by_id, get_by_email, email_exists) retry on transient failures
  - Write operations (create) do NOT retry to prevent duplicate user creation
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.core.retry import retry_async
from app.models.user import User
from app.repositories.interfaces import UserRepositoryInterface

logger = logging.getLogger(__name__)


def _doc_to_user(doc: dict) -> User:
    """Convert a raw MongoDB document to a User domain object."""
    return User(
        id=str(doc["_id"]),
        name=doc["name"],
        email=doc["email"],
        hashed_password=doc["hashed_password"],
        created_at=doc.get("created_at", datetime.now(timezone.utc)),
        updated_at=doc.get("updated_at", datetime.now(timezone.utc)),
    )


class MongoUserRepository(UserRepositoryInterface):

    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self._col = db["users"]

    async def create(
        self,
        name: str,
        email: str,
        hashed_password: str,
    ) -> User:
        """
        Create a new user.
        
        NOT RETRIED: Creating a user is non-idempotent. If a network timeout
        occurs after the insert succeeds but before the response arrives,
        retrying would create a duplicate user (violating email uniqueness).
        """
        now = datetime.now(timezone.utc)
        doc = {
            "name": name,
            "email": email.strip().lower(),   # always store normalised
            "hashed_password": hashed_password,
            "created_at": now,
            "updated_at": now,
        }
        result = await self._col.insert_one(doc)
        doc["_id"] = result.inserted_id
        logger.debug("Created user %s", result.inserted_id)
        return _doc_to_user(doc)

    @retry_async(max_attempts=3, initial_delay=1.0)
    async def get_by_id(self, user_id: str) -> Optional[User]:
        """
        Fetch user by ID.
        
        RETRIED: Read operation is safe to retry on transient failures.
        """
        try:
            oid = ObjectId(user_id)
        except Exception:
            return None
        doc = await self._col.find_one({"_id": oid})
        return _doc_to_user(doc) if doc else None

    @retry_async(max_attempts=3, initial_delay=1.0)
    async def get_by_email(self, email: str) -> Optional[User]:
        """
        Fetch user by email.
        
        RETRIED: Read operation is safe to retry on transient failures.
        """
        doc = await self._col.find_one({"email": email.lower()})
        return _doc_to_user(doc) if doc else None

    @retry_async(max_attempts=3, initial_delay=1.0)
    async def email_exists(self, email: str) -> bool:
        """
        Check if email exists.
        
        RETRIED: Read operation is safe to retry on transient failures.
        """
        # Normalise to lowercase so UPPER@EXAMPLE.COM matches upper@example.com
        normalised = email.strip().lower()
        count = await self._col.count_documents({"email": normalised}, limit=1)
        return count > 0
