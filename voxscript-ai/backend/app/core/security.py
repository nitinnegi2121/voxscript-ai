"""
Security utilities: Argon2 password hashing and JWT handling.

Password hashing  — argon2-cffi via passlib CryptContext.
JWT               — python-jose with HS256.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings

# ── Password hashing ──────────────────────────────────────────────────────────
# Argon2id is the primary scheme; bcrypt is kept as a fallback for migrated
# accounts.  passlib handles transparent upgrades on next login.
_pwd_context = CryptContext(
    schemes=["argon2", "bcrypt"],
    deprecated="auto",
    argon2__memory_cost=65536,   # 64 MiB
    argon2__time_cost=3,
    argon2__parallelism=4,
)


def hash_password(plain: str) -> str:
    """Return an Argon2id hash of the plain-text password."""
    return _pwd_context.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    """Return True if plain matches the stored hash."""
    return _pwd_context.verify(plain, hashed)


# ── JWT ───────────────────────────────────────────────────────────────────────

def create_access_token(
    subject: str,                 # typically user_id
    extra_claims: Optional[dict] = None,
) -> tuple[str, int]:
    """
    Create a signed JWT access token.

    Returns (token_string, expires_in_seconds).
    """
    settings = get_settings()
    expire_minutes = settings.jwt_expire_minutes
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=expire_minutes)

    payload: dict = {
        "sub": subject,
        "exp": expires_at,
        "iat": datetime.now(timezone.utc),
        "type": "access",
    }
    if extra_claims:
        payload.update(extra_claims)

    token = jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    return token, expire_minutes * 60


def decode_access_token(token: str) -> Optional[str]:
    """
    Decode and validate a JWT access token.

    Returns the subject (user_id) on success, None on any failure.
    """
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
        subject: Optional[str] = payload.get("sub")
        token_type: Optional[str] = payload.get("type")

        if subject is None or token_type != "access":
            return None
        return subject

    except JWTError:
        return None
