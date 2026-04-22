"""Background worker orchestrating the real-time analytics pipeline."""

import asyncio
from typing import Any

import orjson

from clients.bolt.odds.client import BoltOddsClient
from clients.bolt.odds.parser import parse_bolt_message
from clients.kalshi.websocket_client import KalshiWebSocketClient
from config import (
    LIVE_GAME_STALE_MARKET_AGE,
    MAINTENANCE_INTERVAL,
    ODDS_FLUSH_INTERVAL,
    PERSIST_ODD_TICKS,
    PERSIST_PBP_EVENTS,
    PERSISTENCE_INTERVAL,
    SNAPSHOT_PATH,
    SNAPSHOT_REBUILD_INTERVAL,
    STALE_MARKET_AGE,
    SUB_FLUSH_INTERVAL,
)
from infra.history_socket import history_socket_manager
from infra.socket_manager import socket_manager
from services.market.book_registry import BookRegistry
from services.market.compute import warm_up_jit
from services.market.market_state import MarketState
from services.market.order_book import OrderBook
from services.market.timescale import init_history_schema, is_history_db_configured
from services.market.types import NO_FAIR_ODDS, ComputeResult
from services.pbp import PBPManager
from services.ticker_service.ticker_builder import TickerBuilder
from utils.logger import get_logger

logger = get_logger("Worker")


