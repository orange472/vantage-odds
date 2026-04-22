"""PBPManager — owns the whole play-by-play ingest lifecycle.

Consolidates what used to live as four separate asyncio tasks plus a
pair of worker-level callbacks. Responsibilities:

- Constructs/owns :class:`BoltPBPClient` and :class:`PBPStore`.
- Runs three supervised tasks: stream (client.connect), drain (periodic
  store.drain), and sync (periodic client.sync_games).
- There is **no manager-level watchdog**. The base-client
  ``_progress_time`` watchdog is the single reconnect trigger. Closing
  the WebSocket when the DB is slow would throw away in-memory state
  without unsticking the real problem — so flush-stall is surfaced via
  ``/health`` stats, not reconnect.
- Exposes :meth:`get_stats` preserving the exact key shape
  ``main._apply_pbp_health`` reads today.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any

from clients.bolt.pbp.client import BoltPBPClient
from config import (
    PBP_FLUSH_INTERVAL,
    PBP_SYNC_INTERVAL,
    PERSIST_PBP_EVENTS,
)
from schemas.pbp import PlayEvent
from services.market.timescale import init_history_schema
from utils.logger import get_logger

from .store import PBPStore

logger = get_logger("PBPManager")


@dataclass
class PBPManager:
    """Lifecycle coordinator for PBP ingest."""

    client: BoltPBPClient = field(default_factory=BoltPBPClient)
    store: PBPStore = field(default_factory=PBPStore)
    _running: bool = False
    _tasks: list[asyncio.Task] = field(default_factory=list)

    async def start(self) -> None:
        """Initialize schema + launch supervised tasks.

        Caller must ensure ``init_history_schema`` succeeds if
        ``PERSIST_PBP_EVENTS`` is true; we call it here too so the
        manager is correct whether or not the worker initialized
        persistence for the odds path.
        """
        if self._running:
            return
        self._running = True

        if PERSIST_PBP_EVENTS:
            await init_history_schema()

        self._tasks = [
            asyncio.create_task(self._run_stream(), name="pbp_stream"),
            asyncio.create_task(self._run_drain(), name="pbp_drain"),
            asyncio.create_task(self._run_sync(), name="pbp_sync"),
        ]

    async def run(self) -> None:
        """Start and block until all tasks exit (shutdown or cancel)."""
        await self.start()
        try:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        except asyncio.CancelledError:
            raise

    async def shutdown(self) -> None:
        """Graceful stop: close client, cancel tasks, final drain."""
        self._running = False
        await self.client.close()
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        count = await self.store.drain()
        if count:
            logger.info(f"Shutdown drain: {count} PBP events")

    # -- Stats --

    def get_stats(self) -> dict[str, Any]:
        """Merged client + store stats.

        Preserves the exact key shape required by
        ``main._apply_pbp_health``. Do not rename keys without updating
        that consumer.
        """
        stats = dict(self.client.get_pbp_stats())
        stats["store"] = self.store.get_stats()
        return stats

    # -- Supervised tasks --

    async def _run_stream(self) -> None:
        """Connect to Bolt PBP, parse events, record to store.

        Tenacity inside ``client.connect`` handles reconnect backoff;
        this outer loop catches any exception that escapes (config
        error, unexpected handshake failure) and restarts after a brief
        pause.
        """

        async def on_event(events: list[PlayEvent]) -> None:
            for event in events:
                self.store.record(event)

        async def on_connect() -> None:
            try:
                await self.client.sync_games()
            except Exception as e:
                logger.exception(f"PBP initial sync failed: {e}")

        while self._running:
            try:
                logger.info("Starting Bolt PBP stream")
                await self.client.connect(
                    on_message=on_event,
                    on_connect=on_connect,
                )
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.exception(f"Bolt PBP stream exited unexpectedly: {e}")
                await asyncio.sleep(5)

    async def _run_drain(self) -> None:
        """Periodic store drain. One failure must not kill the loop."""
        while self._running:
            try:
                await asyncio.sleep(PBP_FLUSH_INTERVAL)
                if not self._running:
                    return
                await self.store.drain()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.exception(f"PBP drain loop error: {e}")

    async def _run_sync(self) -> None:
        """Periodic game subscription reconciliation."""
        while self._running:
            try:
                await asyncio.sleep(PBP_SYNC_INTERVAL)
                if not self._running:
                    return
                await self.client.sync_games()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.exception(f"PBP sync loop error: {e}")
