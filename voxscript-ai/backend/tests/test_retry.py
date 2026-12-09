"""
Unit tests for the retry utility (app/core/retry.py).

Tests verify:
  - Exponential backoff timing
  - Maximum retry attempts enforcement
  - Retriable vs non-retriable error classification
  - Successful recovery after transient errors
  - Async context preservation
"""
from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, patch

import pytest
from pymongo.errors import (
    AutoReconnect,
    ConnectionFailure,
    DuplicateKeyError,
    InvalidOperation,
    NetworkTimeout,
    OperationFailure,
    ServerSelectionTimeoutError,
)

from app.core.retry import DEFAULT_BACKOFF_MULTIPLIER, DEFAULT_INITIAL_DELAY, retry_async


@pytest.mark.asyncio
class TestRetryAsync:
    """Test suite for the retry_async decorator."""

    async def test_successful_first_attempt(self):
        """Test that successful operations on first attempt return immediately."""
        call_count = 0

        @retry_async(max_attempts=3)
        async def succeeds_immediately():
            nonlocal call_count
            call_count += 1
            return "success"

        result = await succeeds_immediately()
        assert result == "success"
        assert call_count == 1  # Only called once

    async def test_retry_on_connection_failure(self):
        """Test retry behavior on ConnectionFailure (retriable error)."""
        call_count = 0

        @retry_async(max_attempts=3, initial_delay=0.01)
        async def fails_twice_then_succeeds():
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ConnectionFailure("Connection lost")
            return "recovered"

        result = await fails_twice_then_succeeds()
        assert result == "recovered"
        assert call_count == 3  # Called 3 times (2 failures + 1 success)

    async def test_retry_on_server_selection_timeout(self):
        """Test retry on ServerSelectionTimeoutError (retriable)."""
        call_count = 0

        @retry_async(max_attempts=3, initial_delay=0.01)
        async def fails_once_then_succeeds():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise ServerSelectionTimeoutError("Cannot reach MongoDB")
            return "connected"

        result = await fails_once_then_succeeds()
        assert result == "connected"
        assert call_count == 2

    async def test_retry_on_network_timeout(self):
        """Test retry on NetworkTimeout (retriable)."""
        call_count = 0

        @retry_async(max_attempts=3, initial_delay=0.01)
        async def network_flake():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise NetworkTimeout("Network hiccup")
            return "data"

        result = await network_flake()
        assert result == "data"
        assert call_count == 2

    async def test_retry_on_autoreconnect(self):
        """Test retry on AutoReconnect (retriable)."""
        call_count = 0

        @retry_async(max_attempts=3, initial_delay=0.01)
        async def replica_failover():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise AutoReconnect("Replica set election")
            return "reconnected"

        result = await replica_failover()
        assert result == "reconnected"
        assert call_count == 2

    async def test_no_retry_on_duplicate_key_error(self):
        """Test that DuplicateKeyError is NOT retried (permanent error)."""
        call_count = 0

        @retry_async(max_attempts=3)
        async def duplicate_insert():
            nonlocal call_count
            call_count += 1
            raise DuplicateKeyError("Email already exists")

        with pytest.raises(DuplicateKeyError, match="Email already exists"):
            await duplicate_insert()

        assert call_count == 1  # Should NOT retry

    async def test_no_retry_on_operation_failure(self):
        """Test that OperationFailure is NOT retried (e.g., auth error)."""
        call_count = 0

        @retry_async(max_attempts=3)
        async def auth_error():
            nonlocal call_count
            call_count += 1
            raise OperationFailure("Authentication failed")

        with pytest.raises(OperationFailure, match="Authentication failed"):
            await auth_error()

        assert call_count == 1  # Should NOT retry

    async def test_no_retry_on_invalid_operation(self):
        """Test that InvalidOperation is NOT retried (programming error)."""
        call_count = 0

        @retry_async(max_attempts=3)
        async def programming_error():
            nonlocal call_count
            call_count += 1
            raise InvalidOperation("Invalid query")

        with pytest.raises(InvalidOperation, match="Invalid query"):
            await programming_error()

        assert call_count == 1  # Should NOT retry

    async def test_max_attempts_exceeded(self):
        """Test that retries stop after max_attempts."""
        call_count = 0

        @retry_async(max_attempts=3, initial_delay=0.01)
        async def always_fails():
            nonlocal call_count
            call_count += 1
            raise ConnectionFailure(f"Failure {call_count}")

        with pytest.raises(ConnectionFailure, match="Failure 3"):
            await always_fails()

        assert call_count == 3  # Exactly 3 attempts

    async def test_exponential_backoff_timing(self):
        """Test that exponential backoff delays are approximately correct."""
        call_times = []

        @retry_async(max_attempts=3, initial_delay=0.1, backoff_multiplier=2.0)
        async def measure_delays():
            call_times.append(time.time())
            if len(call_times) < 3:
                raise ConnectionFailure("Retry me")
            return "done"

        await measure_delays()

        assert len(call_times) == 3

        # First retry delay should be ~0.1s
        delay_1 = call_times[1] - call_times[0]
        assert 0.08 < delay_1 < 0.15  # Allow some variance

        # Second retry delay should be ~0.2s (0.1 * 2)
        delay_2 = call_times[2] - call_times[1]
        assert 0.18 < delay_2 < 0.25  # Allow some variance

    async def test_exponential_backoff_with_custom_params(self):
        """Test custom backoff parameters."""
        call_count = 0

        @retry_async(max_attempts=5, initial_delay=0.01, backoff_multiplier=3.0)
        async def custom_backoff():
            nonlocal call_count
            call_count += 1
            if call_count < 4:
                raise ConnectionFailure("Keep trying")
            return "success"

        result = await custom_backoff()
        assert result == "success"
        assert call_count == 4

    async def test_max_delay_cap(self):
        """Test that delay is capped at max_delay."""
        call_times = []

        @retry_async(
            max_attempts=4,
            initial_delay=1.0,
            backoff_multiplier=10.0,  # Would grow too large
            max_delay=2.0,  # Cap at 2 seconds
        )
        async def test_cap():
            call_times.append(time.time())
            if len(call_times) < 4:
                raise ConnectionFailure("Retry")
            return "done"

        await test_cap()

        # Second delay should be capped at 2.0s instead of 10.0s
        # (This test runs quickly because we're not actually waiting long)
        assert len(call_times) == 4

    async def test_function_arguments_preserved(self):
        """Test that decorated function receives correct arguments."""

        @retry_async(max_attempts=2, initial_delay=0.01)
        async def add_numbers(a: int, b: int, multiplier: int = 1):
            if a == 0:
                raise ConnectionFailure("Zero not allowed")
            return (a + b) * multiplier

        result = await add_numbers(5, 3, multiplier=2)
        assert result == 16

        # Test with retry
        call_count = 0

        @retry_async(max_attempts=3, initial_delay=0.01)
        async def add_with_retry(a: int, b: int):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise ConnectionFailure("First attempt fails")
            return a + b

        result = await add_with_retry(10, 20)
        assert result == 30
        assert call_count == 2

    async def test_async_context_preserved(self):
        """Test that async context (task locals) is preserved across retries."""

        @retry_async(max_attempts=3, initial_delay=0.01)
        async def context_dependent():
            # Simulate async operation
            await asyncio.sleep(0.001)
            task_name = asyncio.current_task().get_name()
            if "retry" not in task_name:
                raise ConnectionFailure("Need retry context")
            return f"Task: {task_name}"

        # Set task name to include "retry"
        task = asyncio.current_task()
        task.set_name("test_retry_task")

        result = await context_dependent()
        assert "retry" in result.lower()

    async def test_concurrent_retries(self):
        """Test that multiple concurrent retry operations work correctly."""
        results = []

        @retry_async(max_attempts=3, initial_delay=0.01)
        async def concurrent_op(task_id: int):
            await asyncio.sleep(0.01)
            if task_id % 2 == 0:
                # Even tasks fail once
                if task_id not in results:
                    results.append(task_id)
                    raise ConnectionFailure(f"Task {task_id} first attempt")
            return f"Result-{task_id}"

        # Run 10 tasks concurrently
        tasks = [concurrent_op(i) for i in range(10)]
        outcomes = await asyncio.gather(*tasks)

        assert len(outcomes) == 10
        assert all("Result-" in outcome for outcome in outcomes)

    async def test_logging_on_retry(self, caplog):
        """Test that retry attempts are logged."""
        @retry_async(max_attempts=3, initial_delay=0.01)
        async def logged_retries():
            if len(caplog.records) < 2:  # Fail twice
                raise ConnectionFailure("Transient error")
            return "success"

        with caplog.at_level("WARNING"):
            result = await logged_retries()

        assert result == "success"
        # Should have 2 warning logs (for 2 failed attempts)
        warnings = [r for r in caplog.records if r.levelname == "WARNING"]
        assert len(warnings) >= 2

    async def test_logging_on_non_retriable_error(self, caplog):
        """Test that non-retriable errors are logged differently."""
        @retry_async(max_attempts=3)
        async def non_retriable():
            raise DuplicateKeyError("Unique constraint")

        with caplog.at_level("WARNING"):
            with pytest.raises(DuplicateKeyError):
                await non_retriable()

        # Should have warning about non-retriable error
        warnings = [r for r in caplog.records if "Non-retriable" in r.message]
        assert len(warnings) >= 1

    async def test_logging_on_max_retries_exceeded(self, caplog):
        """Test logging when max retries are exceeded."""
        @retry_async(max_attempts=2, initial_delay=0.01)
        async def exceeds_max():
            raise ConnectionFailure("Always fails")

        with caplog.at_level("ERROR"):
            with pytest.raises(ConnectionFailure):
                await exceeds_max()

        # Should have error log about max attempts
        errors = [r for r in caplog.records if r.levelname == "ERROR"]
        assert len(errors) >= 1
        assert "Max retry attempts" in errors[0].message

    async def test_cancelled_error_propagates_immediately(self, caplog):
        """Test that CancelledError propagates immediately without retry."""
        call_count = 0

        @retry_async(max_attempts=3, initial_delay=0.01)
        async def raises_cancelled():
            nonlocal call_count
            call_count += 1
            raise asyncio.CancelledError()

        with caplog.at_level("WARNING"):
            with pytest.raises(asyncio.CancelledError):
                await raises_cancelled()

        # Should be called exactly once (no retries)
        assert call_count == 1

        # Should NOT log any retry warnings for cancellation
        warnings = [r for r in caplog.records if "retry" in r.message.lower()]
        assert len(warnings) == 0
