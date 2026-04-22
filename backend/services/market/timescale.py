"""Asyncpg access and schema bootstrap for TimescaleDB persistence.

Shared by OddsHistory (odds_ticks) and PBPEventStore (play_events).
Module is named ``timescale`` rather than ``history_db`` because it's
no longer tied to a history-service concept.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import asyncpg
from dotenv import load_dotenv

from utils.logger import get_logger

logger = get_logger("Timescale")

load_dotenv()

HISTORY_DATABASE_URL_ENV = "HISTORY_DATABASE_URL"

_pool: asyncpg.Pool | None = None
_schema_ready = False

EXCHANGE_BOOKS = frozenset({"kalshi", "polymarket"})
FAIR_DB_NAME = "fair"

SCHEMA_SQL: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS games (
        event_id      TEXT PRIMARY KEY,
        sport         TEXT NOT NULL,
        home_team     TEXT NOT NULL,
        away_team     TEXT NOT NULL,
        commence_time TIMESTAMPTZ,
        game_label    TEXT NOT NULL,
        created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS book_registry (
        id           SMALLINT PRIMARY KEY,
        name         TEXT NOT NULL UNIQUE,
        is_exchange  BOOLEAN NOT NULL DEFAULT false,
        is_synthetic BOOLEAN NOT NULL DEFAULT false
    )
    """,
    """
    INSERT INTO book_registry (id, name, is_exchange, is_synthetic)
    VALUES (0, 'fair', false, true)
    ON CONFLICT (id) DO UPDATE SET
        name = EXCLUDED.name,
        is_exchange = EXCLUDED.is_exchange,
        is_synthetic = EXCLUDED.is_synthetic
    """,
    """
    CREATE TABLE IF NOT EXISTS market_meta (
        market_key  TEXT PRIMARY KEY,
        event_id    TEXT NOT NULL REFERENCES games(event_id),
        sport       TEXT NOT NULL,
        market_type TEXT NOT NULL,
        outcomes    JSONB NOT NULL,
        line        REAL,
        player      TEXT,
        period      TEXT NOT NULL DEFAULT 'full',
        created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_meta_event ON market_meta (event_id)",
    """
    CREATE INDEX IF NOT EXISTS idx_meta_sport_type
    ON market_meta (sport, market_type)
    """,
    """
    CREATE TABLE IF NOT EXISTS odds_ticks (
        ts          TIMESTAMPTZ NOT NULL,
        market_key  TEXT NOT NULL,
        book_id     SMALLINT NOT NULL REFERENCES book_registry(id),
        outcome_id  SMALLINT NOT NULL,
        odds        REAL NOT NULL,
        meta        JSONB
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS pbp_dedup (
        provider_event_key TEXT PRIMARY KEY,
        content_hash       TEXT NOT NULL,
        first_seen_ts      TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS play_events (
        ts                 TIMESTAMPTZ NOT NULL,
        wall_clock         TIMESTAMPTZ,
        provider_event_key TEXT NOT NULL,
        content_hash       TEXT NOT NULL,
        event_id           TEXT NOT NULL REFERENCES games(event_id),
        sport              TEXT NOT NULL,
        period             SMALLINT NOT NULL,
        clock              TEXT,
        sequence           SMALLINT NOT NULL DEFAULT 0,
        score_home         SMALLINT NOT NULL,
        score_away         SMALLINT NOT NULL,
        event_type         TEXT NOT NULL,
        player_id          TEXT,
        player             TEXT,
        team               TEXT,
        description        TEXT,
        details            JSONB
    )
    """,
)

POST_HYPERTABLE_SQL: tuple[str, ...] = (
    """
    SELECT create_hypertable(
        'odds_ticks',
        'ts',
        if_not_exists => TRUE,
        chunk_time_interval => INTERVAL '4 hours'
    )
    """,
    """
    SELECT create_hypertable(
        'play_events',
        'ts',
        if_not_exists => TRUE,
        chunk_time_interval => INTERVAL '1 week'
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_odds_market_ts ON odds_ticks (market_key, ts DESC)",
    "CREATE INDEX IF NOT EXISTS idx_odds_book_ts ON odds_ticks (book_id, ts DESC)",
    "CREATE INDEX IF NOT EXISTS idx_pbp_event_ts ON play_events (event_id, ts DESC)",
    "CREATE INDEX IF NOT EXISTS idx_pbp_sport_ts ON play_events (sport, ts DESC)",
)


class HistoryDatabaseNotConfigured(RuntimeError):
    """Raised when persistence is enabled without a DSN."""


def history_database_url() -> str | None:
    """Return the Timescale DSN, normalized for asyncpg."""
    url = os.getenv(HISTORY_DATABASE_URL_ENV)
    if not url:
        return None
    return url.replace("postgresql+asyncpg://", "postgresql://")


def is_history_db_configured() -> bool:
    return history_database_url() is not None


async def get_history_pool() -> asyncpg.Pool:
    """Return a process-wide asyncpg pool."""
    global _pool
    if _pool is not None:
        return _pool

    dsn = history_database_url()
    if not dsn:
        raise HistoryDatabaseNotConfigured(
            f"Set {HISTORY_DATABASE_URL_ENV} to enable history persistence"
        )

    _pool = await asyncpg.create_pool(
        dsn=dsn,
        min_size=1,
        max_size=4,
        command_timeout=60,
    )
    return _pool


async def close_history_pool() -> None:
    global _pool, _schema_ready
    if _pool is not None:
        await _pool.close()
    _pool = None
    _schema_ready = False


async def init_history_schema() -> None:
    """Create the Timescale schema. Idempotent."""
    global _schema_ready
    if _schema_ready:
        return

    pool = await get_history_pool()
    async with pool.acquire() as conn:
        await conn.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
        has_timescale = await conn.fetchval(
            "SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'timescaledb')"
        )
        if not has_timescale:
            raise RuntimeError("TimescaleDB extension is required")

        for sql in SCHEMA_SQL:
            await conn.execute(sql)
        for sql in POST_HYPERTABLE_SQL:
            await conn.execute(sql)

    _schema_ready = True
    logger.info("Timescale schema ready")


def epoch_to_utc(ts: float) -> datetime:
    return datetime.fromtimestamp(ts, tz=timezone.utc)


def parse_datetime(value: Any) -> datetime | None:
    """Parse datetimes from provider strings or epoch seconds."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, int | float):
        return epoch_to_utc(float(value))
    elif isinstance(value, str):
        raw = value.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            return None
    else:
        return None

    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)
