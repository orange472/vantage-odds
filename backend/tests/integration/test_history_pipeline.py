"""Integration tests for the Timescale persistence bridge.

These tests require ``HISTORY_DATABASE_URL`` and exercise the same asyncpg
schema/COPY path used by the live worker. They are skipped in environments
without a configured history database.
"""

from __future__ import annotations

import asyncio
import os
from uuid import uuid4

import pytest
import pytest_asyncio

from schemas.pbp import PlayEvent
from services.market.book_registry import BookRegistry
from services.market.odds_history import OddsHistory
from services.market.persistence_types import FAIR_BOOK
from services.market.timescale import (
    close_history_pool,
    get_history_pool,
    init_history_schema,
    is_history_db_configured,
)
from services.pbp.store import PBPStore

pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def history_db():
    if not os.getenv("HISTORY_DATABASE_URL") or not is_history_db_configured():
        pytest.skip("HISTORY_DATABASE_URL not configured")

    prefix = f"pytest_{uuid4().hex}"
    await init_history_schema()
    await _cleanup(prefix)
    BookRegistry.reset_for_testing()

    try:
        yield prefix
    finally:
        await _cleanup(prefix)
        await close_history_pool()
        BookRegistry.reset_for_testing()


async def _cleanup(prefix: str) -> None:
    pool = await get_history_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "DELETE FROM odds_ticks WHERE market_key LIKE $1", f"{prefix}%"
        )
        await conn.execute(
            "DELETE FROM market_meta WHERE event_id LIKE $1", f"{prefix}%"
        )
        await conn.execute(
            "DELETE FROM play_events WHERE event_id LIKE $1", f"{prefix}%"
        )
        await conn.execute(
            "DELETE FROM pbp_dedup WHERE provider_event_key LIKE $1",
            f"bolt:{prefix}%",
        )
        await conn.execute("DELETE FROM games WHERE event_id LIKE $1", f"{prefix}%")


async def test_schema_and_book_registry_fair_row(history_db):
    registry = await BookRegistry.load()
    book_name = f"{history_db}_book"
    book_id = registry.register(book_name)

    await registry.persist()

    pool = await get_history_pool()
    async with pool.acquire() as conn:
        fair = await conn.fetchrow(
            """
            SELECT id, name, is_exchange, is_synthetic
            FROM book_registry
            WHERE id = 0
            """
        )
        book = await conn.fetchrow(
            """
            SELECT id, name, is_exchange, is_synthetic
            FROM book_registry
            WHERE name = $1
            """,
            book_name,
        )

    assert registry.name(0) == FAIR_BOOK
    assert dict(fair) == {
        "id": 0,
        "name": "fair",
        "is_exchange": False,
        "is_synthetic": True,
    }
    assert dict(book) == {
        "id": book_id,
        "name": book_name,
        "is_exchange": False,
        "is_synthetic": False,
    }


