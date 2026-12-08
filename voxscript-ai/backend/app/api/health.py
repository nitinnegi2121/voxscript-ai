"""
Health check endpoint.

GET /health

Used by Render, load balancers and uptime monitors.
Returns 200 when the application and database are reachable.
Returns 503 when the database is unavailable.
"""
from __future__ import annotations

import logging
import time

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse

from app.database import get_database

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    summary="Application health check",
    response_description="Service status and database connectivity",
)
async def health_check() -> JSONResponse:
    start = time.monotonic()

    db_status = "ok"
    db_message = ""
    http_status = status.HTTP_200_OK

    try:
        db = get_database()
        await db.client.admin.command("ping")
    except Exception as exc:
        db_status = "unavailable"
        db_message = str(exc)
        http_status = status.HTTP_503_SERVICE_UNAVAILABLE
        logger.error("Health check — DB unreachable: %s", exc)

    latency_ms = round((time.monotonic() - start) * 1000, 1)

    return JSONResponse(
        status_code=http_status,
        content={
            "status": "ok" if http_status == 200 else "degraded",
            "database": {"status": db_status, "message": db_message},
            "latency_ms": latency_ms,
        },
    )
