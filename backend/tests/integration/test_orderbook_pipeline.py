"""Pipeline integration test — full profiled replay of cached Bolt Odds data.

Loads cached Bolt Odds messages and replays them through the entire pipeline:
  Bolt JSON → parse → OrderBook → compute → broadcast build → snapshot

Outputs a per-phase timing table, pyinstrument profile tree, and HTML flamegraph.

Usage:
    cd backend
    USE_CACHED=1 python -m pytest tests/integration/test_pipeline.py -v -s

Set USE_CACHED=1 to skip live WebSocket ingestion (recommended for profiling).
Without it and with BOLT_ODDS_API_KEY set, the test collects live data first.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any

import orjson
import pytest

from clients.bolt.odds.parser import parse_bolt_message
from services.market.market_state import MarketState
from services.market.order_book import OrderBook
from services.market.types import ComputeResult

# =============================================================================
# Constants & Helpers
# =============================================================================

BOLT_ODDS_CACHE_DIR = Path(__file__).parent.parent / "data" / "bolt_odds"
PROFILE_HTML = Path(__file__).parent.parent / "data" / "profiling" / "output.html"


def _load_cached_messages() -> list[dict] | None:
    """Load most recent non-empty cached Bolt data."""
    if not BOLT_ODDS_CACHE_DIR.exists():
        return None
    for path in sorted(BOLT_ODDS_CACHE_DIR.glob("bolt_odds_live_*.json"), reverse=True):
        if path.stat().st_size > 10:
            with open(path) as f:
                msgs = json.load(f)
            if msgs:
                return msgs
    return None


def _save_cached_messages(messages: list[dict]) -> Path:
    """Save live data to bolt_odds cache directory."""
    BOLT_ODDS_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    ts_str = time.strftime("%Y%m%d_%H%M%S")
    path = BOLT_ODDS_CACHE_DIR / f"bolt_odds_live_{ts_str}.json"
    with open(path, "w") as f:
        json.dump(messages, f)
    return path


def _ingest_cached_or_live() -> list[dict]:
    """Return cached messages, or collect live if API key is set."""
    use_cached = os.getenv("USE_CACHED", "").strip() == "1"
    api_key = os.getenv("BOLT_ODDS_API_KEY")

    if use_cached or not api_key:
        msgs = _load_cached_messages()
        if not msgs:
            pytest.skip(f"No cached data in {BOLT_ODDS_CACHE_DIR}")
        return msgs

    # Live collection (only runs if API key is set and USE_CACHED is not 1)
    from clients.bolt.odds.client import BoltOddsClient

    messages: list[dict] = []

    async def _collect() -> list[dict]:
        async def on_message(data: dict) -> None:
            messages.append(data)

        client = BoltOddsClient(api_key=api_key, sports=["NBA"])
        task = asyncio.create_task(client.connect(on_message=on_message))
        try:
            connected = await client.wait_until_connected(timeout=10.0)
            assert connected, "Failed to connect to Bolt Odds"
            for _ in range(30):
                await asyncio.sleep(0.5)
                if sum(1 for m in messages if m.get("action") == "line_update") >= 200:
                    break
        finally:
            await client.close()
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        return messages

    result = asyncio.get_event_loop().run_until_complete(_collect())
    _save_cached_messages(result)
    return result


def _build_broadcast_msg(key: str, market: MarketState, result: ComputeResult) -> bytes:
    """Simulate the broadcast serialization path from worker._broadcast_update."""
    msg: dict[str, Any] = {
        "type": "update",
        "key": key,
        "freshest_ts": market.freshness[0],
        "fair_odds_0": result.fair_odds_0,
        "fair_odds_1": result.fair_odds_1,
        "offers": market.serialize_offers(),
        "arbitrages": result.serialize_arbs(),
        "kalshi": market.kalshi.to_dict(),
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
    }
    return orjson.dumps(msg, option=orjson.OPT_SERIALIZE_NUMPY)


# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture(scope="module")
def raw_messages() -> list[dict]:
    return _ingest_cached_or_live()


@pytest.fixture(scope="module")
def orderbook(raw_messages: list[dict]) -> OrderBook:
    book = OrderBook()
    ts = time.time()
    for msg in raw_messages:
        book.process_data(msg, parse_bolt_message, ts)
    return book


# =============================================================================
# Pipeline Profile — single test covering every phase
# =============================================================================


class TestPipelineProfile:
    """Full pipeline profile: parse -> OrderBook -> compute -> broadcast -> snapshot."""

    def test_full_pipeline(self, raw_messages: list[dict]):
        from pyinstrument import Profiler

        from services.market.compute import warm_up_jit

        warm_up_jit()

        book = OrderBook()
        ts = time.time()
        broadcast_count = 0
        broadcast_bytes = 0

        def on_update(key: str, market: MarketState, result: ComputeResult) -> None:
            nonlocal broadcast_count, broadcast_bytes
            payload = _build_broadcast_msg(key, market, result)
            broadcast_count += 1
            broadcast_bytes += len(payload)

        book.set_update_callback(on_update)

        # ── Profile the full pipeline ──
        profiler = Profiler()
        profiler.start()

        t0 = time.perf_counter()
        for msg in raw_messages:
            book.process_data(msg, parse_bolt_message, ts)
        t_process = time.perf_counter() - t0

        t1 = time.perf_counter()
        book.rebuild_snapshot()
        t_snapshot = time.perf_counter() - t1

        profiler.stop()

        # ── Collect metrics ──
        n_msgs = len(raw_messages)
        n_markets = len(book)
        per_msg_us = (t_process / n_msgs * 1_000_000) if n_msgs else 0

        snapshot, _ = book.get_market_snapshot("basketball_nba")
        if not snapshot:
            # Try without sport prefix
            for sport_key in book._snapshot_cache:
                snapshot = book._snapshot_cache[sport_key]
                break

        arb_count = (
            sum(len(m["arbitrages"]) for m in snapshot.values()) if snapshot else 0
        )
        books_per_market = (
            [len(m["offers"]) for m in snapshot.values()] if snapshot else []
        )
        avg_books = (
            sum(books_per_market) / len(books_per_market) if books_per_market else 0
        )

        # ── Report ──
        print(f"""
{"═" * 72}
  PIPELINE PROFILE  ({n_msgs:,} messages)
{"═" * 72}
  process_data     │ {t_process * 1000:>8.1f} ms  │ {per_msg_us:>6.1f} µs/msg  │ budget: 8,200 µs
  rebuild_snapshot │ {t_snapshot * 1000:>8.1f} ms  │ {n_markets:,} markets
  broadcasts built │ {broadcast_count:>8,}     │ {broadcast_bytes / 1024:>6.1f} KB serialized
  markets          │ {n_markets:>8,}     │ {avg_books:.1f} books/mkt  │ {arb_count} arbs
{"═" * 72}""")

        # Profile tree
        print(profiler.output_text(unicode=True, color=False))

        # HTML flamegraph
        PROFILE_HTML.parent.mkdir(parents=True, exist_ok=True)
        PROFILE_HTML.write_text(profiler.output_html())
        print(f"  HTML flamegraph → {PROFILE_HTML}")

        # Sanity checks
        assert n_markets > 0, "No markets produced"
        assert broadcast_count > 0, "No broadcasts fired"


# =============================================================================
# Validation — correctness checks on the OrderBook
# =============================================================================


class TestOrderBookValidation:
    """Verify OrderBook correctness after replay."""

    def test_markets_have_two_labels(self, orderbook: OrderBook):
        for sport_data in orderbook._snapshot_cache.values():
            for key, data in sport_data.items():
                assert data["label_0"], f"Missing label_0 in {key}"
                assert data["label_1"], f"Missing label_1 in {key}"
                assert data["label_0"] != data["label_1"], f"Dup labels in {key}"

    def test_fair_odds_sum_to_one(self, orderbook: OrderBook):
        orderbook.rebuild_snapshot()
        for sport_data in orderbook._snapshot_cache.values():
            for key, data in sport_data.items():
                if data["fair_odds_0"] == 0.0:
                    continue  # No fair odds (arb-only market)
                implied = (1 / data["fair_odds_0"]) + (1 / data["fair_odds_1"])
                assert 0.999 < implied < 1.001, f"Vig in {key}: {implied:.6f}"

    def test_arbitrage_math(self, orderbook: OrderBook):
        orderbook.rebuild_snapshot()
        for sport_data in orderbook._snapshot_cache.values():
            for key, data in sport_data.items():
                offers = data["offers"]
                for arb in data["arbitrages"]:
                    o0 = offers[arb["i"]]["odds_0"]
                    o1 = offers[arb["j"]]["odds_1"]
                    if o0 <= 1.0 or o1 <= 1.0:
                        continue  # Incomplete book side
                    computed = (1 / (1 / o0 + 1 / o1) - 1) * 100
                    assert abs(computed - arb["pct"]) < 0.01, f"Math wrong: {key}"

    def test_offers_have_distinct_books(self, orderbook: OrderBook):
        orderbook.rebuild_snapshot()
        for sport_data in orderbook._snapshot_cache.values():
            for key, data in sport_data.items():
                books = [o["book"] for o in data["offers"]]
                assert len(books) == len(set(books)), f"Dup books in {key}"

    def test_snapshot_roundtrip(self, orderbook: OrderBook):
        orderbook.rebuild_snapshot()
        for sport, sport_data in orderbook._snapshot_cache.items():
            book2 = OrderBook()
            book2.load_snapshot(sport_data)
            # get_market_snapshot excludes no-fair-odds markets (market feed only)
            snap2, _ = book2.get_market_snapshot(sport)
            fair_keys = {k for k, v in sport_data.items() if v["fair_odds_0"] > 0}
            assert fair_keys == set(snap2.keys())
            for key in fair_keys:
                assert sport_data[key]["fair_odds_0"] == snap2[key]["fair_odds_0"]

    def test_snapshot_serializable(self, orderbook: OrderBook):
        orderbook.rebuild_snapshot()
        for sport_data in orderbook._snapshot_cache.values():
            assert len(json.dumps(sport_data)) > 0
