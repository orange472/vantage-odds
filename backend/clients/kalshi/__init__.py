"""Kalshi API clients.

This package provides WebSocket and HTTP clients for interacting with the
Kalshi prediction market API.

Example:
    from clients.kalshi import KalshiWebSocketClient, KalshiHttpClient

    # WebSocket for real-time market data
    ws_client = KalshiWebSocketClient(callback=handle_update)
    await ws_client.connect()
    await ws_client.subscribe(["TICKER-A"])

    # HTTP for REST API calls
    http_client = KalshiHttpClient()
    markets = await http_client.get_markets()
"""

from .http_client import KalshiHttpClient
from .types import CircuitOpenError, RateLimitError
from .websocket_client import KalshiWebSocketClient

__all__ = [
    "KalshiWebSocketClient",
    "KalshiHttpClient",
    "CircuitOpenError",
    "RateLimitError",
]