class Worker:
    """Orchestrates the real-time data pipeline.

    Data sources:
        - Bolt Odds WebSocket → OrderBook (owns odds-tick buffer + COPY drain)
        - Bolt PBP WebSocket → PBPManager (owns lifecycle + stall watchdog)
        - Kalshi WebSocket → exchange pricing for registered tickers

    The worker is a thin coordinator: it wires callbacks, schedules periodic
    drains, and handles process-wide lifecycle. Odds history and PBP live
    entirely inside their owning modules.
    """

    def __init__(self) -> None:
        self._running = False
        self._loop: asyncio.AbstractEventLoop  # set in start()
        self._tasks: list[asyncio.Task] = []

        self.bolt_client = BoltOddsClient()
        self.kalshi_ws = KalshiWebSocketClient()
        self.pbp_manager = PBPManager()

        self.order_book = OrderBook()

        self.ticker_builder = TickerBuilder()
        self._pending_tickers: set[str] = set()
        self._resolved_tickers: set[str] = set()
        self._sub_buffer: list[str] = []

    @property
    def bolt_connected(self) -> bool:
        """Whether the Bolt odds WebSocket is currently connected."""
        return self.bolt_client.is_connected

    @property
    def pbp_connected(self) -> bool:
        """Whether the Bolt PBP WebSocket is currently connected."""
        return self.pbp_manager.client.is_connected

    def pbp_stats(self) -> dict[str, Any]:
        """PBP manager stats for the /health endpoint."""
        return self.pbp_manager.get_stats()

    # =========================================================================
    # Lifecycle
    # =========================================================================

    async def start(self) -> None:
        """Initialize and run all background tasks."""
        self._running = True
        self._loop = asyncio.get_running_loop()

        # Numba JIT warmup — avoids first-message latency spike
        warm_up_jit()

        persist_enabled = PERSIST_ODD_TICKS or PERSIST_PBP_EVENTS
        if persist_enabled and not is_history_db_configured():
            self._running = False
            raise RuntimeError(
                "History persistence is enabled, but HISTORY_DATABASE_URL is not set"
            )

        if persist_enabled:
            await init_history_schema()

        # OrderBook owns its odds-tick buffer + COPY drain. init_history
        # wires the registry and the event loop reference so the thread-pool
        # overflow path can schedule flushes via call_soon_threadsafe.
        if PERSIST_ODD_TICKS:
            registry = await BookRegistry.load()
            await self.order_book.init_history(registry=registry, loop=self._loop)

            broadcast = history_socket_manager.broadcast_tick

            def on_hist_tick(
                market_key: str, book: str, side: int, odds: float, ts: float
            ):
                self._loop.call_soon_threadsafe(
                    broadcast, market_key, book, side, odds, ts
                )

            self.order_book.set_tick_callback(on_hist_tick)

        await self._load_snapshot()

        self.order_book.set_update_callback(self._on_market_update)

        logger.info("Worker initialized, launching tasks")

        self._tasks = [
            asyncio.create_task(self._run_bolt_stream(), name="bolt"),
            asyncio.create_task(self._run_kalshi_stream(), name="kalshi"),
            asyncio.create_task(self._run_maintenance(), name="maintain"),
            asyncio.create_task(self._run_sub_flush(), name="sub_flush"),
            asyncio.create_task(self._run_snapshot_rebuild(), name="snapshot_rebuild"),
            asyncio.create_task(self._run_odds_drain(), name="odds_drain"),
            asyncio.create_task(self.pbp_manager.run(), name="pbp_manager"),
        ]

        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def stop(self) -> None:
        """Graceful shutdown: close sources → cancel tasks → persist → cleanup."""
        logger.info("Shutdown initiated")
        self._running = False

        logger.info("[Shutdown] Step 1a: Flushing sub buffer...")
        await self._flush_sub_buffer()
        logger.info("[Shutdown] Step 1b: Closing bolt client...")
        await self.bolt_client.close()
        logger.info("[Shutdown] Step 1c: Stopping PBP manager...")
        await self.pbp_manager.shutdown()
        logger.info("[Shutdown] Step 1d: Closing kalshi WS...")
        await self.kalshi_ws.close()

        logger.info("[Shutdown] Step 2: Cancelling background tasks...")
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

        logger.info("[Shutdown] Step 3: OrderBook odds-history shutdown...")
        await self.order_book.shutdown_odds_history()

        logger.info("[Shutdown] Step 4: Saving snapshot...")
        await self._save_snapshot()

        logger.info("[Shutdown] Step 5: Closing ticker builder...")
        await self.ticker_builder.close()

        logger.info("Shutdown complete")

    # =========================================================================
    # Odds-history drain
    # =========================================================================

    async def _run_odds_drain(self) -> None:
        """Periodically drain active odds buffers into Timescale.

        This is the steady-state drain; the bursty overflow path inside
        OddsHistory schedules extra flushes via call_soon_threadsafe
        when the pending queue crosses ``PENDING_QUEUE_FLUSH_THRESHOLD``.
        """
        while self._running:
            try:
                await asyncio.sleep(ODDS_FLUSH_INTERVAL)
                if not self._running:
                    return
                flushed = await self.order_book.drain_odds_history()
                if flushed:
                    logger.info(f"Drained {flushed} active odds ticks")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.exception(f"Odds-drain loop error: {e}")

    # =========================================================================
    # Bolt Odds stream
    # =========================================================================

    async def _run_bolt_stream(self) -> None:
        """Stream Bolt Odds → OrderBook → broadcast callback."""

        async def on_message(data: dict) -> None:
            try:
                await self._loop.run_in_executor(
                    None, self.order_book.process_data, data, parse_bolt_message
                )
            except Exception as e:
                logger.error(f"Bolt handler error: {e}")

        logger.info("Starting Bolt Odds stream")
        await self.bolt_client.connect(on_message=on_message)

    # =========================================================================
    # Kalshi WebSocket stream
    # =========================================================================

    async def _run_kalshi_stream(self) -> None:
        """Maintain Kalshi WS connection with retry."""
        while self._running:
            try:
                logger.info("Connecting to Kalshi WS")
                await self.kalshi_ws.connect(self._handle_kalshi_message)
            except Exception as e:
                logger.error(f"Kalshi WS exhausted retries: {e}")

            if not self._running:
                break

            cooldown = self.kalshi_ws.COOLDOWN_SECONDS
            logger.info(f"Kalshi WS will retry in {cooldown}s")
            await asyncio.sleep(cooldown)

    def _kalshi_update(
        self,
        ticker: str,
        yes_odds: float,
        no_odds: float,
        meta: dict[str, float | int | None] | None,
    ) -> None:
        """Sync wrapper for thread-pool execution of Kalshi updates."""
        self.order_book.update_by_ticker(
            ticker=ticker,
            book="kalshi",
            yes_odds=yes_odds,
            no_odds=no_odds,
            meta=meta,
        )

    async def _handle_kalshi_message(self, data: dict[str, Any]) -> None:
        """Process Kalshi ticker update → OrderBook → broadcast."""
        if data.get("type") != "ticker":
            return

        payload = data.get("msg", {})
        ticker = payload.get("market_ticker")
        if not ticker:
            return

        raw_price = payload.get("price_dollars")
        price = (
            float(raw_price) if raw_price else (float(payload.get("yes_bid", 0)) / 100)
        )
        if not price or price <= 0 or price >= 1:
            return

        yes_odds = 1.0 / price
        no_odds = 1.0 / (1.0 - price)

        meta: dict[str, float | int | None] = {}
        if (v := payload.get("volume")) is not None:
            meta["volume"] = v
        if (oi := payload.get("open_interest")) is not None:
            meta["open_interest"] = oi
        if (b := payload.get("yes_bid")) is not None:
            meta["yes_bid"] = float(b)
        if (a := payload.get("yes_ask")) is not None:
            meta["yes_ask"] = float(a)

        await self._loop.run_in_executor(
            None, self._kalshi_update, ticker, yes_odds, no_odds, meta or None
        )

    # =========================================================================
    # Broadcast
    # =========================================================================

    async def _broadcast_update(
        self, key: str, market: MarketState, result: ComputeResult
    ) -> None:
        """Build update message and broadcast to subscribed clients."""
        freshest_ts, _oldest_ts = market.freshness

        dynamic: dict[str, Any] = {
            "type": "update",
            "key": key,
            "freshest_ts": freshest_ts,
            "fair_odds_0": result.fair_odds_0,
            "fair_odds_1": result.fair_odds_1,
            "n_books": result.n_books,
            "std_0": result.std_0,
            "std_1": result.std_1,
            "offers": market.serialize_offers(),
            "arbitrages": result.serialize_arbs(),
            "kalshi": market.kalshi.to_dict(),
        }

        delta_msg = {**dynamic, "delta": True}
        text_delta = orjson.dumps(delta_msg, option=orjson.OPT_SERIALIZE_NUMPY).decode()

        msg_full = {
            **dynamic,
            "delta": False,
            "sport": market.sport,
            "event_id": market.event_id,
            "label_0": market.labels[0],
            "label_1": market.labels[1],
            "home_team": market.home_team,
            "away_team": market.away_team,
            "commence_time": market.commence_time,
            "market_type": market.market_type,
            "line": market.line,
            "player": market.player,
            "period": market.period,
        }

        if result.fair_odds_0 > NO_FAIR_ODDS:
            socket_manager.broadcast_update(
                f"bets:{market.sport}",
                key,
                text_delta,
                delta_msg,
                msg_full,
                market=market,
            )

        if result.has_arbs:
            socket_manager.broadcast_update(
                f"arbs:{market.sport}",
                key,
                text_delta,
                delta_msg,
                msg_full,
                market=market,
            )

    # =========================================================================
    # Ticker resolution (fire-and-forget from OrderBook callback)
    # =========================================================================

    def _on_market_update(
        self, key: str, market: MarketState, result: ComputeResult
    ) -> None:
        """Sync callback from OrderBook. Fires broadcast + ticker resolution."""
        loop = self._loop

        loop.call_soon_threadsafe(
            asyncio.create_task, self._broadcast_update(key, market, result)
        )

        if key not in self._pending_tickers and key not in self._resolved_tickers:
            self._pending_tickers.add(key)
            loop.call_soon_threadsafe(
                asyncio.create_task, self._resolve_ticker(key, market)
            )

    async def _resolve_ticker(self, key: str, market: MarketState) -> None:
        """Background ticker resolution. Non-blocking."""
        try:
            ticker, yes_side = await self.ticker_builder.build(market, label_index=0)
            if ticker and yes_side is not None:
                self.order_book.register_ticker(ticker, key, yes_side)
                self._sub_buffer.append(ticker)
                logger.debug(f"Ticker resolved: {key} -> {ticker}")

            if market.market_type != "moneyline":
                return

            ticker2, yes_side2 = await self.ticker_builder.build(market, label_index=1)
            if ticker2 and yes_side2 is not None:
                self.order_book.register_ticker(ticker2, key, yes_side2)
                self._sub_buffer.append(ticker2)
                logger.debug(f"Ticker resolved (label_1): {key} -> {ticker2}")
        except Exception as e:
            logger.warning(f"Ticker resolution failed for {key}: {e}")
        finally:
            self._resolved_tickers.add(key)
            self._pending_tickers.discard(key)

    async def _run_sub_flush(self) -> None:
        """Flush subscription buffer every SUB_FLUSH_INTERVAL seconds."""
        while self._running:
            await asyncio.sleep(SUB_FLUSH_INTERVAL)
            await self._flush_sub_buffer()

    async def _flush_sub_buffer(self) -> None:
        """Send buffered tickers to Kalshi WS as a single batch."""
        if not self._sub_buffer:
            return
        batch = self._sub_buffer[:]
        self._sub_buffer.clear()
        await self.kalshi_ws.subscribe(batch)
        logger.info(f"Flushed {len(batch)} ticker subscriptions")

    # =========================================================================
    # Snapshot cache
    # =========================================================================

    async def _run_snapshot_rebuild(self) -> None:
        """Rebuild snapshot cache periodically for instant client delivery."""
        while self._running:
            await asyncio.sleep(SNAPSHOT_REBUILD_INTERVAL)
            try:
                self.order_book.rebuild_snapshot()
            except Exception as e:
                logger.error(f"Snapshot rebuild failed: {e}")

    # =========================================================================
    # Persistence (OrderBook snapshot save/load to disk)
    # =========================================================================

    async def _run_persistence(self) -> None:
        """Save OrderBook snapshot to disk every 60s."""
        while self._running:
            await asyncio.sleep(PERSISTENCE_INTERVAL)
            try:
                await self._save_snapshot()
            except Exception as e:
                logger.error(f"Snapshot save failed: {e}")

    async def _save_snapshot(self) -> None:
        """Save OrderBook state to disk. Atomic write (temp → rename)."""
        snapshot = {}
        for sport_data in self.order_book._snapshot_cache.values():
            snapshot.update(sport_data)
        if not snapshot:
            return

        SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
        temp = SNAPSHOT_PATH.with_suffix(".tmp")

        temp.write_bytes(orjson.dumps(snapshot, option=orjson.OPT_SERIALIZE_NUMPY))
        temp.rename(SNAPSHOT_PATH)

        logger.debug(f"Snapshot saved: {len(snapshot)} markets")

    async def _load_snapshot(self) -> None:
        """Load OrderBook state from disk on startup."""
        if not SNAPSHOT_PATH.exists():
            logger.info("No snapshot found, starting fresh")
            return

        try:
            snapshot = orjson.loads(SNAPSHOT_PATH.read_bytes())
            self.order_book.load_snapshot(snapshot)
            logger.info(f"Snapshot loaded: {len(snapshot)} markets")
        except Exception as e:
            logger.warning(f"Failed to load snapshot: {e}")

    # =========================================================================
    # Maintenance
    # =========================================================================

    async def _run_maintenance(self) -> None:
        """Hourly cleanup: prune stale markets, clean discovery caches."""
        while self._running:
            try:
                count, pruned_tickers, pruned_keys = self.order_book.prune(
                    max_age_seconds=STALE_MARKET_AGE,
                    live_max_age_seconds=LIVE_GAME_STALE_MARKET_AGE,
                )
                logger.info(f"Maintenance: pruned {count} stale markets")

                if pruned_tickers:
                    await self.kalshi_ws.unsubscribe(pruned_tickers)

                self._resolved_tickers -= pruned_keys
                self._pending_tickers -= pruned_keys

                self.ticker_builder.team_directory.cleanup_cache()
                self.ticker_builder.player_directory.cleanup_cache()

            except Exception as e:
                logger.exception(f"Maintenance loop error: {e}")
            await asyncio.sleep(MAINTENANCE_INTERVAL)
