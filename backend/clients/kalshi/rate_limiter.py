"""Token bucket rate limiter for Kalshi API requests.

Shared by both WebSocket and HTTP clients to ensure consistent rate limiting
across all Kalshi API interactions.
"""

import asyncio
import time


class TokenBucket:
    """Token bucket rate limiter with burst capacity.

    Allows burst of requests (e.g., batch subscribe commands) while maintaining
    sustained rate compliance. Used by both WebSocket and HTTP clients.

    Example with rate=5.0, burst=5:
        - First 5 requests: immediate (burst capacity)
        - Subsequent requests: ~200ms apart (5/sec sustained)
        - After idle period: burst capacity refills
    """

    __slots__ = ("_rate", "_burst", "_tokens", "_last", "_lock")

    def __init__(self, rate: float, burst: int):
        """Initialize rate limiter.

        Args:
            rate: Tokens per second (sustained rate)
            burst: Maximum burst capacity (initial tokens)
        """
        self._rate = rate
        self._burst = float(burst)
        self._tokens = float(burst)
        self._last = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        """Acquire a token, waiting if necessary."""
        async with self._lock:
            now = time.monotonic()
            if self._last:
                # Refill tokens based on elapsed time
                self._tokens = min(
                    self._burst,
                    self._tokens + (now - self._last) * self._rate,
                )
            self._last = now

            if self._tokens >= 1.0:
                self._tokens -= 1.0
            else:
                # Wait for a token to become available
                wait = (1.0 - self._tokens) / self._rate
                await asyncio.sleep(wait)
                self._tokens = 0.0
                self._last = time.monotonic()
