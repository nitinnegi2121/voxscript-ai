"""
Authentication business logic.

The service layer owns all rules — it coordinates repositories and
security utilities, but never touches Motor documents directly.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from app.core.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from app.models.user import User
from app.repositories.interfaces import UserRepositoryInterface
from app.schemas.auth import LoginRequest, RegisterRequest, TokenResponse, UserResponse

logger = logging.getLogger(__name__)


class AuthenticationError(Exception):
    """Raised when credentials are invalid."""


class DuplicateEmailError(Exception):
    """Raised when the email is already registered."""


class AuthService:
    def __init__(self, user_repo: UserRepositoryInterface) -> None:
        self._users = user_repo

    # ── Register ──────────────────────────────────────────────────────────────

    async def register(self, data: RegisterRequest) -> TokenResponse:
        """
        Create a new account and return a JWT token response.

        Raises DuplicateEmailError if the email already exists.
        """
        email = data.email.lower().strip()

        if await self._users.email_exists(email):
            raise DuplicateEmailError(f"Email '{email}' is already registered.")

        hashed = hash_password(data.password)
        user = await self._users.create(
            name=data.name.strip(),
            email=email,
            hashed_password=hashed,
        )
        logger.info("New user registered: %s", user.id)
        return self._build_token_response(user)

    # ── Login ─────────────────────────────────────────────────────────────────

    async def login(self, data: LoginRequest) -> TokenResponse:
        """
        Verify credentials and return a JWT token response.

        Raises AuthenticationError on bad email or password.
        Always use constant-time comparison — passlib handles that
        inside verify_password via argon2.
        """
        email = data.email.lower().strip()
        user = await self._users.get_by_email(email)

        # Deliberate: same error message for wrong email AND wrong password
        # to avoid user-enumeration attacks.
        if user is None or not verify_password(data.password, user.hashed_password):
            raise AuthenticationError("Invalid email or password.")

        logger.info("User logged in: %s", user.id)
        return self._build_token_response(user)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _build_token_response(self, user: User) -> TokenResponse:
        token, expires_in = create_access_token(subject=user.id)
        return TokenResponse(
            access_token=token,
            token_type="bearer",
            expires_in=expires_in,
            user=UserResponse(
                id=user.id,
                name=user.name,
                email=user.email,
                created_at=user.created_at,
                updated_at=user.updated_at,
            ),
        )
