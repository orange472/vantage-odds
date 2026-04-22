"""SQLAlchemy database models for the Spartan betting platform.

This module defines the database schema for:
    - ChatMessage: AI agent conversation history
    - TelemetrySpan/Aggregate: Performance monitoring
    - BookRegistry: Book name ↔ integer mapping for odds history
    - MarketMeta: Static market metadata for odds history
    - OddsTick: Individual odds change events with optional exchange metadata
"""

from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from database.db import Base

# =============================================================================
# AI Agent Models
# =============================================================================


class ChatMessage(Base):
    """Stores AI agent conversation messages for history/context."""

    __tablename__ = "chat_messages"

    id = Column(UUID(as_uuid=False), primary_key=True)
    bet_id = Column(String, index=True)
    user_id = Column(UUID(as_uuid=False), index=True)
    role = Column(String, nullable=False)  # "user", "assistant", "system"
    content = Column(String, nullable=False)
    is_error = Column(Boolean, default=False)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)


# =============================================================================
# Telemetry Models
# =============================================================================


class TelemetrySpan(Base):
    """Unified telemetry record for operation tracing.

    One row per operation with bundled metrics for efficient storage
    and querying. Replaces separate metric and event tables.
    """

    __tablename__ = "telemetry_spans"

    id = Column(Integer, primary_key=True, autoincrement=True)
    trace_id = Column(String(36), nullable=True, index=True)

    # What
    component = Column(String(50), index=True)
    operation = Column(String(100), index=True)

    # When
    timestamp = Column(DateTime, default=datetime.utcnow, index=True)
    duration_ms = Column(Float, nullable=True)

    # Outcome
    status = Column(String(20), index=True)  # "ok", "error", "timeout"
    error_type = Column(String(100), nullable=True, index=True)
    error_message = Column(String(500), nullable=True)

    # Bundled metrics (key improvement: multiple metrics in one row)
    metrics = Column(JSONB, nullable=True)

    # Context
    tags = Column(JSONB, nullable=True)
    batch_id = Column(String(36), nullable=True, index=True)

    __table_args__ = (
        Index("idx_spans_comp_op_time", component, operation, timestamp),
        Index("idx_spans_status", status, timestamp),
        Index("idx_spans_metrics", metrics, postgresql_using="gin"),
        Index("idx_spans_tags", tags, postgresql_using="gin"),
    )


class TelemetryAggregate(Base):
    """Pre-aggregated metrics for dashboard queries.

    Populated by scheduled aggregation jobs to enable fast
    time-series queries without scanning raw spans.
    """

    __tablename__ = "telemetry_aggregates"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Time bucket
    bucket_start = Column(DateTime, index=True)
    bucket_size = Column(String(10))  # "hour", "day"

    # Dimensions
    component = Column(String(50), index=True)
    operation = Column(String(100), index=True)

    # Counts
    total_count = Column(Integer)
    error_count = Column(Integer)

    # Latency percentiles
    p50_ms = Column(Float, nullable=True)
    p95_ms = Column(Float, nullable=True)
    p99_ms = Column(Float, nullable=True)

    # Custom aggregates (extensible)
    aggregates = Column(JSONB, nullable=True)

    __table_args__ = (
        UniqueConstraint(
            "bucket_start",
            "bucket_size",
            "component",
            "operation",
            name="uq_telemetry_agg_bucket",
        ),
        Index("idx_agg_lookup", component, operation, bucket_start),
    )


# =============================================================================
# Odds History Models
# =============================================================================


class BookRegistryEntry(Base):
    """Persistent book name ↔ integer mapping.

    Append-only table (~30 rows). Loaded on startup by BookRegistry.
    """

    __tablename__ = "book_registry"

    id = Column(Integer, primary_key=True)
    name = Column(String(30), nullable=False, unique=True)


class MarketMeta(Base):
    """Static metadata for a market. One row per market_key.

    Provides label resolution for odds_ticks side 0/1 values.
    Upserted on first history flush for each market.
    """

    __tablename__ = "market_meta"

    market_key = Column(String, primary_key=True)
    sport = Column(String, nullable=False, index=True)
    event_id = Column(String, nullable=False)
    label_0 = Column(String, nullable=False)
    label_1 = Column(String, nullable=False)
    home_team = Column(String, nullable=True)
    away_team = Column(String, nullable=True)
    commence_time = Column(String, nullable=True)
    market_type = Column(String, nullable=False)
    line = Column(Float, nullable=True)
    player = Column(String, nullable=True)
    period = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow)


class OddsTick(Base):
    """Individual odds change event.

    book_id: references book_registry.id (or 0 for fair odds sentinel)
    side: 0/1 meaning resolved via market_meta.label_0/label_1

    Fair odds are stored as regular rows with book_id=0:
        - One row per side (side=0 for fair_odds_0, side=1 for fair_odds_1)
        - Query fair odds: WHERE book_id = 0
        - Query book odds: WHERE book_id != 0

    meta: JSONB for exchange-specific depth data (nullable).
        e.g. {"volume": 50000, "open_interest": 12000, "yes_bid": 63.0, "yes_ask": 67.0}
        NULL for sportsbook ticks (zero storage overhead).
    """

    __tablename__ = "odds_ticks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_key = Column(String, nullable=False)
    book_id = Column(Integer, nullable=False)  # 0 = fair odds sentinel
    side = Column(Integer, nullable=False)
    odds = Column(Float, nullable=False)
    ts = Column(Float, nullable=False)
    meta = Column(JSONB, nullable=True)  # Exchange depth (Kalshi, etc.)

    __table_args__ = (
        Index("idx_ticks_market_ts", "market_key", "ts"),
        Index("idx_ticks_market_book", "market_key", "book_id"),
        Index(
            "idx_ticks_fair",
            "market_key",
            "ts",
            postgresql_where="book_id = 0",
        ),
    )


# =============================================================================
# Play-by-Play Models
# =============================================================================


class PlayEventRecord(Base):
    """Normalized play-by-play event.

    Sport-specific data stored in ``details`` JSONB.
    Dedup via ``content_hash`` unique constraint — hash
    is computed from provider-side fields so reconnect
    replays are idempotent.
    """

    __tablename__ = "play_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    event_id = Column(String, nullable=False)
    provider = Column(String(20), nullable=False)
    sport = Column(String(10), nullable=False)
    game_label = Column(String, nullable=False)
    ts = Column(Float, nullable=False)
    period = Column(Integer, nullable=False)
    clock = Column(String(10), nullable=True)
    score_home = Column(Integer, nullable=False)
    score_away = Column(Integer, nullable=False)
    play_type = Column(String(50), nullable=False)
    description = Column(String, nullable=True)
    stream = Column(Integer, nullable=False)
    action_id = Column(String, nullable=True)
    content_hash = Column(String(32), nullable=False)
    details = Column(JSONB, nullable=True)

    __table_args__ = (
        Index("idx_pbp_event_ts", "event_id", "ts"),
        Index("idx_pbp_sport_ts", "sport", "ts"),
        UniqueConstraint("content_hash", name="uq_pbp_dedup"),
    )
