"""Per-connection state for Kalshi WebSocket pool."""

import asyncio
from dataclasses import dataclass, field

from websockets.asyncio.client import ClientConnection

from config import KALSHI_MAX_SUBS_PER_CONN


@dataclass
class KalshiConnection:
    """Per-connection state for Kalshi WebSocket pool.

    Each connection maintains its own subscription state (tickers, SID)
    but shares the rate limiter and callback queue with the pool manager.
    """

    conn_id: int
    ws: ClientConnection | None = None
    running: bool = False
    connected_event: asyncio.Event = field(default_factory=asyncio.Event)

    # Subscription state (per-connection)
    subscribed_tickers: set[str] = field(default_factory=set)
    pending_tickers: set[str] = field(default_factory=set)
    ticker_sid: int | None = None
    next_id: int = 1

    @property
    def capacity(self) -> int:
        """Remaining subscription capacity on this connection."""
        return (
            KALSHI_MAX_SUBS_PER_CONN
            - len(self.subscribed_tickers)
            - len(self.pending_tickers)
        )

    @property
    def is_connected(self) -> bool:
        """True if connection is established."""
        return self.connected_event.is_set()

    def get_next_id(self) -> int:
        """Get next request ID for this connection."""
        rid = self.next_id
        self.next_id += 1
        return rid
