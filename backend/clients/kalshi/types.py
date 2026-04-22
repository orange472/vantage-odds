"""Type definitions for Kalshi WebSocket messages."""

from typing import TypedDict


class SubscribedPayload(TypedDict, total=False):
    """Payload for subscription confirmation messages."""

    sid: int


class UnsubscribedPayload(TypedDict, total=False):
    """Payload for unsubscription confirmation messages."""

    sid: int


class ErrorPayload(TypedDict, total=False):
    """Payload for error messages."""

    code: int
    msg: str


class KalshiWSMessage(TypedDict, total=False):
    """Top-level shape for every message received from Kalshi WS."""

    type: str
    msg: SubscribedPayload | UnsubscribedPayload | ErrorPayload | dict
    sid: int


class CircuitOpenError(Exception):
    """Raised when the circuit breaker is open and blocking reconnection."""


class RateLimitError(Exception):
    """Raised when Kalshi returns 429."""

    def __init__(self, retry_after: float | None = None):
        super().__init__("Kalshi rate limit")
        self.retry_after = retry_after
