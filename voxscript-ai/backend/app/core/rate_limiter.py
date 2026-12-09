"""
Rate limiting middleware for FastAPI.

Implements a simple in-memory token bucket rate limiter that tracks
requests per client IP address.  Requests exceeding the configured
limit receive HTTP 429 Too Many Requests.

Limitations:
  - In-memory storage means limits are per application instance,
    not shared across multiple Render/Docker containers.
  - For production multi-instance deployments, consider Redis-backed
    rate limiting (e.g., slowapi, fastapi-limiter).
  - IP-based limiting may be bypassed by proxies or VPNs.

Configuration:
  - rate_limit_per_minute: Maximum requests allowed per client per minute

Security - X-Forwarded-For Trust Model:
  - Render deployment: X-Forwarded-For is trusted in production
    * Render services are ONLY accessible via their reverse proxy
    * NOT directly routable from the internet
    * Render sets first IP in X-Forwarded-For to real client
  - Development/testing: X-Forwarded-For is ignored (uses direct IP)
  - Other deployments: If your service is directly accessible (not behind
    a trusted proxy), set ENVIRONMENT=development to prevent header spoofing

Memory Management:
  - Expired buckets (inactive >10 min) are cleaned up every 5 minutes
  - Prevents unbounded memory growth from one-time visitors

Concurrency:
  - Thread-safe with RLock for concurrent request handling
"""
from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from typing import Callable

from fastapi import Request, Response, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import get_settings

logger = logging.getLogger(__name__)


class RateLimitExceeded(Exception):
    """Raised when a client exceeds the rate limit."""


