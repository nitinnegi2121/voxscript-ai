"""
Application configuration loaded from environment variables.
Uses Pydantic Settings v2 — all values are validated at startup.
"""
from functools import lru_cache
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ──────────────────────────────────────────
    environment: str = "development"

    # ── MongoDB ──────────────────────────────────────────────
    mongodb_url: str = "mongodb://localhost:27017"
    mongodb_db_name: str = "voxscript"

    # ── JWT ──────────────────────────────────────────────────
    jwt_secret_key: str = "insecure-dev-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    # ── Gemini ───────────────────────────────────────────────
    gemini_api_key: str = ""  # Must be set via environment variable
    # Must be a Live-capable model — gemini-1.5-flash does NOT support
    # the Live streaming protocol and will reject every connection.
    gemini_model: str = "gemini-2.0-flash-live-001"

    # ── Whisper (Local Speech-to-Text) ──────────────────────
    # Model size: tiny, base, small, medium, large
    # base = good balance of speed/accuracy (DEFAULT)
    whisper_model_size: str = "base"

    # ── CORS ─────────────────────────────────────────────────
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # ── Rate limiting ────────────────────────────────────────
    rate_limit_per_minute: int = 60

    # ── Audio ────────────────────────────────────────────────
    audio_sample_rate: int = 16000

    @field_validator("environment")
    @classmethod
    def validate_environment(cls, v: str) -> str:
        allowed = {"development", "production", "test"}
        if v not in allowed:
            raise ValueError(f"environment must be one of {allowed}")
        return v

    @property
    def cors_origins_list(self) -> List[str]:
        """Return CORS origins as a list, stripping whitespace."""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache()
def get_settings() -> Settings:
    """Cached settings instance — imported everywhere via this function."""
    return Settings()