async def test_odds_copy_persists_games_meta_and_ticks(history_db):
    event_id = f"{history_db}_game"
    market_key = f"{event_id}:moneyline"
    book_name = f"{history_db}_draftkings"
    ts = 1_776_207_600.0

    registry = await BookRegistry.load()
    loop = asyncio.get_running_loop()

    def meta_provider(key: str) -> dict | None:
        return {
            "market_key": key,
            "sport": "NBA",
            "event_id": event_id,
            "label_0": "Knicks",
            "label_1": "Nets",
            "home_team": "Knicks",
            "away_team": "Nets",
            "commence_time": "2026-04-14T23:00:00Z",
            "market_type": "moneyline",
            "line": None,
            "player": None,
            "period": None,
        }

    history = OddsHistory(
        registry=registry,
        meta_provider=meta_provider,
        loop=loop,
        capacity=8,
    )

    history.record(market_key, book_name, 0, 1.91, ts, meta={"source": "pytest"})
    history.record(market_key, FAIR_BOOK, 1, 2.05, ts + 1)
    assert history.flush_active_buffers() == 2
    await history.drain()
    snapshot = await history.get_snapshot([market_key], ts - 1, ts + 2)

    pool = await get_history_pool()
    async with pool.acquire() as conn:
        game = await conn.fetchrow(
            "SELECT event_id, sport, home_team, away_team FROM games WHERE event_id = $1",
            event_id,
        )
        meta = await conn.fetchrow(
            """
            SELECT event_id, sport, market_type, outcomes::text, period
            FROM market_meta
            WHERE market_key = $1
            """,
            market_key,
        )
        ticks = await conn.fetch(
            """
            SELECT market_key, book_id, outcome_id, odds, meta::text
            FROM odds_ticks
            WHERE market_key = $1
            ORDER BY ts
            """,
            market_key,
        )

    assert dict(game) == {
        "event_id": event_id,
        "sport": "NBA",
        "home_team": "Knicks",
        "away_team": "Nets",
    }
    assert dict(meta) == {
        "event_id": event_id,
        "sport": "NBA",
        "market_type": "moneyline",
        "outcomes": (
            '[{"label": "Knicks", "normalized_label": "knicks"}, '
            '{"label": "Nets", "normalized_label": "nets"}]'
        ),
        "period": "full",
    }
    assert len(ticks) == 2
    assert ticks[0]["market_key"] == market_key
    assert ticks[0]["outcome_id"] == 0
    assert ticks[0]["odds"] == pytest.approx(1.91)
    assert ticks[0]["meta"] == '{"source": "pytest"}'
    assert ticks[1]["book_id"] == 0
    assert ticks[1]["outcome_id"] == 1
    assert ticks[1]["odds"] == pytest.approx(2.05)
    assert len(snapshot) == 2
    assert snapshot[0]["market_key"] == market_key
    assert snapshot[0]["book"] == book_name
    assert snapshot[0]["side"] == 0
    assert snapshot[0]["odds"] == pytest.approx(1.91)
    assert snapshot[0]["ts"] == ts
    assert snapshot[1]["market_key"] == market_key
    assert snapshot[1]["book"] == FAIR_BOOK
    assert snapshot[1]["side"] == 1
    assert snapshot[1]["odds"] == pytest.approx(2.05)
    assert snapshot[1]["ts"] == ts + 1


async def test_pbp_copy_staging_dedups_replayed_events(history_db):
    event_id = f"{history_db}_pbp"
    ts = 1_776_207_600.0
    store = PBPStore()
    event = PlayEvent(
        event_id=event_id,
        provider="bolt",
        sport="NBA",
        game_label="Knicks vs Nets, 2026-04-14, 23",
        timestamp=ts,
        period=1,
        clock="11:58",
        score_home=2,
        score_away=0,
        play_type="new_play",
        description="Made shot",
        stream=4,
        action_id="9001",
        content_hash=f"{history_db}_hash",
        details={
            "player": "Test Player",
            "team": "home",
            "home_team": "Knicks",
            "away_team": "Nets",
        },
    )

    store.record(event)
    store.record(event)
    inserted = await store.drain()

    pool = await get_history_pool()
    async with pool.acquire() as conn:
        events = await conn.fetch(
            """
            SELECT provider_event_key, content_hash, player, team, details::text
            FROM play_events
            WHERE event_id = $1
            """,
            event_id,
        )
        dedup_count = await conn.fetchval(
            """
            SELECT count(*)
            FROM pbp_dedup
            WHERE provider_event_key = $1
            """,
            f"bolt:{event_id}:4:9001",
        )

    assert inserted == 1
    assert len(events) == 1
    assert events[0]["provider_event_key"] == f"bolt:{event_id}:4:9001"
    assert events[0]["content_hash"] == f"{history_db}_hash"
    assert events[0]["player"] == "Test Player"
    assert events[0]["team"] == "home"
    assert dedup_count == 1
