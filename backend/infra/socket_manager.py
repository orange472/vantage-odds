"""WebSocket manager with per-connection conflating buffer."""

from __future__ import annotations

import asyncio
import os
import time as _time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import orjson
from fastapi import WebSocket, WebSocketDisconnect
from orjson import OPT_SERIALIZE_NUMPY

from utils.logger import get_logger

if TYPE_CHECKING:
    from services.market.market_state import MarketState

logger = get_logger("SocketManager")

MAX_CONNECTIONS_PER_IP = int(os.getenv("MAX_CONNECTIONS_PER_IP", "10"))
MAX_TOTAL_CONNECTIONS = int(os.getenv("MAX_TOTAL_CONNECTIONS", "5000"))


# ── Connection ─────────────────────────────────────────────────


@dataclass(eq=False)
class Connection:
    """Per-client actor with conflating buffer and sender task.

    ``eq=False`` keeps identity-based hashing for use in sets.
    """

    ws: WebSocket
    _updates: dict[str, tuple[str, str | None]] = field(default_factory=dict)
    _snapshot: str | None = field(default=None)
    _notify: asyncio.Event = field(default_factory=asyncio.Event)
    _closed: bool = field(default=False)
    _sender_task: asyncio.Task[None] | None = field(
        default=None, init=False, repr=False
    )
    _topics: set[str] = field(default_factory=set, init=False)
    _market_filter: set[str] | None = field(default=None, init=False)
    _include_books_filter: set[str] | None = field(default=None, init=False)
    _must_have_books_filter: set[str] | None = field(default=None, init=False)
    _min_ev: float | None = field(default=None, init=False)
    _max_stale_newest: float | None = field(default=None, init=False)
    _max_stale_oldest: float | None = field(default=None, init=False)
    _sent_keys: set[str] = field(default_factory=set, init=False)
    _only_live: bool = field(default=False, init=False)

    # ── Filter setters ─────────────────────────────────────

    def set_market_filter(self, market_types: set[str] | None) -> None:
        self._market_filter = market_types

    def set_include_books_filter(self, books: set[str] | None) -> None:
        self._include_books_filter = books

    def set_must_have_books_filter(self, books: set[str] | None) -> None:
        self._must_have_books_filter = books

    def set_ev_filter(self, min_ev: float | None) -> None:
        self._min_ev = min_ev

    def set_freshness_filter(
        self, max_stale_newest: float | None, max_stale_oldest: float | None
    ) -> None:
        self._max_stale_newest = max_stale_newest
        self._max_stale_oldest = max_stale_oldest

    def set_live_filter(self, only_live: bool) -> None:
        self._only_live = only_live

    # ── Filter checks ──────────────────────────────────────

    def accepts_market_type(self, market_type: str) -> bool:
        return self._market_filter is None or market_type in self._market_filter

    def accepts_freshness(
        self, freshest_ts: float, oldest_ts: float, now: float
    ) -> bool:
        if (
            self._max_stale_newest is not None
            and now - freshest_ts > self._max_stale_newest
        ):
            return False
        if (
            self._max_stale_oldest is not None
            and oldest_ts > 0
            and now - oldest_ts > self._max_stale_oldest
        ):
            return False
        return True

    def accepts_include_books(self, book_idx: dict[str, int]) -> bool:
        f = self._include_books_filter
        if f is None:
            return True
        return not f.isdisjoint(book_idx)

    def accepts_must_have_books(self, book_idx: dict[str, int]) -> bool:
        f = self._must_have_books_filter
        if f is None:
            return True
        return f.issubset(book_idx)

    def accepts_ev_bound(
        self,
        max_ev_0: float | None,
        max_ev_1: float | None,
    ) -> bool:
        ev = self._min_ev
        if ev is None:
            return True
        return (max_ev_0 is not None and max_ev_0 >= ev) or (
            max_ev_1 is not None and max_ev_1 >= ev
        )

    # ── Sender lifecycle ───────────────────────────────────

    def start(self) -> None:
        """Launch the sender task. Call once after construction."""
        self._sender_task = asyncio.create_task(self._sender_loop())

    async def _sender_loop(self) -> None:
        """Drain conflating buffer and send over WebSocket."""
        try:
            while not self._closed:
                if not self._updates and self._snapshot is None:
                    self._notify.clear()
                    await self._notify.wait()

                if self._closed:
                    return

                if self._snapshot is not None:
                    snap = self._snapshot
                    self._snapshot = None
                    await self.ws.send_text(snap)

                if not self._updates:
                    continue

                batch = self._updates
                self._updates = {}
                for text, meta_json in batch.values():
                    msg = (
                        text[:-1] + ',"ev_metadata":' + meta_json + "}"
                        if meta_json is not None
                        else text
                    )
                    await self.ws.send_text(msg)

        except (WebSocketDisconnect, RuntimeError, ConnectionError):
            pass
        except Exception as e:
            logger.error(f"Sender error: {e}")

    def enqueue_update(
        self,
        key: str,
        text: str,
        metadata: str | None = None,
    ) -> None:
        """Conflating enqueue — overwrites previous for key."""
        self._updates[key] = (text, metadata)
        self._notify.set()

    def enqueue_snapshot(self, text: str) -> None:
        """Set priority snapshot slot sent before updates."""
        self._snapshot = text
        self._notify.set()

    async def close(self) -> None:
        """Signal shutdown, await sender, close WebSocket."""
        self._closed = True
        self._notify.set()

        if self._sender_task is not None:
            task = self._sender_task
            try:
                await asyncio.wait_for(task, timeout=5.0)
            except asyncio.TimeoutError:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        try:
            await self.ws.close(code=1000)
        except Exception:
            pass


