"""WebSocket client for Kalshi real-time market data with connection pooling.

Features:
    - Connection pool for scaling beyond single-connection subscription limits
    - Automatic reconnection with exponential backoff + circuit breaker
    - Configurable rate limiting (shared across connections)
    - Bounded callback queue with backpressure

Example:
    async def handle_update(data):
        print(f"Ticker update: {data}")

    client = KalshiWebSocketClient(callback=handle_update)
    await client.connect()
    await client.subscribe(["TICKER-A", "TICKER-B"])
"""

import asyncio
import json
from collections.abc import Callable
from typing import Any

import websockets

from config import (
    KALSHI_CALLBACK_QUEUE_SIZE,
    KALSHI_CALLBACK_WORKERS,
    KALSHI_MAX_CONNECTIONS,
)
from utils.logger import get_logger

from .auth import KalshiAuth
from .callback_queue import CallbackQueue
from .circuit_breaker import CircuitBreaker
from .connection import KalshiConnection
from .rate_limiter import TokenBucket
from .types import (
    CircuitOpenError,
    ErrorPayload,
    KalshiWSMessage,
    SubscribedPayload,
    UnsubscribedPayload,
)

logger = get_logger("KalshiWS")


class KalshiWebSocketClient:
    """WebSocket client with connection pooling for Kalshi real-time market updates.

    Manages a pool of WebSocket connections, routing subscriptions to connections
    with available capacity. Kalshi connections empirically crash at ~5000
    subscriptions, so we cap each at KALSHI_MAX_SUBS_PER_CONN (4500).

    The rate limiter is shared across all connections (Kalshi limit is per API key,
    not per connection). The callback queue is also shared.
    """

    WS_URL = "wss://api.elections.kalshi.com/trade-api/ws/v2"
    PING_INTERVAL = 30
    PING_TIMEOUT = 10

    def __init__(
        self, callback: Callable[[dict], Any] | None = None, rate_limit: int = 5
    ):
        # Composed components
        self._auth = KalshiAuth()
        self._circuit = CircuitBreaker()
        self._queue = CallbackQueue(
            callback, KALSHI_CALLBACK_QUEUE_SIZE, KALSHI_CALLBACK_WORKERS
        )
        self._limiter = TokenBucket(rate=float(rate_limit), burst=rate_limit)

        # Pool state
        self.running = False
        self._connections: list[KalshiConnection] = []
        self._conn_tasks: list[asyncio.Task] = []

    @property
    def callback(self) -> Callable[[dict], Any] | None:
        """Current callback function."""
        return self._queue.callback

    @callback.setter
    def callback(self, value: Callable[[dict], Any] | None) -> None:
        """Set callback function."""
        self._queue.callback = value

    @property
    def COOLDOWN_SECONDS(self) -> float:
        """Circuit breaker cooldown period (seconds)."""
        return self._circuit.cooldown_seconds

    # ── Connection Pool Management ─────────────────────────────────────

    async def connect(self, callback: Callable[[dict], Any] | None = None) -> None:
        """Start the connection pool manager.

        Creates initial connection and starts callback workers.
        Additional connections are created on-demand when subscription
        capacity is exhausted.
        """
        if callback is not None:
            self._queue.callback = callback

        self.running = True
        await self._queue.start()

        # Create initial connection
        await self._create_connection()

        # Wait for all connection tasks
        if self._conn_tasks:
            await asyncio.gather(*self._conn_tasks, return_exceptions=True)

    async def _create_connection(self) -> KalshiConnection:
        """Create and start a new connection in the pool."""
        conn = KalshiConnection(conn_id=len(self._connections))
        self._connections.append(conn)

        task = asyncio.create_task(
            self._run_connection(conn), name=f"kalshi_conn_{conn.conn_id}"
        )
        self._conn_tasks.append(task)

        logger.info(
            f"Created conn {conn.conn_id} (pool size: {len(self._connections)})"
        )
        return conn

    async def _run_connection(self, conn: KalshiConnection) -> None:
        """Run a single connection with retry logic."""
        while self.running:
            try:
                self._circuit.check()
                headers = self._auth.build_ws_headers()
                if not headers:
                    return

                conn.running = True
                logger.info(f"Conn {conn.conn_id}: Connecting to {self.WS_URL}")

                async with websockets.connect(
                    self.WS_URL,
                    additional_headers=headers,
                    ping_interval=self.PING_INTERVAL,
                    ping_timeout=self.PING_TIMEOUT,
                ) as ws:
                    conn.ws = ws
                    self._circuit.reset()
                    conn.connected_event.set()

                    if conn.subscribed_tickers or conn.pending_tickers:
                        await self._resubscribe_conn(conn)

                    await self._listen_conn(conn)

            except CircuitOpenError:
                break
            except websockets.ConnectionClosed as e:
                logger.warning(f"Conn {conn.conn_id}: Connection closed: {e}")
                self._circuit.trip(e)
            except Exception as e:
                logger.error(f"Conn {conn.conn_id}: Error: {e}")
                self._circuit.trip(e)
            finally:
                conn.connected_event.clear()
                conn.ws = None

            if not self.running:
                break

            # Exponential backoff
            backoff = min(2**self._circuit.consecutive_failures, 64)
            logger.info(f"Conn {conn.conn_id}: Reconnecting in {backoff}s")
            await asyncio.sleep(backoff)

    async def _listen_conn(self, conn: KalshiConnection) -> None:
        """Listen loop for a single connection."""
        logger.info(f"Conn {conn.conn_id}: Starting listen loop")
        while conn.running and conn.ws:
            try:
                raw = await conn.ws.recv()
                data: KalshiWSMessage = json.loads(raw)
                msg_type = data.get("type", "")

                if msg_type == "subscribed":
                    self._handle_subscribed(conn, data)
                elif msg_type == "unsubscribed":
                    self._handle_unsubscribed(conn, data)
                elif msg_type == "error":
                    self._handle_error(data)

                if self._queue.callback:
                    self._queue.enqueue(data)  # type: ignore

            except websockets.ConnectionClosed:
                logger.warning(f"Conn {conn.conn_id}: WS closed during listen")
                raise
            except Exception as e:
                logger.error(f"Conn {conn.conn_id}: Error processing message: {e}")

    async def _resubscribe_conn(self, conn: KalshiConnection) -> None:
        """Resubscribe this connection's tickers after reconnect."""
        tickers = list(conn.subscribed_tickers | conn.pending_tickers)
        conn.ticker_sid = None
        conn.subscribed_tickers.clear()
        conn.pending_tickers.clear()
        if not tickers:
            return
        logger.info(f"Conn {conn.conn_id}: Resubscribing to {len(tickers)} tickers")
        await self._subscribe_on_conn(conn, tickers)

    async def close(self) -> None:
        """Close all connections and stop callback workers."""
        logger.info("Closing Kalshi WebSocket pool")
        self.running = False

        for conn in self._connections:
            conn.running = False
            conn.connected_event.clear()
            if not conn.ws:
                continue
            try:
                await conn.ws.close()
            except Exception:
                pass

        for task in self._conn_tasks:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        self._conn_tasks.clear()
        self._connections.clear()
        await self._queue.stop()

    @property
    def is_connected(self) -> bool:
        """True if at least one connection is active."""
        return any(conn.is_connected for conn in self._connections)

    async def wait_until_connected(self, timeout: float | None = None) -> bool:
        """Wait until at least one connection is established."""
        if self.is_connected:
            return True
        if not self._connections:
            return False

        try:
            events = [conn.connected_event.wait() for conn in self._connections]
            done, _ = await asyncio.wait(
                [asyncio.create_task(e) for e in events],
                timeout=timeout,
                return_when=asyncio.FIRST_COMPLETED,
            )
            return len(done) > 0
        except asyncio.TimeoutError:
            return False

    # ── Message Handling ──────────────────────────────────────────────

    def _handle_error(self, data: KalshiWSMessage) -> None:
        payload: ErrorPayload = data.get("msg", {})  # type: ignore
        code = payload.get("code", "unknown")
        if code == 7:
            return logger.debug("Kalshi WS: SID already gone (code 7)")
        logger.error(f"Kalshi WS Error [{code}]: {payload.get('msg', '')} | {data}")

    def _handle_subscribed(self, conn: KalshiConnection, data: KalshiWSMessage) -> None:
        payload: SubscribedPayload = data.get("msg", {})  # type: ignore
        sid = payload.get("sid")
        if sid is None:
            return
        conn.ticker_sid = sid
        if not conn.pending_tickers:
            return
        n = len(conn.pending_tickers)
        conn.subscribed_tickers.update(conn.pending_tickers)
        conn.pending_tickers.clear()
        logger.info(f"Conn {conn.conn_id}: Subscribed SID {sid}, {n} tickers")

    def _handle_unsubscribed(
        self, conn: KalshiConnection, data: KalshiWSMessage
    ) -> None:
        payload: UnsubscribedPayload = data.get("msg", {})  # type: ignore
        sid = payload.get("sid")
        if not sid:
            return
        if sid == conn.ticker_sid:
            conn.ticker_sid = None
        logger.debug(f"Conn {conn.conn_id}: Unsubscribed SID {sid}")

    # ── Subscriptions ─────────────────────────────────────────────────

    def _find_conn_with_capacity(self) -> KalshiConnection | None:
        """Find a connected connection with remaining capacity."""
        best_conn = None
        best_cap = 0
        for conn in self._connections:
            if conn.is_connected and conn.capacity > best_cap:
                best_conn = conn
                best_cap = conn.capacity
        return best_conn if best_cap > 0 else None

    async def _send_command(self, conn: KalshiConnection, msg: dict) -> bool:
        """Rate-limit, then send a JSON command on a specific connection."""
        await self._limiter.acquire()
        if not conn.ws:
            logger.error(f"Conn {conn.conn_id}: Cannot send: disconnected.")
            return False
        try:
            await conn.ws.send(json.dumps(msg))
            return True
        except Exception as e:
            logger.error(f"Conn {conn.conn_id}: Send failed: {e}")
            return False

    async def subscribe(self, tickers: list[str]) -> None:
        """Subscribe to tickers, routing across connection pool."""
        all_subscribed: set[str] = set()
        all_pending: set[str] = set()
        for conn in self._connections:
            all_subscribed.update(conn.subscribed_tickers)
            all_pending.update(conn.pending_tickers)

        new_tickers = set(tickers) - all_subscribed - all_pending
        if not new_tickers:
            return

        confirmed = len(all_subscribed)
        logger.info(
            f"Subscribing to {len(new_tickers)} new tickers ({confirmed} total)"
        )
        remaining = list(new_tickers)

        while remaining:
            conn = self._find_conn_with_capacity()
            if conn is None and len(self._connections) >= KALSHI_MAX_CONNECTIONS:
                logger.warning(
                    f"Pool at max ({KALSHI_MAX_CONNECTIONS}), "
                    f"{len(remaining)} tickers unsubscribed"
                )
                break
            if conn is None:
                conn = await self._create_connection()
                await conn.connected_event.wait()
            batch_size = min(len(remaining), conn.capacity)
            batch = remaining[:batch_size]
            remaining = remaining[batch_size:]
            await self._subscribe_on_conn(conn, batch)

    async def _subscribe_on_conn(
        self, conn: KalshiConnection, tickers: list[str]
    ) -> bool:
        """Subscribe to tickers on a specific connection."""
        if not tickers:
            return True
        conn.pending_tickers.update(tickers)

        # Add to existing subscription
        if conn.ticker_sid:
            params = {
                "sids": [conn.ticker_sid],
                "action": "add_markets",
                "market_tickers": tickers,
            }
            msg = {
                "id": conn.get_next_id(),
                "cmd": "update_subscription",
                "params": params,
            }
            if not await self._send_command(conn, msg):
                conn.pending_tickers -= set(tickers)
                return False
            conn.pending_tickers -= set(tickers)
            conn.subscribed_tickers.update(tickers)
            logger.info(
                f"Conn {conn.conn_id}: Added {len(tickers)} to SID {conn.ticker_sid}"
            )
            return True

        # Create new subscription
        msg = {
            "id": conn.get_next_id(),
            "cmd": "subscribe",
            "params": {"channels": ["ticker"], "market_tickers": tickers},
        }
        if not await self._send_command(conn, msg):
            conn.pending_tickers -= set(tickers)
            return False
        logger.info(
            f"Conn {conn.conn_id}: Created subscription for {len(tickers)} tickers"
        )
        return True

    async def unsubscribe(self, tickers: list[str]) -> None:
        """Unsubscribe tickers, broadcasting to all connections."""
        ticker_set = set(tickers)

        for conn in self._connections:
            conn.pending_tickers -= ticker_set
            to_remove = ticker_set & conn.subscribed_tickers
            if not to_remove:
                continue

            conn.subscribed_tickers -= to_remove
            if not (conn.ws and conn.ticker_sid):
                continue

            params = {
                "sids": [conn.ticker_sid],
                "action": "delete_markets",
                "market_tickers": list(to_remove),
            }
            msg = {
                "id": conn.get_next_id(),
                "cmd": "update_subscription",
                "params": params,
            }
            if await self._send_command(conn, msg):
                n, sid = len(to_remove), conn.ticker_sid
                logger.info(f"Conn {conn.conn_id}: Removed {n} from SID {sid}")

    # ── Metrics ──────────────────────────────────────────────────────

    def get_stats(self) -> dict:
        """Aggregate stats across connection pool."""
        total_subscribed = sum(len(c.subscribed_tickers) for c in self._connections)
        total_pending = sum(len(c.pending_tickers) for c in self._connections)

        return {
            "connections": len(self._connections),
            "active_connections": sum(1 for c in self._connections if c.is_connected),
            "total_subscribed_tickers": total_subscribed,
            "total_pending_tickers": total_pending,
            "per_connection": [
                {
                    "conn_id": c.conn_id,
                    "connected": c.is_connected,
                    "subscribed": len(c.subscribed_tickers),
                    "pending": len(c.pending_tickers),
                    "capacity": c.capacity,
                    "sid": c.ticker_sid,
                }
                for c in self._connections
            ],
            "callback_queue_size": self._queue.queue_size,
            "dropped_messages": self._queue.dropped_messages,
            "circuit_open": self._circuit.is_open,
            "consecutive_failures": self._circuit.consecutive_failures,
        }
