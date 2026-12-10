"""
Request ID middleware for correlation and observability.

Generates a unique request ID for every incoming HTTP request and includes
it in response headers and application logs. Accepts valid incoming request
IDs for distributed tracing.
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response as StarletteResponse

logger = logging.getLogger(__name__)

# Header name for request ID
REQUEST_ID_HEADER = "X-Request-ID"


def _is_valid_request_id(request_id: str) -> bool:
    """
    Validate that a request ID is a properly formatted UUID.
    
    Returns True if the request ID is a valid UUID (with or without hyphens),
    False otherwise.
    """
    if not request_id or not isinstance(request_id, str):
        return False
    
    # Remove hyphens and check if it's a valid hex string of correct length
    cleaned = request_id.replace("-", "")
    if len(cleaned) != 32:
        return False
    
    try:
        # Try to parse as UUID to validate format
        uuid.UUID(request_id)
        return True
    except (ValueError, AttributeError):
        return False


def _sanitize_path(path: str) -> str:
    """
    Sanitize request path to avoid logging sensitive information.
    
    Removes query parameters that might contain tokens or sensitive data.
    """
    # Remove query string
    if "?" in path:
        path = path.split("?")[0]
    return path


def _should_log_body(path: str, method: str) -> bool:
    """
    Determine if request body should be logged (never log sensitive endpoints).
    """
    # Never log auth endpoints (passwords, tokens)
    if "/auth/" in path.lower():
        return False
    # Never log any POST/PUT/PATCH that might contain sensitive data
    if method.upper() in ["POST", "PUT", "PATCH"]:
        return False
    return False  # By default, don't log request bodies


class RequestIDMiddleware(BaseHTTPMiddleware):
    """
    Middleware that generates or accepts request IDs and adds structured logging.
    
    Features:
    - Generates unique UUID for each request
    - Accepts valid incoming X-Request-ID headers
    - Rejects/replaces invalid request IDs
    - Returns request ID in X-Request-ID response header
    - Logs HTTP method, path, status code, and duration
    - Never logs passwords, tokens, or sensitive headers
    """
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """Process request with request ID tracking and logging."""
        
        # ── Generate or accept request ID ──────────────────────────────────
        incoming_id = request.headers.get(REQUEST_ID_HEADER)
        
        if incoming_id and _is_valid_request_id(incoming_id):
            # Accept valid incoming request ID
            request_id = incoming_id
            id_source = "client"
        else:
            # Generate new request ID
            request_id = str(uuid.uuid4())
            id_source = "generated"
            
            if incoming_id:
                # Log rejection of invalid incoming ID (without exposing the value)
                logger.warning(
                    "Rejected invalid %s header format, generated new ID: %s",
                    REQUEST_ID_HEADER,
                    request_id
                )
        
        # Store request ID in request state for access in route handlers
        request.state.request_id = request_id
        
        # ── Process request with timing ───────────────────────────────────
        start_time = time.time()
        response = None
        
        try:
            response = await call_next(request)
            duration_ms = (time.time() - start_time) * 1000
            
            # ── Structured logging ────────────────────────────────────────
            # Sanitize path to remove query parameters
            safe_path = _sanitize_path(request.url.path)
            
            # Log request completion with structured data
            logger.info(
                "HTTP %s %s → %d | %.2fms | request_id=%s | source=%s",
                request.method,
                safe_path,
                response.status_code,
                duration_ms,
                request_id,
                id_source
            )
            
        except Exception as exc:
            duration_ms = (time.time() - start_time) * 1000
            safe_path = _sanitize_path(request.url.path)
            
            # Log exception with request ID (use exception class name only)
            # Never log raw exception messages as they may contain sensitive data
            exception_type = type(exc).__name__
            logger.error(
                "HTTP %s %s → ERROR | %.2fms | request_id=%s | exception=%s",
                request.method,
                safe_path,
                duration_ms,
                request_id,
                exception_type
            )
            
            # Create a 500 error response with request ID
            response = StarletteResponse(
                content=b'{"detail":"Internal Server Error"}',
                status_code=500,
                media_type="application/json"
            )
        
        # Always add request ID to response headers (success or error)
        if response is not None:
            response.headers[REQUEST_ID_HEADER] = request_id
        
        return response
