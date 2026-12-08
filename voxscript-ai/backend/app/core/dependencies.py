"""
FastAPI dependency functions.

Provides:
  - get_db()                   → AsyncIOMotorDatabase
  - get_user_repository()      → MongoUserRepository
  - get_transcription_repository() → MongoTranscriptionRepository
  - get_auth_service()         → AuthService
  - get_current_user()         → User  (raises 401 if token invalid)

The repository and service factories are thin wrappers that wire
concrete implementations to the abstract interfaces.  Swapping
to SQLAlchemy means only changing these factories.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.security import decode_access_token
from app.database import get_database
from app.models.user import User
from app.repositories.transcription_repository import MongoTranscriptionRepository
from app.repositories.user_repository import MongoUserRepository
from app.services.auth_service import AuthService
from app.services.transcription_service import TranscriptionService

_bearer_scheme = HTTPBearer(auto_error=False)


# ── Database ──────────────────────────────────────────────────────────────────

def get_db():
    return get_database()


# ── Repositories ─────────────────────────────────────────────────────────────

def get_user_repository(db=Depends(get_db)) -> MongoUserRepository:
    return MongoUserRepository(db)


def get_transcription_repository(
    db=Depends(get_db),
) -> MongoTranscriptionRepository:
    return MongoTranscriptionRepository(db)


# ── Services ──────────────────────────────────────────────────────────────────

def get_auth_service(
    user_repo: MongoUserRepository = Depends(get_user_repository),
) -> AuthService:
    return AuthService(user_repo)


def get_transcription_service(
    transcription_repo: MongoTranscriptionRepository = Depends(
        get_transcription_repository
    ),
) -> TranscriptionService:
    return TranscriptionService(transcription_repo)


# ── Current user ──────────────────────────────────────────────────────────────

async def get_current_user(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(_bearer_scheme),
    ] = None,
    user_repo: MongoUserRepository = Depends(get_user_repository),
) -> User:
    """
    Validate the Bearer JWT and return the authenticated User.

    Raises HTTP 401 if:
      - No Authorization header present
      - Token is missing, malformed, expired, or has wrong type
      - User no longer exists in the database
    """
    _credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    if credentials is None:
        raise _credentials_exception

    user_id = decode_access_token(credentials.credentials)
    if user_id is None:
        raise _credentials_exception

    user = await user_repo.get_by_id(user_id)
    if user is None:
        raise _credentials_exception

    return user


# Convenience type alias for route signatures
CurrentUser = Annotated[User, Depends(get_current_user)]
