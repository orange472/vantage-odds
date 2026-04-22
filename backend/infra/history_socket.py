"""History WebSocket manager for live tick streaming.

Unlike the main SocketManager (conflating buffer), this uses a bounded queue
per connection because every tick is important for charting — we can't skip.

Architecture:
    HistoryConnection — Per-client state with asyncio.Queue and sender task.
    HistorySocketManager — Per-market_key subscriptions, non-blocking broadcast.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

import orjson
from fastapi import WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ValidationError

from config import (
    HISTORY_BATCH_SIZE,
    HISTORY_MAX_WINDOW,
    HISTORY_QUEUE_SIZE,
    HISTORY_SNAPSHOT_ENABLED,
    HISTORY_SNAPSHOT_LOOKBACK,
    HISTORY_WS_MAX_MARKETS,
)
from utils.logger import get_logger

if TYPE_CHECKING:
    from services.market.odds_history import OddsHistory

logger = get_logger("HistorySocket")


# =============================================================================
# Pydantic Models (moved from main.py for encapsulation)
# =============================================================================


class HistorySubscribeMessage(BaseModel):
    """Subscribe to live tick updates for specific markets."""

    action: Literal["subscribe"]
    market_keys: list[str]


class HistoryUnsubscribeMessage(BaseModel):
    """Unsubscribe from live tick updates."""

    action: Literal["unsubscribe"]
    market_keys: list[str]


class HistorySnapshotMessage(BaseModel):
    """Request historical tick snapshot."""

    action: Literal["snapshot"]
    market_keys: list[str]
    from_ts: float | None = None  # Default: now - HISTORY_SNAPSHOT_LOOKBACK
    to_ts: float | None = None  # Default: now


# =============================================================================
# Connection and Manager
# =============================================================================


@dataclass(eq=False)
class HistoryConnection:
    """Per-client state with bounded queue and sender task.

    ``eq=False`` makes instances hashable by identity for ``set[HistoryConnection]``.

    Unlike main Connection (conflating), this queues all ticks because
    each tick matters for chart rendering.
    """

    ws: WebSocket
    market_keys: set[str] = field(default_factory=set)
    _queue: asyncio.Queue[str] = field(
        default_factory=lambda: asyncio.Queue(HISTORY_QUEUE_SIZE)
    )
    _closed: bool = field(default=False)
    _sender_task: asyncio.Task[None] | None = field(
        default=None, init=False, repr=False
    )
    _snapshot_in_progress: bool = field(default=False, init=False)
    _dropped_count: int = field(default=0, init=False)
    _send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def start(self) -> None:
        """Launch the sender task. Call once after construction."""
        self._sender_task = asyncio.create_task(self._sender_loop())

    async def _sender_loop(self) -> None:
        """Drain queue and send over WebSocket."""
        try:
            while not self._closed:
                msg = await self._queue.get()
                if self._closed:
                    return
                async with self._send_lock:
                    await self.ws.send_text(msg)
        except (WebSocketDisconnect, RuntimeError, ConnectionError):
            pass
        except Exception as e:
            logger.error(f"History sender error: {e}")

    def enqueue(self, msg: str) -> bool:
        """Non-blocking enqueue. Returns False if queue full (tick dropped)."""
        try:
            self._queue.put_nowait(msg)
            return True
        except asyncio.QueueFull:
            self._dropped_count += 1
            return False

    async def send_direct(self, msg: str) -> None:
        """Send directly, bypassing queue. Use for snapshots."""
        async with self._send_lock:
            await self.ws.send_text(msg)

    @property
    def dropped_count(self) -> int:
        """Total ticks dropped due to queue overflow."""
        return self._dropped_count

    async def close(self) -> None:
        """Signal shutdown, await sender task, close WebSocket."""
        self._closed = True

        # Wake up sender if blocked on empty queue
        try:
            self._queue.put_nowait("")
        except asyncio.QueueFull:
            pass

        if self._sender_task is not None:
            try:
                await asyncio.wait_for(self._sender_task, timeout=5.0)
            except asyncio.TimeoutError:
                self._sender_task.cancel()
                await asyncio.gather(self._sender_task, return_exceptions=True)

        try:
            await self.ws.close(code=1000)
        except Exception:
            pass


@dataclass
class HistorySocketManager:
    """Per-market_key WebSocket subscription manager.

    Thread safety: all mutations are synchronous (no await between dict ops),
    so the event loop guarantees atomicity. ``broadcast_tick`` is sync and
    non-blocking (queue put per subscriber).
    """

    _subscriptions: dict[str, set[HistoryConnection]] = field(default_factory=dict)
    _connections: set[HistoryConnection] = field(default_factory=set)

    def register(self, ws: WebSocket) -> HistoryConnection:
        """Create and register a new connection."""
        conn = HistoryConnection(ws=ws)
        conn.start()
        self._connections.add(conn)
        logger.info(f"History client registered. Total: {len(self._connections)}")
        return conn

    def subscribe(self, conn: HistoryConnection, keys: list[str]) -> list[str]:
        """Subscribe connection to market keys.

        Returns list of actually subscribed keys (respects max limit).
        """
        # Respect per-connection limit
        available = HISTORY_WS_MAX_MARKETS - len(conn.market_keys)
        keys_to_add = keys[:available]

        for key in keys_to_add:
            if key not in self._subscriptions:
                self._subscriptions[key] = set()
            self._subscriptions[key].add(conn)
            conn.market_keys.add(key)

        if keys_to_add:
            logger.debug(f"History client subscribed to {len(keys_to_add)} markets")

        return keys_to_add

    def unsubscribe(self, conn: HistoryConnection, keys: list[str]) -> None:
        """Unsubscribe connection from market keys."""
        for key in keys:
            conn.market_keys.discard(key)
            if key not in self._subscriptions:
                continue
            self._subscriptions[key].discard(conn)
            # Clean up empty sets
            if not self._subscriptions[key]:
                del self._subscriptions[key]

        if keys:
            logger.debug(f"History client unsubscribed from {len(keys)} markets")

    def broadcast_tick(
        self, market_key: str, book: str, side: int, odds: float, ts: float
    ) -> int:
        """Broadcast a tick to all subscribers of this market.

        Called from event loop via call_soon_threadsafe. Non-blocking.

        Returns:
            Number of connections that received the tick.
        """
        subscribers = self._subscriptions.get(market_key)
        if not subscribers:
            return 0

        msg = orjson.dumps(
            {
                "type": "tick",
                "market_key": market_key,
                "ts": ts,
                "book": book,
                "side": side,
                "odds": odds,
            }
        ).decode()

        sent = 0
        dropped = 0
        for conn in subscribers:
            if conn.enqueue(msg):
                sent += 1
            else:
                dropped += 1

        if dropped > 0:
            logger.warning(f"Dropped {dropped} ticks for {market_key} (queue full)")

        return sent

    async def disconnect(self, conn: HistoryConnection) -> None:
        """Remove connection from all subscriptions and close it."""
        # Remove from all market subscriptions
        for key in list(conn.market_keys):
            if key not in self._subscriptions:
                continue
            self._subscriptions[key].discard(conn)
            if not self._subscriptions[key]:
                del self._subscriptions[key]

        self._connections.discard(conn)
        await conn.close()

        total = len(self._connections)
        dropped = conn.dropped_count
        if dropped > 0:
            logger.warning(
                f"History client disconnected (dropped {dropped} ticks). Total: {total}"
            )
        else:
            logger.info(f"History client disconnected. Total: {total}")

    @property
    def client_count(self) -> int:
        """Number of connected clients."""
        return len(self._connections)

    @property
    def subscription_count(self) -> int:
        """Number of unique market subscriptions."""
        return len(self._subscriptions)

    # -------------------------------------------------------------------------
    # Message Handling (Fat Service pattern)
    # -------------------------------------------------------------------------

    async def handle_connection(
        self,
        conn: HistoryConnection,
        odds_store: OddsHistory | None,
    ) -> None:
        """Handle all messages for a connection. Raises WebSocketDisconnect on close.

        This is the main message loop, moved from the endpoint for testability
        and to follow the Fat Service / Thin Controller pattern.
        """
        while True:
            raw = await conn.ws.receive_json()
            action = raw.get("action")

            if action == "subscribe":
                await self._handle_subscribe(conn, raw)
            elif action == "unsubscribe":
                await self._handle_unsubscribe(conn, raw)
            elif action == "snapshot":
                await self._handle_snapshot(conn, raw, odds_store)
            else:
                await self._send_error(
                    conn, "UNKNOWN_ACTION", f"Unknown action: {action}"
                )

    async def _handle_subscribe(self, conn: HistoryConnection, raw: Any) -> None:
        """Handle subscribe action."""
        try:
            msg = HistorySubscribeMessage.model_validate(raw)
        except ValidationError as e:
            await self._send_error(conn, "INVALID_MESSAGE", str(e))
            return

        subscribed = self.subscribe(conn, msg.market_keys)
        response = {
            "type": "subscribed",
            "market_keys": subscribed,
            "total": len(conn.market_keys),
            "max": HISTORY_WS_MAX_MARKETS,
        }
        await conn.send_direct(orjson.dumps(response).decode())

    async def _handle_unsubscribe(self, conn: HistoryConnection, raw: Any) -> None:
        """Handle unsubscribe action."""
        try:
            msg = HistoryUnsubscribeMessage.model_validate(raw)
        except ValidationError as e:
            await self._send_error(conn, "INVALID_MESSAGE", str(e))
            return

        self.unsubscribe(conn, msg.market_keys)
        response = {
            "type": "unsubscribed",
            "market_keys": msg.market_keys,
            "total": len(conn.market_keys),
        }
        await conn.send_direct(orjson.dumps(response).decode())

    async def _handle_snapshot(
        self,
        conn: HistoryConnection,
        raw: Any,
        odds_store: OddsHistory | None,
    ) -> None:
        """Handle snapshot action."""
        try:
            msg = HistorySnapshotMessage.model_validate(raw)
        except ValidationError as e:
            await self._send_error(conn, "INVALID_MESSAGE", str(e))
            return

        # Check service availability before anything else
        if not odds_store:
            await self._send_error(
                conn,
                "SERVICE_UNAVAILABLE",
                "History service is not available",
            )
            return

        # Circuit breaker: return empty snapshot when DB is overloaded
        if not HISTORY_SNAPSHOT_ENABLED:
            sync_ts = time.time()
            start_msg = {"type": "snapshot_start", "sync_ts": sync_ts}
            await conn.send_direct(orjson.dumps(start_msg).decode())
            end_msg = {"type": "snapshot_end", "total_ticks": 0, "batches": 0}
            await conn.send_direct(orjson.dumps(end_msg).decode())
            return

        # Validate time window
        now = time.time()
        to_ts = msg.to_ts if msg.to_ts is not None else now
        from_ts = (
            msg.from_ts
            if msg.from_ts is not None
            else to_ts - HISTORY_SNAPSHOT_LOOKBACK
        )

        if to_ts - from_ts > HISTORY_MAX_WINDOW:
            max_h = HISTORY_MAX_WINDOW // 3600
            await self._send_error(
                conn,
                "WINDOW_TOO_LARGE",
                f"Max window is {max_h}h ({HISTORY_MAX_WINDOW}s)",
            )
            return

        # Prevent concurrent snapshots
        if conn._snapshot_in_progress:
            await self._send_error(
                conn, "SNAPSHOT_IN_PROGRESS", "Wait for current snapshot to complete"
            )
            return

        conn._snapshot_in_progress = True
        try:
            await self._send_snapshot(conn, odds_store, msg.market_keys, from_ts, to_ts)
        finally:
            conn._snapshot_in_progress = False

    async def _send_snapshot(
        self,
        conn: HistoryConnection,
        odds_store: OddsHistory,
        market_keys: list[str],
        from_ts: float,
        to_ts: float,
    ) -> None:
        """Stream historical ticks to client in batches.

        Sends: snapshot_start → snapshot_batch(es) → snapshot_end
        """
        sync_ts = time.time()
        start_msg = orjson.dumps(
            {"type": "snapshot_start", "sync_ts": sync_ts}
        ).decode()
        await conn.send_direct(start_msg)

        # Service handles DB + in-memory merge, deduplication, sorting
        ticks = await odds_store.get_snapshot(market_keys, from_ts, to_ts)

        # Stream in batches
        total = len(ticks)
        batch_index = 0
        for i in range(0, total, HISTORY_BATCH_SIZE):
            batch = ticks[i : i + HISTORY_BATCH_SIZE]
            batch_data = {
                "type": "snapshot_batch",
                "ticks": batch,
                "batch_index": batch_index,
            }
            await conn.send_direct(orjson.dumps(batch_data).decode())
            batch_index += 1

        end_data = {
            "type": "snapshot_end",
            "total_ticks": total,
            "batches": batch_index,
        }
        await conn.send_direct(orjson.dumps(end_data).decode())

    @staticmethod
    async def _send_error(conn: HistoryConnection, code: str, message: str) -> None:
        """Send error response to client."""
        error_data = {"type": "error", "code": code, "message": message}
        await conn.send_direct(orjson.dumps(error_data).decode())


# Global singleton
history_socket_manager = HistorySocketManager()
