"""In-memory odds-tick buffer + TimescaleDB COPY drain.

Owned directly by ``OrderBook`` (no setter ceremony). Preserves the
ring-buffer hot tier, pending-queue overflow thresholds, and the
thread-safe proactive-flush signal via ``asyncio.loop.call_soon_threadsafe``
that keeps bursty ingest from blowing the drop threshold between
periodic drains.

Threading model:
  - ``record()`` runs under OrderBook stripe locks (thread pool).
  - ``_pending`` deque protected by ``_lock`` for cross-thread access.
  - ``flush()`` is async; scheduled from the record path via the loop
    reference the worker injects at ``init_history`` time.
"""

from __future__ import annotations

import asyncio
import json
import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from config import (
    HISTORY_MAX_TICKS,
    PENDING_QUEUE_DROP_THRESHOLD,
    PENDING_QUEUE_FLUSH_THRESHOLD,
    PENDING_QUEUE_WARN_THRESHOLD,
    PERSIST_ODD_TICKS,
)
from utils.logger import get_logger
from utils.normalize import normalize_name

from .book_registry import BookRegistry
from .persistence_types import (
    FAIR_BOOK,
    FAIR_INDEX,
    MAX_TS_DELTA,
    TICK_DTYPE,
    MarketBuffer,
    TickCallback,
    TickDict,
)
from .timescale import epoch_to_utc, get_history_pool, parse_datetime

logger = get_logger("OddsHistory")

MetaProvider = Callable[[str], dict | None]


class SnapshotTickDict(TickDict):
    """Tick dict with book name instead of book_id."""

    book: str  # type: ignore[misc]


