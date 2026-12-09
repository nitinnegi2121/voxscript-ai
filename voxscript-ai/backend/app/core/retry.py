"""
Asynchronous retry utility with exponential backoff for MongoDB operations.

This module provides a decorator for retrying async functions that interact
with MongoDB, handling transient connection failures gracefully while avoiding
unsafe retries of non-idempotent write operations.

Usage:
    @retry_async(max_attempts=3, initial_delay=1.0)
    async def fetch_user(user_id: str):
        # This will retry on transient MongoDB errors
        return await db.users.find_one({"_id": user_id})

Safety:
    - Read operations are safe to retry
    - Write operations (create, update, delete) should NOT be retried by default
      due to potential duplicates or ambiguous outcomes after timeouts
    - Index creation is safe to retry (idempotent operation)
"""
from __future__ import annotations

import asyncio
import functools
import logging
from typing import Any, Callable, TypeVar, cast

from pymongo.errors import (
    AutoReconnect,
    ConnectionFailure,
    ExecutionTimeout,
    NetworkTimeout,
    ServerSelectionTimeoutError,
)

logger = logging.getLogger(__name__)

# Type variable for decorated function return type
T = TypeVar("T")

# Default retry configuration
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_INITIAL_DELAY = 1.0  # seconds
DEFAULT_BACKOFF_MULTIPLIER = 2.0
DEFAULT_MAX_DELAY = 10.0  # cap delay at 10 seconds


def _is_retriable_error(exc: Exception) -> bool:
    """
    Determine if a MongoDB error is transient and safe to retry.

    Retriable errors:
        - ServerSelectionTimeoutError: Cannot reach MongoDB server
        - ConnectionFailure: Connection dropped
        - NetworkTimeout: Network issue during operation
        - AutoReconnect: Replica set failover in progress
        - ExecutionTimeout: Operation timeout (read operations only)

    Non-retriable errors (will propagate immediately):
        - DuplicateKeyError: Unique constraint violation
        - OperationFailure: Authentication or authorization error
        - InvalidOperation: Programming error
        - ConfigurationError: Bad MongoDB configuration
        - WriteError: Data validation failure
    """
    retriable_types = (
        ServerSelectionTimeoutError,
        ConnectionFailure,
        NetworkTimeout,
        AutoReconnect,
        ExecutionTimeout,
    )
    return isinstance(exc, retriable_types)


def retry_async(
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    initial_delay: float = DEFAULT_INITIAL_DELAY,
    backoff_multiplier: float = DEFAULT_BACKOFF_MULTIPLIER,
    max_delay: float = DEFAULT_MAX_DELAY,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """
    Decorator that retries an async function with exponential backoff.

    Only retries on transient MongoDB connection errors. Permanent errors
    (validation, duplicate key, auth) propagate immediately.

    Args:
        max_attempts: Maximum number of attempts (default: 3)
        initial_delay: Initial delay in seconds (default: 1.0)
        backoff_multiplier: Delay multiplier for each retry (default: 2.0)
        max_delay: Maximum delay between retries (default: 10.0)

    Example backoff sequence with defaults:
        Attempt 1: runs immediately
        Attempt 2: waits 1.0s before retry
        Attempt 3: waits 2.0s before retry
        Total: 3 attempts over ~3 seconds

    Usage:
        @retry_async(max_attempts=3, initial_delay=1.0)
        async def get_user(user_id: str):
            return await db.users.find_one({"_id": user_id})
    """
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(func)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            last_exception: Exception | None = None
            current_delay = initial_delay

            for attempt in range(1, max_attempts + 1):
                try:
                    return await func(*args, **kwargs)

                except asyncio.CancelledError:
                    # Task cancellation should propagate immediately without logging
                    raise

                except Exception as exc:
                    last_exception = exc

                    # Check if error is retriable
                    if not _is_retriable_error(exc):
                        logger.warning(
                            "Non-retriable error in %s: %s (not retrying)",
                            func.__name__,
                            exc.__class__.__name__,
                        )
                        raise

                    # Last attempt - don't wait, just raise
                    if attempt >= max_attempts:
                        logger.error(
                            "Max retry attempts (%d) exceeded for %s: %s",
                            max_attempts,
                            func.__name__,
                            exc.__class__.__name__,
                        )
                        raise

                    # Log retry attempt with delay
                    logger.warning(
                        "Retry attempt %d/%d for %s after %s (waiting %.2fs): %s",
                        attempt,
                        max_attempts,
                        func.__name__,
                        exc.__class__.__name__,
                        current_delay,
                        str(exc)[:100],  # Truncate long error messages
                    )

                    # Wait before retry with exponential backoff
                    await asyncio.sleep(current_delay)

                    # Calculate next delay (exponential backoff with cap)
                    current_delay = min(current_delay * backoff_multiplier, max_delay)

            # This should never be reached, but satisfies type checker
            if last_exception:
                raise last_exception
            raise RuntimeError(f"Retry logic failed unexpectedly for {func.__name__}")

        return wrapper
    return decorator
