"""
Pydantic v2 request/response schemas for authentication endpoints.
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.sanitization import sanitize_single_line


# ── Request bodies ────────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100, examples=["Priya Sharma"])
    email: EmailStr = Field(..., examples=["priya@example.com"])
    password: str = Field(..., min_length=8, max_length=128, examples=["SecureP@ss1"])

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, v: str) -> str:
        # Sanitize: remove control chars, zero-width spaces, etc.
        sanitized = sanitize_single_line(v)
        if not sanitized:
            raise ValueError("name must not be blank")
        return sanitized

    @field_validator("password")
    @classmethod
    def password_complexity(cls, v: str) -> str:
        if not any(c.isupper() for c in v):
            raise ValueError("password must contain at least one uppercase letter")
        if not any(c.isdigit() for c in v):
            raise ValueError("password must contain at least one digit")
        return v


class LoginRequest(BaseModel):
    email: EmailStr = Field(..., examples=["priya@example.com"])
    password: str = Field(..., examples=["SecureP@ss1"])


# ── Response bodies ───────────────────────────────────────────────────────────

class UserResponse(BaseModel):
    id: str
    name: str
    email: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int          # seconds
    user: UserResponse


class MessageResponse(BaseModel):
    message: str