@dataclass
class OddsHistory:
    """Per-market ring buffers + Timescale COPY drain.

    Constructed by :meth:`OrderBook.init_history`. Do not instantiate
    directly outside that path — ``meta_provider`` and ``loop`` must be
    supplied by the owner.
    """

    registry: BookRegistry
    meta_provider: MetaProvider
    loop: asyncio.AbstractEventLoop
    capacity: int = 2048

    _markets: dict[str, MarketBuffer] = field(default_factory=dict)
    _pending: deque[TickDict] = field(default_factory=deque)
    _has_meta: set[str] = field(default_factory=set)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _markets_lock: threading.Lock = field(default_factory=threading.Lock)
    _on_tick: TickCallback | None = None
    _flush_scheduled: bool = False

    # -- Public configuration --

    def set_tick_callback(self, callback: TickCallback | None) -> None:
        """Wire the live-tick broadcast callback (worker-owned).

        Called from the thread pool under stripe lock — the callback
        must itself be thread-safe (use ``call_soon_threadsafe`` for
        async work).
        """
        self._on_tick = callback

    # -- Properties --

    @property
    def pending_count(self) -> int:
        with self._lock:
            return len(self._pending)

    @property
    def market_count(self) -> int:
        with self._markets_lock:
            return len(self._markets)

    # -- Recording --

    def record(
        self,
        market_key: str,
        book: str,
        side: int,
        odds: float,
        ts: float,
        meta: dict | None = None,
    ) -> None:
        """Record one odds tick. Caller MUST hold the OrderBook stripe lock."""
        book_idx = FAIR_INDEX if book == FAIR_BOOK else self.registry.register(book)

        if self._on_tick:
            self._on_tick(market_key, book, side, odds, ts)

        with self._markets_lock:
            mb = self._markets.get(market_key)
            if mb is None:
                mb = MarketBuffer(buffer=np.zeros(self.capacity, dtype=TICK_DTYPE))
                self._markets[market_key] = mb

            if mb.length >= self.capacity:
                self._flush_market(market_key, mb)

            if mb.base_ts == 0.0:
                mb.base_ts = ts
            delta = int(ts - mb.base_ts)

            if delta < 0:
                return

            if delta > MAX_TS_DELTA:
                self._flush_market(market_key, mb)
                mb.base_ts = ts
                delta = 0

            idx = mb.length
            tick = mb.buffer[idx]
            tick["ts_delta"] = delta
            tick["book_idx"] = book_idx
            tick["side"] = side
            tick["odds"] = odds
            if meta:
                mb.meta_buffer[idx] = meta
            mb.length += 1

    def flush_and_remove(self, market_key: str) -> None:
        """Flush and remove market (called on prune)."""
        with self._markets_lock:
            mb = self._markets.pop(market_key, None)
            if mb:
                self._flush_market(market_key, mb)

    def flush_active_buffers(self) -> int:
        """Move all active market buffers to the pending queue."""
        flushed = 0
        with self._markets_lock:
            for market_key, mb in list(self._markets.items()):
                if mb.length == 0:
                    continue
                flushed += mb.length
                self._flush_market(market_key, mb)
        return flushed

    # -- Hot-tier queries --

    def get_ticks(self, market_key: str) -> np.ndarray | None:
        """Current in-memory ticks for a market."""
        with self._markets_lock:
            mb = self._markets.get(market_key)
            if mb is None:
                return None
            return mb.buffer[: mb.length].copy()

    async def get_snapshot(
        self, market_keys: list[str], from_ts: float, to_ts: float
    ) -> list[SnapshotTickDict]:
        """Merge DB + in-memory ticks, deduplicated, sorted."""
        db_ticks = await self._query_db(market_keys, from_ts, to_ts)
        buf_ticks = self._buffer_ticks(market_keys, from_ts, to_ts)
        pending_ticks = self._pending_ticks(market_keys, from_ts, to_ts)

        ticks = db_ticks + pending_ticks + buf_ticks
        ticks.sort(key=lambda t: t["ts"])

        seen: set[tuple[str, float, str, int]] = set()
        result: list[SnapshotTickDict] = []
        for tick in ticks:
            key = (tick["market_key"], tick["ts"], tick["book"], tick["side"])
            if key in seen:
                continue
            seen.add(key)
            result.append(tick)
        return result

    # -- Drain --

    async def drain(self, *, _scheduled: bool = False) -> None:
        """Drain pending queue to Timescale via COPY."""
        ticks: list[TickDict] = []
        meta_dicts: list[dict] = []

        try:
            if not PERSIST_ODD_TICKS:
                # Unreachable in the normal path (OrderBook only constructs
                # OddsHistory when the flag is true), but if a test or hot
                # config flip lands here we must NOT drain ticks we can't
                # persist. Checking before the deque swap avoids silent loss.
                return

            await self.registry.persist()

            with self._lock:
                pending = self._pending
                self._pending = deque()

            ticks = list(pending)

            seen_meta_keys = set(self._has_meta)
            new_meta_keys: list[str] = []
            for tick in ticks:
                mk = tick["market_key"]
                if mk in seen_meta_keys:
                    continue
                meta = self.meta_provider(mk)
                if not meta:
                    continue
                meta_dicts.append(meta)
                new_meta_keys.append(mk)
                seen_meta_keys.add(mk)

            pool = await get_history_pool()
            async with pool.acquire() as conn:
                async with conn.transaction():
                    if meta_dicts:
                        await self._upsert_meta(conn, meta_dicts)
                    if ticks:
                        await conn.copy_records_to_table(
                            "odds_ticks",
                            records=[_tick_to_copy_record(t) for t in ticks],
                            columns=(
                                "ts",
                                "market_key",
                                "book_id",
                                "outcome_id",
                                "odds",
                                "meta",
                            ),
                        )

            with self._lock:
                self._has_meta.update(new_meta_keys)

            if ticks or meta_dicts:
                logger.info(f"Flushed {len(ticks)} ticks, {len(meta_dicts)} meta")
        except Exception as e:
            if ticks:
                self._requeue_front(ticks)
            if _scheduled:
                logger.error(f"Flush failed, {len(ticks)} ticks requeued: {e}")
            else:
                raise
        finally:
            if _scheduled:
                self._flush_scheduled = False

    async def shutdown(self) -> None:
        """Flush all market buffers, then drain once."""
        self.flush_active_buffers()
        await self.drain()

    # -- Internal --

    def _flush_market(self, market_key: str, mb: MarketBuffer) -> None:
        """Convert ring buffer to TickDicts and enqueue."""
        if mb.length == 0:
            return

        ticks: list[TickDict] = []
        for i in range(mb.length):
            row = mb.buffer[i]
            tick: TickDict = {
                "market_key": market_key,
                "book_id": int(row["book_idx"]),
                "side": int(row["side"]),
                "odds": float(row["odds"]),
                "ts": mb.base_ts + float(row["ts_delta"]),
                "meta": mb.meta_buffer.get(i),
            }
            ticks.append(tick)

        mb.length = 0
        mb.base_ts = 0.0
        mb.meta_buffer.clear()
        self._enqueue(ticks)

    def _enqueue(self, ticks: list[TickDict]) -> None:
        """Append ticks to pending deque. Thread-safe."""
        with self._lock:
            self._pending.extend(ticks)
            if len(self._pending) > PENDING_QUEUE_DROP_THRESHOLD:
                self._drop_overflow()

        self._maybe_schedule_flush()

    def _requeue_front(self, ticks: list[TickDict]) -> None:
        """Put failed ticks back at the front of the pending queue."""
        with self._lock:
            self._pending.extendleft(reversed(ticks))

    def _maybe_schedule_flush(self) -> None:
        """Schedule async drain if queue exceeds proactive threshold.

        Keeps bursts from blowing the drop threshold between periodic
        drains. Safe to call from the thread-pool path.

        After ``worker.stop()`` closes the loop, a still-in-flight
        thread-pool ``record()`` can land here; we catch
        ``RuntimeError`` from ``call_soon_threadsafe`` and reset
        ``_flush_scheduled`` so we don't leave the flag set forever in
        the hot-restart / test-teardown case.
        """
        with self._lock:
            if len(self._pending) <= PENDING_QUEUE_FLUSH_THRESHOLD:
                return
            if self._flush_scheduled:
                return
            self._flush_scheduled = True

        try:
            self.loop.call_soon_threadsafe(
                lambda: asyncio.create_task(self.drain(_scheduled=True))
            )
        except RuntimeError:
            with self._lock:
                self._flush_scheduled = False

    def _drop_overflow(self) -> None:
        """Drop oldest ticks on overflow. Caller MUST hold _lock."""
        dropped = 0
        while len(self._pending) > PENDING_QUEUE_WARN_THRESHOLD:
            self._pending.popleft()
            dropped += 1
        if dropped:
            logger.warning(f"Queue overflow, dropped {dropped} ticks")

    def _buffer_ticks(
        self, market_keys: list[str], from_ts: float, to_ts: float
    ) -> list[SnapshotTickDict]:
        """Decode in-memory ticks within time window."""
        ticks: list[SnapshotTickDict] = []
        registry = self.registry

        for market_key in market_keys:
            with self._markets_lock:
                mb = self._markets.get(market_key)
                if mb is None or mb.length == 0:
                    continue
                rows = mb.buffer[: mb.length].copy()
                base_ts = mb.base_ts

            for row in rows:
                ts = base_ts + float(row["ts_delta"])
                if ts < from_ts or ts > to_ts:
                    continue
                tick_dict: SnapshotTickDict = {
                    "market_key": market_key,
                    "ts": ts,
                    "book": registry.name(int(row["book_idx"])),
                    "side": int(row["side"]),
                    "odds": float(row["odds"]),
                }  # type: ignore[typeddict-item]
                ticks.append(tick_dict)
        return ticks

    def _pending_ticks(
        self, market_keys: list[str], from_ts: float, to_ts: float
    ) -> list[SnapshotTickDict]:
        """Decode queued ticks not yet persisted to DB."""
        key_set = set(market_keys)
        with self._lock:
            pending = list(self._pending)

        ticks: list[SnapshotTickDict] = []
        for row in pending:
            ts = float(row["ts"])
            if row["market_key"] not in key_set or ts < from_ts or ts > to_ts:
                continue
            ticks.append(
                {
                    "market_key": row["market_key"],
                    "ts": ts,
                    "book": self.registry.name(int(row["book_id"])),
                    "side": int(row["side"]),
                    "odds": float(row["odds"]),
                }  # type: ignore[typeddict-item]
            )
        return ticks

    async def _query_db(
        self, market_keys: list[str], from_ts: float, to_ts: float
    ) -> list[SnapshotTickDict]:
        """Query persisted ticks from database."""
        if not market_keys:
            return []

        pool = await get_history_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT market_key, ts, book_id, outcome_id, odds
                FROM odds_ticks
                WHERE market_key = ANY($1::text[])
                  AND ts >= $2
                  AND ts <= $3
                ORDER BY ts
                LIMIT $4
                """,
                market_keys,
                epoch_to_utc(from_ts),
                epoch_to_utc(to_ts),
                HISTORY_MAX_TICKS,
            )

        ticks: list[SnapshotTickDict] = []
        for row in rows:
            tick_dict: SnapshotTickDict = {
                "market_key": row["market_key"],
                "ts": row["ts"].timestamp(),
                "book": self.registry.name(int(row["book_id"])),
                "side": int(row["outcome_id"]),
                "odds": float(row["odds"]),
            }  # type: ignore[typeddict-item]
            ticks.append(tick_dict)
        return ticks

    @staticmethod
    async def _upsert_meta(conn: Any, meta_dicts: list[dict]) -> None:
        """Upsert games and market metadata."""
        game_records: dict[str, tuple] = {}
        market_records: list[tuple] = []
        for meta in meta_dicts:
            game, market = _meta_to_records(meta)
            game_records[game[0]] = game
            market_records.append(market)

        if game_records:
            await conn.executemany(
                """
                INSERT INTO games
                    (event_id, sport, home_team, away_team, commence_time, game_label)
                VALUES ($1, $2, $3, $4, $5, $6)
                ON CONFLICT (event_id) DO UPDATE SET
                    sport = EXCLUDED.sport,
                    home_team = EXCLUDED.home_team,
                    away_team = EXCLUDED.away_team,
                    commence_time = COALESCE(EXCLUDED.commence_time, games.commence_time),
                    game_label = EXCLUDED.game_label
                """,
                list(game_records.values()),
            )

        if market_records:
            await conn.executemany(
                """
                INSERT INTO market_meta
                    (market_key, event_id, sport, market_type, outcomes,
                     line, player, period)
                VALUES ($1, $2, $3, $4, $5::jsonb, $6, $7, $8)
                ON CONFLICT (market_key) DO UPDATE SET
                    event_id = EXCLUDED.event_id,
                    sport = EXCLUDED.sport,
                    market_type = EXCLUDED.market_type,
                    outcomes = EXCLUDED.outcomes,
                    line = EXCLUDED.line,
                    player = EXCLUDED.player,
                    period = EXCLUDED.period
                """,
                market_records,
            )


def _tick_to_copy_record(tick: TickDict) -> tuple:
    meta = tick["meta"]
    return (
        epoch_to_utc(float(tick["ts"])),
        tick["market_key"],
        int(tick["book_id"]),
        int(tick["side"]),
        float(tick["odds"]),
        json.dumps(meta, separators=(",", ":")) if meta is not None else None,
    )


def _meta_to_records(meta: dict) -> tuple[tuple, tuple]:
    event_id = str(meta["event_id"])
    sport = str(meta.get("sport") or "NBA")
    home_team = str(meta.get("home_team") or "Unknown")
    away_team = str(meta.get("away_team") or "Unknown")
    commence_time = parse_datetime(meta.get("commence_time"))
    game_label = f"{home_team} vs {away_team}"
    label_0 = str(meta.get("label_0") or "0")
    label_1 = str(meta.get("label_1") or "1")
    outcomes = json.dumps(
        [
            {"label": label_0, "normalized_label": normalize_name(label_0)},
            {"label": label_1, "normalized_label": normalize_name(label_1)},
        ],
        separators=(",", ":"),
    )
    period = str(meta.get("period") or "full")

    game = (event_id, sport, home_team, away_team, commence_time, game_label)
    market = (
        str(meta["market_key"]),
        event_id,
        sport,
        str(meta.get("market_type") or "unknown"),
        outcomes,
        meta.get("line"),
        meta.get("player"),
        period,
    )
    return game, market
