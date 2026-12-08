"""
MongoDB implementation of UserRepositoryInterface.

All Motor calls are isolated here.  The service layer receives
plain User domain objects and never touches Motor documents.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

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

    async def get_by_id(self, user_id: str) -> Optional[User]:
        try:
            oid = ObjectId(user_id)
        except Exception:
            return None
        doc = await self._col.find_one({"_id": oid})
        return _doc_to_user(doc) if doc else None

    async def get_by_email(self, email: str) -> Optional[User]:
        doc = await self._col.find_one({"email": email.lower()})
        return _doc_to_user(doc) if doc else None

    async def email_exists(self, email: str) -> bool:
        # Normalise to lowercase so UPPER@EXAMPLE.COM matches upper@example.com
        normalised = email.strip().lower()
        count = await self._col.count_documents({"email": normalised}, limit=1)
        return count > 0