class InMemoryRateLimiter:
    """
    Token bucket rate limiter with per-IP tracking.

    Each client IP gets a bucket that refills at a constant rate.
    Requests consume tokens; if no tokens remain, the request is denied.

    Thread-safe with RLock for concurrent request handling.
    Automatically cleans up expired buckets to prevent memory leaks.
    """

    def __init__(
        self,
        requests_per_minute: int,
        cleanup_interval_seconds: int = 300,  # 5 minutes
    ) -> None:
        self.requests_per_minute = requests_per_minute
        self.requests_per_second = requests_per_minute / 60.0
        self.cleanup_interval = cleanup_interval_seconds

        # Storage: {client_ip: (tokens: float, last_check: float)}
        self._buckets: dict[str, tuple[float, float]] = defaultdict(
            lambda: (float(requests_per_minute), time.monotonic())
        )
        
        # Thread safety for concurrent requests
        self._lock = threading.RLock()
        
        # Last cleanup timestamp
        self._last_cleanup = time.monotonic()

    def _refill_bucket(self, client_ip: str) -> None:
        """Refill the token bucket based on elapsed time."""
        tokens, last_check = self._buckets[client_ip]
        now = time.monotonic()
        elapsed = now - last_check

        # Add tokens based on time elapsed
        new_tokens = min(
            self.requests_per_minute,
            tokens + (elapsed * self.requests_per_second),
        )
        self._buckets[client_ip] = (new_tokens, now)

    def _cleanup_expired_buckets(self) -> None:
        """
        Remove buckets that have been inactive for over 10 minutes.
        
        This prevents unbounded memory growth from one-time visitors.
        Called periodically during check_rate_limit.
        """
        now = time.monotonic()
        
        # Only cleanup every cleanup_interval seconds
        if now - self._last_cleanup < self.cleanup_interval:
            return
            
        self._last_cleanup = now
        expiry_threshold = 600  # 10 minutes in seconds
        
        expired_ips = [
            ip for ip, (_, last_check) in self._buckets.items()
            if now - last_check > expiry_threshold
        ]
        
        for ip in expired_ips:
            del self._buckets[ip]
        
        if expired_ips:
            logger.info(
                "Cleaned up %d expired rate limit buckets",
                len(expired_ips),
            )

    def check_rate_limit(self, client_ip: str) -> bool:
        """
        Check if the client can make a request.

        Returns True if allowed, False if rate limit exceeded.
        Thread-safe with RLock.
        """
        with self._lock:
            # Periodic cleanup to prevent memory leaks
            self._cleanup_expired_buckets()
            
            self._refill_bucket(client_ip)

            tokens, last_check = self._buckets[client_ip]

            if tokens >= 1.0:
                # Consume one token
                self._buckets[client_ip] = (tokens - 1.0, last_check)
                return True

            # Rate limit exceeded
            logger.warning(
                "Rate limit exceeded for client_ip=%s (limit=%d/min)",
                client_ip, self.requests_per_minute,
            )
            return False

    def reset_client(self, client_ip: str) -> None:
        """Reset rate limit for a specific client (useful for testing)."""
        with self._lock:
            if client_ip in self._buckets:
                del self._buckets[client_ip]

    def get_bucket_count(self) -> int:
        """Return the number of tracked client IPs (for testing/monitoring)."""
        with self._lock:
            return len(self._buckets)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    FastAPI middleware that enforces per-IP rate limiting.

    Exempt paths:
      - /health (uptime monitors)
      - /docs, /redoc, /openapi.json (API documentation)

    Security:
      - Only trusts X-Forwarded-For in production environments
      - In development, uses direct connection IP to prevent spoofing
      - X-Forwarded-For must come from a trusted proxy (Render, Nginx)

    Configuration comes from Settings.rate_limit_per_minute.
    """

    # Paths that bypass rate limiting
    EXEMPT_PATHS = {"/health", "/docs", "/redoc", "/openapi.json"}

    def __init__(self, app, limiter: InMemoryRateLimiter) -> None:
        super().__init__(app)
        self.limiter = limiter
        self.settings = get_settings()

    async def dispatch(
        self, request: Request, call_next: Callable
    ) -> Response:
        # Skip rate limiting for exempt paths
        if request.url.path in self.EXEMPT_PATHS:
            return await call_next(request)

        # Extract client IP (security-aware)
        client_ip = self._get_client_ip(request)

        # Check rate limit
        if not self.limiter.check_rate_limit(client_ip):
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "detail": "Rate limit exceeded. Please try again later.",
                    "error_code": "RATE_LIMIT_EXCEEDED",
                },
                headers={
                    "Retry-After": "60",  # Suggest retry after 60 seconds
                },
            )

        return await call_next(request)

    def _get_client_ip(self, request: Request) -> str:
        """
        Extract client IP address from request.

        Security model for X-Forwarded-For:
          1. If behind Render proxy: Trust first IP in X-Forwarded-For
          2. If directly accessible: Use direct connection IP
          
        Render architecture:
          - All web services are behind Render's reverse proxy
          - Render sets X-Forwarded-For with real client IP as first entry
          - Services are NOT directly accessible (always via *.onrender.com)
          
        For production on Render: X-Forwarded-For is reliable
        For development/testing: Use direct IP to prevent spoofing
        
        Security considerations:
          - In production, we trust Render's infrastructure (services are not publicly routable)
          - In development, X-Forwarded-For is ignored to prevent test clients from bypassing limits
          - If deploying elsewhere (e.g., self-hosted with direct access), set ENVIRONMENT=development
        """
        # Only trust X-Forwarded-For in production (behind Render proxy)
        # Render guarantees all traffic goes through their reverse proxy
        if self.settings.is_production:
            forwarded = request.headers.get("X-Forwarded-For")
            if forwarded:
                # X-Forwarded-For format: "client, proxy1, proxy2"
                # Render sets the first (leftmost) IP to the real client
                return forwarded.split(",")[0].strip()

        # Fallback: direct connection IP (development, testing, or when header absent)
        if request.client:
            return request.client.host

        return "unknown"


def create_rate_limiter() -> InMemoryRateLimiter:
    """Factory function to create a rate limiter from app settings."""
    settings = get_settings()
    return InMemoryRateLimiter(settings.rate_limit_per_minute)