# ── SocketManager ──────────────────────────────────────────────


@dataclass
class SocketManager:
    """Topic-indexed WebSocket subscription manager."""

    _connections: dict[WebSocket, Connection] = field(default_factory=dict)
    _subscriptions: dict[str, set[Connection]] = field(
        default_factory=lambda: defaultdict(set)
    )
    _ip_counts: dict[str, int] = field(default_factory=lambda: defaultdict(int))

    def _get_client_ip(self, ws: WebSocket) -> str:
        forwarded = ws.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        client = ws.client
        return client.host if client else "unknown"

    def check_limits(self, ws: WebSocket) -> tuple[bool, int | None, str | None]:
        """Check connection limits (capacity + per-IP)."""
        if len(self._connections) >= MAX_TOTAL_CONNECTIONS:
            return False, 1013, "Server at capacity"

        ip = self._get_client_ip(ws)
        if self._ip_counts.get(ip, 0) >= MAX_CONNECTIONS_PER_IP:
            return (False, 1008, f"Too many connections from {ip}")

        return True, None, None

    def register(self, ws: WebSocket) -> Connection:
        """Register connection and start its sender task."""
        ip = self._get_client_ip(ws)
        conn = Connection(ws=ws)
        conn.start()
        self._connections[ws] = conn
        self._ip_counts[ip] = self._ip_counts.get(ip, 0) + 1
        logger.info(f"Client registered (ip={ip}). Total: {self.client_count}")
        return conn

    def subscribe(self, ws: WebSocket, topic: str) -> Connection:
        """Subscribe connection to a topic."""
        conn = self._connections.get(ws)
        if conn is None:
            raise ValueError("WebSocket not registered. Call register() first.")
        conn._topics.add(topic)
        self._subscriptions[topic].add(conn)
        logger.debug(f"Client subscribed to {topic}")
        return conn

    @staticmethod
    def _filter_arbs_wire(
        arbs: list[dict],
        offers: list[dict],
        include_books: set[str] | None,
        must_have_books: set[str] | None,
    ) -> list[dict] | None:
        """Filter arb pairings by book constraints.

        Returns None if all pairings are filtered out.
        """
        if include_books is None and must_have_books is None:
            return arbs

        filtered = []
        for arb in arbs:
            offer_i = offers[arb["i"]]
            offer_j = offers[arb["j"]]

            if include_books is not None:
                bi = offer_i["book"] in include_books
                bj = offer_j["book"] in include_books
                if not (bi or bj):
                    continue

            if must_have_books is not None:
                bi = offer_i["book"] in must_have_books
                bj = offer_j["book"] in must_have_books
                need_both = len(must_have_books) != 1
                if need_both and not (bi and bj):
                    continue
                if not need_both and not (bi or bj):
                    continue

            filtered.append(arb)

        if not filtered:
            return None
        if len(filtered) == len(arbs):
            return arbs
        return filtered

    def broadcast_update(
        self,
        topic: str,
        key: str,
        text_delta: str,
        msg_delta: dict[str, Any],
        msg_full: dict[str, Any],
        *,
        market: MarketState,
    ) -> int:
        """Broadcast a market update to topic subscribers.

        Delta encoding: first send per key is full, subsequent sends are delta-only.
        Unsent keys are gated by EV + freshness; sent keys bypass these so clients can
        react to value changes.
        """
        subscribers = self._subscriptions.get(topic)
        if not subscribers:
            return 0

        book_idx = market._book_idx
        mtype = market.market_type
        commence_ts = market._commence_ts
        dumps = orjson.dumps

        freshest_ts, oldest_ts = market.freshness
        now = _time.time()

        ev_0, ev_1, book_0, book_1 = market.get_best_ev(None)
        global_meta = {"ev0": ev_0, "ev1": ev_1, "book0": book_0, "book1": book_1}
        global_json = dumps(global_meta, option=OPT_SERIALIZE_NUMPY).decode()

        text_full: str | None = None
        is_arb_topic = topic.startswith("arbs:")
        wire_arbs: list[dict] = msg_full.get("arbitrages", []) if is_arb_topic else []
        wire_offers: list[dict] = msg_full.get("offers", []) if is_arb_topic else []

        sent = 0
        for conn in subscribers:
            # Stable filters
            if not conn.accepts_market_type(mtype):
                continue
            if not conn.accepts_include_books(book_idx):
                continue
            if not conn.accepts_must_have_books(book_idx):
                continue
            if conn._only_live and commence_ts > 0.0 and commence_ts > now:
                continue

            include_books = conn._include_books_filter
            required_books = conn._must_have_books_filter

            # Per-arb book filtering
            conn_arbs = wire_arbs
            arbs_changed = False
            if is_arb_topic and (include_books or required_books):
                filtered = self._filter_arbs_wire(
                    wire_arbs, wire_offers, include_books, required_books
                )
                conn_arbs = filtered if filtered is not None else []
                arbs_changed = conn_arbs is not wire_arbs

            # Per-connection EV metadata
            if include_books is not None:
                conn_ev_0, conn_ev_1, b0, b1 = market.get_best_ev(include_books)
                meta = {"ev0": conn_ev_0, "ev1": conn_ev_1, "book0": b0, "book1": b1}
                meta_json = dumps(meta, option=OPT_SERIALIZE_NUMPY).decode()
            else:
                conn_ev_0, conn_ev_1 = ev_0, ev_1
                meta_json = global_json

            is_delta = key in conn._sent_keys

            # Unsent keys: full filter pipeline gate
            if not is_delta:
                if not conn.accepts_ev_bound(conn_ev_0, conn_ev_1):
                    continue
                if not conn.accepts_freshness(freshest_ts, oldest_ts, now):
                    continue
                conn._sent_keys.add(key)

            # Build and enqueue message
            if arbs_changed:
                base = msg_delta if is_delta else msg_full
                conn_msg = {**base, "arbitrages": conn_arbs}
                conn_text = dumps(conn_msg, option=OPT_SERIALIZE_NUMPY).decode()
            elif is_delta:
                conn_text = text_delta
            else:
                if text_full is None:
                    text_full = dumps(msg_full, option=OPT_SERIALIZE_NUMPY).decode()
                conn_text = text_full

            conn.enqueue_update(key, conn_text, meta_json)
            sent += 1

        return sent

    async def unsubscribe_all(self, ws: WebSocket) -> None:
        """Remove connection from all topics and close."""
        conn = self._connections.pop(ws, None)
        if conn is None:
            return

        for topic in conn._topics:
            self._subscriptions.get(topic, set()).discard(conn)

        ip = self._get_client_ip(ws)
        count = self._ip_counts.get(ip, 1) - 1
        if count <= 0:
            self._ip_counts.pop(ip, None)
        else:
            self._ip_counts[ip] = count

        await conn.close()
        logger.info(f"Client disconnected (ip={ip}). Total: {self.client_count}")

    @property
    def client_count(self) -> int:
        return len(self._connections)


socket_manager = SocketManager()
