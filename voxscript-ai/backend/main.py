"""
VoxScript AI — FastAPI application entry point.

Startup sequence:
  1. Load settings (Pydantic Settings from .env)
  2. Connect to MongoDB and create indexes
  3. Register all API routers
  4. Apply CORS middleware

Shutdown sequence:
  1. Close MongoDB connection
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.transcriptions import router as transcriptions_router
from app.core.config import get_settings
from app.core.rate_limiter import RateLimitMiddleware, create_rate_limiter
from app.database import close_db, connect_db
from app.websocket.router import router as ws_router

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)


# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage startup and shutdown side effects."""
    settings = get_settings()
    logger.info("Starting VoxScript AI — environment: %s", settings.environment)

    try:
        await connect_db()
    except Exception as exc:
        logger.critical("Failed to connect to MongoDB: %s", exc)
        raise

    yield  # ← application runs here

    await close_db()
    logger.info("VoxScript AI shut down cleanly.")


# ── Application factory ───────────────────────────────────────────────────────

def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="VoxScript AI",
        description=(
            "Real-Time Multilingual Speech-to-Text SaaS Platform.\n\n"
            "Supports English, Hindi, and mixed Hinglish speech via "
            "Google Gemini Live API.\n\n"
            "All endpoints under `/api/*` require a valid Bearer JWT "
            "except `/api/auth/register` and `/api/auth/login`."
        ),
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # ── CORS ──────────────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Rate Limiting ─────────────────────────────────────────────────────────
    # In-memory rate limiter (per-instance, not shared across containers)
    # Exempt paths: /health, /docs, /redoc, /openapi.json
    rate_limiter = create_rate_limiter()
    app.add_middleware(RateLimitMiddleware, limiter=rate_limiter)

    # ── Routers ───────────────────────────────────────────────────────────────
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(transcriptions_router)
    app.include_router(ws_router)

    return app


app = create_app()


# ── Dev entry point ───────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info",
    )
