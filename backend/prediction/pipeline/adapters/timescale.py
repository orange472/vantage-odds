"""Read-only Timescale projection adapters for prediction backtests."""

from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext
from importlib import import_module
from pathlib import Path
from typing import Any, Literal, Protocol, cast

from prediction.backtesting.contracts import HistoricalBacktestConfigV1
from prediction.core.contracts.context import BookQuoteV1, MarketStateV1
from prediction.core.hashing.canonical import canonical_sha256, model_with_hash
from prediction.pipeline.adapters.envelopes import (
    EngineEventEnvelopeV1,
    SnapshotAtWatermarkV1,
)

PREDICTION_TIMESCALE_READONLY_DSN_ENV = "PREDICTION_TIMESCALE_READONLY_DSN"
HISTORY_DATABASE_URL_ENV = "HISTORY_DATABASE_URL"
LEGACY_ENGINE_CONTRACT_VERSION = "timescale_legacy_bridge.v1"
LEGACY_NORMALIZER_VERSION = "timescale_legacy_bridge.normalizer.v1"

SchemaShape = Literal["current_outcome_json", "legacy_side_labels"]
TimestampKind = Literal["timestamptz", "epoch_seconds"]
RejectedReason = Literal[
    "ambiguous_market_metadata",
    "invalid_odds",
    "missing_fair_odds",
    "missing_metadata",
    "missing_paired_side",
    "non_binary_market",
    "unknown_book_id",
]

_READ_PREFIXES = ("select", "with", "show")
_WRITE_PATTERN = re.compile(
    r"\b("
    r"alter|analyze|call|copy|create|delete|drop|grant|insert|merge|reindex|"
    r"truncate|update|vacuum"
    r")\b",
    re.IGNORECASE,
)
_EXCHANGE_NAMES = frozenset({"kalshi", "polymarket"})
_SYNTHETIC_NAMES = frozenset({"fair", "__fair__"})
_PAIRED_SIDES = {
    "home": "away",
    "away": "home",
    "over": "under",
    "under": "over",
    "yes": "no",
    "no": "yes",
}


class TimescaleAdapterError(ValueError):
    """Raised when a Timescale projection cannot be safely adapted."""


class TimescaleReadOnlyError(RuntimeError):
    """Raised when a Timescale read-only guard fails."""


class AsyncReadConnection(Protocol):
    """Small asyncpg-compatible subset used by the read-only adapter."""

    async def execute(self, query: str, *args: object) -> object:
        """Execute a transaction-control statement."""
        ...

    async def fetch(self, query: str, *args: object) -> Sequence[Mapping[str, object]]:
        """Fetch read-only query rows."""
        ...

    async def fetchval(self, query: str, *args: object) -> object:
        """Fetch one scalar query value."""
        ...


@dataclass(frozen=True, slots=True)
class TimescaleLegacySchemaV1:
    """Detected legacy bridge schema shape supported by the adapter."""

    shape: SchemaShape
    timestamp_kind: TimestampKind
    book_registry_has_flags: bool


@dataclass(frozen=True, slots=True)
class LegacyBookRow:
    """Book registry row used by the legacy projection."""

    book_id: int
    name: str
    is_exchange: bool
    is_synthetic: bool

    @property
    def normalized_name(self) -> str:
        """Return the normalized book name used for filters and tie-breaks."""
        return normalize_book_name(self.name)


@dataclass(frozen=True, slots=True)
class LegacyMarketMetaRow:
    """Market metadata row used to resolve binary sides."""

    market_key: str
    event_id: str
    sport: str
    market_type: str
    period: str
    labels: tuple[str, str]
    home_team: str | None
    away_team: str | None
    line: str | None
    commence_time_us: int | None = None


@dataclass(frozen=True, slots=True)
class LegacyOddsTickRow:
    """One legacy odds tick projected from Timescale."""

    market_key: str
    book_id: int
    outcome_index: int
    decimal_odds: str
    ts_us: int
    meta_hash: str | None = None


@dataclass(frozen=True, slots=True)
class ProjectedMarketSnapshot:
    """Point-in-time market snapshot projected from Timescale legacy rows."""

    snapshot: SnapshotAtWatermarkV1
    market_state: MarketStateV1
    offered_quotes: tuple[BookQuoteV1, ...]
    envelopes: tuple[EngineEventEnvelopeV1, ...]
    event_id: str
    market_key: str
    prediction_event_ts_us: int
    prediction_receive_watermark_us: int
    side_keys: tuple[str, str]
    market_type: str = ""
    market_period: str = ""
    line: str | None = None
    home_team: str | None = None
    away_team: str | None = None
    commence_time_us: int | None = None
    synthetic_book_ids: tuple[str, ...] = ()
    source_type: Literal["timescale_projection"] = "timescale_projection"
    evidence_grade: Literal["historical_legacy_approx"] = "historical_legacy_approx"
    ordering_quality: Literal["legacy_approx"] = "legacy_approx"
    quality_warnings: tuple[str, ...] = ()
    rejected_counts: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _GroupedTicks:
    """Grouped usable ticks plus source-row rejection counts."""

    ticks_by_market: dict[str, list[LegacyOddsTickRow]]
    rejected_counts_by_market: dict[str, dict[str, int]]


@dataclass(frozen=True, slots=True)
class _ProjectionInputs:
    """Inputs needed to assemble one projected snapshot contract."""

    market: LegacyMarketMetaRow
    side_keys: tuple[str, str]
    books: Mapping[int, LegacyBookRow]
    latest_ticks: Mapping[tuple[int, int], LegacyOddsTickRow]
    quotes: list[BookQuoteV1]
    fair: _FairInputs
    watermark_us: int
    rejected_counts: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class _SnapshotBuildInputs:
    """Inputs needed to build one snapshot at a legacy tick watermark."""

    market: LegacyMarketMetaRow
    side_keys: tuple[str, str]
    books: Mapping[int, LegacyBookRow]
    latest_ticks: Mapping[tuple[int, int], LegacyOddsTickRow]
    watermark_us: int
    rejected_counts: Mapping[str, int]


def prediction_timescale_dsn(*, allow_history_fallback: bool = False) -> str | None:
    """Return the prediction read-only DSN using the documented precedence."""
    _load_local_env_files()
    readonly = os.getenv(PREDICTION_TIMESCALE_READONLY_DSN_ENV)
    if readonly:
        return _normalize_dsn(readonly)
    if allow_history_fallback:
        history = os.getenv(HISTORY_DATABASE_URL_ENV)
        if history:
            return _normalize_dsn(history)
    return None


def normalize_book_name(name: str) -> str:
    """Normalize book names for filters without importing write-side services."""
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def detect_legacy_schema(
    columns: Mapping[str, Mapping[str, str]],
) -> TimescaleLegacySchemaV1:
    """Detect the supported legacy bridge schema shape from table columns."""
    _require_tables(columns)
    odds_columns = columns["odds_ticks"]
    meta_columns = columns["market_meta"]
    has_outcome_id = "outcome_id" in odds_columns
    has_side = "side" in odds_columns
    has_outcomes = "outcomes" in meta_columns
    has_labels = {"label_0", "label_1"}.issubset(meta_columns)
    if has_outcome_id and has_outcomes and not has_side and not has_labels:
        shape: SchemaShape = "current_outcome_json"
    elif has_side and has_labels and not has_outcome_id and not has_outcomes:
        shape = "legacy_side_labels"
    else:
        raise TimescaleAdapterError("unsupported legacy bridge schema shape")
    return TimescaleLegacySchemaV1(
        shape=shape,
        timestamp_kind=_timestamp_kind(odds_columns.get("ts", "")),
        book_registry_has_flags={
            "is_exchange",
            "is_synthetic",
        }.issubset(columns["book_registry"]),
    )


def assert_read_only_sql(query: str) -> None:
    """Reject SQL that is not an allowlisted read-only statement."""
    stripped = query.strip().lower()
    if not stripped.startswith(_READ_PREFIXES):
        raise TimescaleReadOnlyError("only read-only SQL statements are allowed")
    if _WRITE_PATTERN.search(_strip_sql_strings(stripped)):
        raise TimescaleReadOnlyError("write or DDL SQL is not allowed")


async def begin_verified_read_only(conn: AsyncReadConnection) -> None:
    """Start and verify a read-only transaction on a DB connection."""
    await conn.execute("BEGIN READ ONLY")
    value = await conn.fetchval("SELECT current_setting('transaction_read_only')")
    if str(value).lower() not in {"on", "true"}:
        raise TimescaleReadOnlyError("transaction_read_only was not enabled")


async def rollback_quietly(conn: AsyncReadConnection) -> None:
    """Rollback a transaction, preserving the original caller exception."""
    try:
        await conn.execute("ROLLBACK")
    except Exception:
        return


class TimescaleLegacyOddsSnapshotSource:
    """Read legacy Timescale odds rows and project smoke snapshots."""

    def __init__(self, dsn: str) -> None:
        """Store the read-only Timescale DSN."""
        self._dsn = _normalize_dsn(dsn)

    async def load_snapshots(
        self,
        config: HistoricalBacktestConfigV1,
    ) -> list[ProjectedMarketSnapshot]:
        """Load bounded legacy Timescale odds snapshots for one config."""
        asyncpg = cast(Any, import_module("asyncpg"))
        conn = await asyncpg.connect(dsn=self._dsn, statement_cache_size=0)
        try:
            await begin_verified_read_only(conn)
            schema = await _read_schema(conn)
            books = await _read_books(conn, schema)
            markets = await _read_markets(conn, schema, config)
            ticks = await _read_ticks(conn, schema, markets, config)
            await conn.execute("COMMIT")
        except Exception:
            await rollback_quietly(conn)
            raise
        finally:
            await conn.close()
        return LegacyOddsSnapshotBuilder(schema).build_snapshots(
            config=config,
            books=books,
            markets=markets,
            ticks=ticks,
        )


class LegacyOddsSnapshotBuilder:
    """Build point-in-time snapshots from already-read legacy rows."""

    def __init__(self, schema: TimescaleLegacySchemaV1) -> None:
        """Store the detected legacy schema for audit metadata."""
        self._schema = schema

    def build_snapshots(
        self,
        *,
        config: HistoricalBacktestConfigV1,
        books: Sequence[LegacyBookRow],
        markets: Sequence[LegacyMarketMetaRow],
        ticks: Sequence[LegacyOddsTickRow],
    ) -> list[ProjectedMarketSnapshot]:
        """Fold legacy ticks into deterministic snapshots."""
        _validate_legacy_config(config)
        book_by_id = {book.book_id: book for book in books}
        market_by_key = {market.market_key: market for market in markets}
        grouped = _group_ticks(ticks, market_by_key, book_by_id)
        snapshots: list[ProjectedMarketSnapshot] = []
        for market_key in sorted(grouped.ticks_by_market):
            market = market_by_key[market_key]
            try:
                side_keys = resolve_market_side_keys(market)
            except TimescaleAdapterError:
                grouped.rejected_counts_by_market.setdefault(market_key, {})
                _increment_rejection(
                    grouped.rejected_counts_by_market[market_key],
                    "ambiguous_market_metadata",
                )
                continue
            market_snapshots = self._market_snapshots(
                config=config,
                market=market,
                side_keys=side_keys,
                books=book_by_id,
                ticks=grouped.ticks_by_market[market_key],
                rejected_counts=grouped.rejected_counts_by_market.get(
                    market_key, {}
                ),
            )
            snapshots.extend(market_snapshots)
            if len(snapshots) >= config.max_snapshots:
                return snapshots[: config.max_snapshots]
        return snapshots

    def _market_snapshots(
        self,
        *,
        config: HistoricalBacktestConfigV1,
        market: LegacyMarketMetaRow,
        side_keys: tuple[str, str],
        books: Mapping[int, LegacyBookRow],
        ticks: Sequence[LegacyOddsTickRow],
        rejected_counts: Mapping[str, int],
    ) -> list[ProjectedMarketSnapshot]:
        """Build all scheduled snapshots for one market."""
        latest: dict[tuple[int, int], LegacyOddsTickRow] = {}
        snapshots: list[ProjectedMarketSnapshot] = []
        for watermark_us, batch in _tick_batches(ticks):
            if len(snapshots) >= config.max_snapshots:
                break
            _apply_tick_batch(latest, batch)
            snapshot = self._build_snapshot_at_tick(
                _SnapshotBuildInputs(
                    market=market,
                    side_keys=side_keys,
                    books=books,
                    latest_ticks=latest,
                    watermark_us=watermark_us,
                    rejected_counts=rejected_counts,
                )
            )
            if snapshot is not None:
                snapshots.append(snapshot)
        return snapshots

    def _build_snapshot_at_tick(
        self,
        inputs: _SnapshotBuildInputs,
    ) -> ProjectedMarketSnapshot | None:
        """Build one point-in-time snapshot from latest ticks."""
        latest_by_book = _latest_complete_book_ticks(inputs.latest_ticks)
        fair = _compute_fair_state_inputs(latest_by_book, inputs.books)
        if fair is None:
            return None
        quotes = _book_quotes(
            market=inputs.market,
            side_keys=inputs.side_keys,
            books=inputs.books,
            latest_ticks=inputs.latest_ticks,
        )
        if not quotes:
            return None
        return _projected_snapshot(
            _ProjectionInputs(
                market=inputs.market,
                side_keys=inputs.side_keys,
                books=inputs.books,
                latest_ticks=inputs.latest_ticks,
                quotes=quotes,
                fair=fair,
                watermark_us=inputs.watermark_us,
                rejected_counts=inputs.rejected_counts,
            )
        )


def _tick_batches(
    ticks: Sequence[LegacyOddsTickRow],
) -> list[tuple[int, list[LegacyOddsTickRow]]]:
    """Group ticks into complete timestamp batches."""
    grouped: dict[int, list[LegacyOddsTickRow]] = defaultdict(list)
    for tick in ticks:
        grouped[tick.ts_us].append(tick)
    return [
        (
            watermark_us,
            sorted(batch, key=lambda item: (item.book_id, item.outcome_index)),
        )
        for watermark_us, batch in sorted(grouped.items())
    ]


def _apply_tick_batch(
    latest: dict[tuple[int, int], LegacyOddsTickRow],
    batch: Sequence[LegacyOddsTickRow],
) -> None:
    """Apply all ticks from one timestamp before snapshot construction."""
    for tick in batch:
        latest[(tick.book_id, tick.outcome_index)] = tick


def _projected_snapshot(inputs: _ProjectionInputs) -> ProjectedMarketSnapshot:
    """Assemble projected snapshot contracts for one legacy watermark."""
    envelopes = tuple(
        _tick_envelope(inputs.market, inputs.side_keys, inputs.books[tick.book_id], tick)
        for tick in _ordered_latest_ticks(inputs.latest_ticks)
    )
    market_state = _market_state(
        market=inputs.market,
        side_keys=inputs.side_keys,
        quotes=inputs.quotes,
        fair=inputs.fair,
        watermark_us=inputs.watermark_us,
    )
    snapshot = _snapshot_at_watermark(
        market=inputs.market,
        market_state=market_state,
        envelopes=envelopes,
        watermark_us=inputs.watermark_us,
    )
    return ProjectedMarketSnapshot(
        snapshot=snapshot,
        market_state=market_state,
        offered_quotes=tuple(inputs.quotes),
        envelopes=envelopes,
        event_id=inputs.market.event_id,
        market_key=inputs.market.market_key,
        prediction_event_ts_us=inputs.watermark_us,
        prediction_receive_watermark_us=inputs.watermark_us,
        side_keys=inputs.side_keys,
        market_type=inputs.market.market_type,
        market_period=inputs.market.period,
        line=inputs.market.line,
        home_team=inputs.market.home_team,
        away_team=inputs.market.away_team,
        commence_time_us=inputs.market.commence_time_us,
        synthetic_book_ids=_synthetic_book_ids(inputs.books),
        quality_warnings=("legacy single timestamp used as event and receive time",),
        rejected_counts=dict(sorted(inputs.rejected_counts.items())),
    )


def _synthetic_book_ids(books: Mapping[int, LegacyBookRow]) -> tuple[str, ...]:
    """Return normalized synthetic book ids for executable filtering."""
    return tuple(
        sorted(book.normalized_name for book in books.values() if book.is_synthetic)
    )


async def _read_schema(conn: AsyncReadConnection) -> TimescaleLegacySchemaV1:
    """Read and detect the supported legacy bridge schema."""
    rows = await _fetch_read_only(conn, _SCHEMA_SQL, ["odds_ticks", "market_meta", "book_registry"])
    columns: dict[str, dict[str, str]] = defaultdict(dict)
    for row in rows:
        table_name = str(row["table_name"])
        column_name = str(row["column_name"])
        columns[table_name][column_name] = str(row["data_type"])
    return detect_legacy_schema(columns)


async def _read_books(
    conn: AsyncReadConnection,
    schema: TimescaleLegacySchemaV1,
) -> list[LegacyBookRow]:
    """Read the book registry using the detected shape."""
    rows = await _fetch_read_only(
        conn,
        _BOOKS_WITH_FLAGS_SQL if schema.book_registry_has_flags else _BOOKS_BASIC_SQL,
    )
    books: list[LegacyBookRow] = []
    for row in rows:
        book_id = _int_value(row["id"])
        name = str(row["name"])
        normalized = normalize_book_name(name)
        if schema.book_registry_has_flags:
            is_exchange = bool(row["is_exchange"])
            is_synthetic = bool(row["is_synthetic"])
        else:
            is_exchange = normalized in _EXCHANGE_NAMES
            is_synthetic = book_id == 0 or normalized in _SYNTHETIC_NAMES
        books.append(
            LegacyBookRow(
                book_id=book_id,
                name=name,
                is_exchange=is_exchange,
                is_synthetic=is_synthetic,
            )
        )
    return books


async def _read_markets(
    conn: AsyncReadConnection,
    schema: TimescaleLegacySchemaV1,
    config: HistoricalBacktestConfigV1,
) -> list[LegacyMarketMetaRow]:
    """Read bounded market metadata rows."""
    if schema.shape == "current_outcome_json":
        rows = await _fetch_read_only(
            conn,
            _CURRENT_MARKETS_SQL,
            config.sport_key,
            config.market_type,
            config.market_period,
            config.max_markets,
        )
        return _limit_markets([_current_market(row) for row in rows], config)
    rows = await _fetch_read_only(
        conn,
        _LEGACY_MARKETS_SQL,
        config.sport_key,
        config.market_type,
        config.market_period,
        config.max_markets,
    )
    return _limit_markets([_legacy_market(row) for row in rows], config)


async def _read_ticks(
    conn: AsyncReadConnection,
    schema: TimescaleLegacySchemaV1,
    markets: Sequence[LegacyMarketMetaRow],
    config: HistoricalBacktestConfigV1,
) -> list[LegacyOddsTickRow]:
    """Read bounded odds ticks for selected markets."""
    market_keys = [market.market_key for market in markets]
    if not market_keys:
        return []
    global_limit = max(config.max_snapshots, (config.max_decisions + 1) // 2)
    per_market_limit = max(1, (global_limit + len(market_keys) - 1) // len(market_keys))
    if schema.timestamp_kind == "timestamptz":
        start = _parse_datetime(config.time_window_start)
        end = _parse_datetime(config.time_window_end)
        sql = (
            _CURRENT_TICKS_TS_SQL
            if schema.shape == "current_outcome_json"
            else _LEGACY_TICKS_TS_SQL
        )
        rows = await _fetch_read_only(conn, sql, market_keys, start, end, per_market_limit)
    else:
        start_us = _parse_datetime_us(config.time_window_start)
        end_us = _parse_datetime_us(config.time_window_end)
        sql = (
            _CURRENT_TICKS_EPOCH_SQL
            if schema.shape == "current_outcome_json"
            else _LEGACY_TICKS_EPOCH_SQL
        )
        start_seconds = _us_to_epoch_decimal(start_us)
        end_seconds = _us_to_epoch_decimal(end_us)
        rows = await _fetch_read_only(
            conn,
            sql,
            market_keys,
            start_seconds,
            end_seconds,
            per_market_limit,
        )
    return [_tick(row, schema.timestamp_kind) for row in rows]


async def _fetch_read_only(
    conn: AsyncReadConnection,
    query: str,
    *args: object,
) -> Sequence[Mapping[str, object]]:
    """Fetch rows after validating the query is read-only."""
    assert_read_only_sql(query)
    return await conn.fetch(query, *args)


def resolve_market_side_keys(market: LegacyMarketMetaRow) -> tuple[str, str]:
    """Resolve a binary market's outcome indexes to canonical side keys."""
    if len(market.labels) != 2:
        raise TimescaleAdapterError("non-binary market metadata")
    label_0 = normalize_book_name(market.labels[0])
    label_1 = normalize_book_name(market.labels[1])
    for resolver in (_team_side_keys, _over_under_side_keys, _yes_no_side_keys):
        side_keys = resolver(market, label_0, label_1)
        if side_keys is not None:
            return side_keys
    raise TimescaleAdapterError("ambiguous market metadata")


def _team_side_keys(
    market: LegacyMarketMetaRow,
    label_0: str,
    label_1: str,
) -> tuple[str, str] | None:
    """Resolve home/away labels against market team metadata."""
    home = normalize_book_name(market.home_team or "")
    away = normalize_book_name(market.away_team or "")
    if not home or not away:
        return None
    return _ordered_pair((label_0, label_1), (home, away), ("home", "away"))


def _over_under_side_keys(
    market: LegacyMarketMetaRow,
    label_0: str,
    label_1: str,
) -> tuple[str, str] | None:
    """Resolve over/under labels."""
    del market
    return _ordered_pair((label_0, label_1), ("over", "under"), ("over", "under"))


def _yes_no_side_keys(
    market: LegacyMarketMetaRow,
    label_0: str,
    label_1: str,
) -> tuple[str, str] | None:
    """Resolve yes/no labels."""
    del market
    return _ordered_pair((label_0, label_1), ("yes", "no"), ("yes", "no"))


def _ordered_pair(
    labels: tuple[str, str],
    expected_labels: tuple[str, str],
    side_keys: tuple[str, str],
) -> tuple[str, str] | None:
    """Return side keys in source outcome order for a two-label market."""
    if set(labels) != set(expected_labels):
        return None
    return side_keys if labels[0] == expected_labels[0] else (side_keys[1], side_keys[0])


def _compute_fair_state_inputs(
    latest_by_book: Mapping[int, tuple[LegacyOddsTickRow, LegacyOddsTickRow]],
    books: Mapping[int, LegacyBookRow],
) -> _FairInputs | None:
    """Compute de-vigged fair odds from complete sportsbook pairs."""
    complete: list[tuple[Decimal, Decimal]] = []
    for book_id, pair in latest_by_book.items():
        book = books.get(book_id)
        if book is None or book.is_exchange or book.is_synthetic:
            continue
        odds_0 = _decimal(pair[0].decimal_odds)
        odds_1 = _decimal(pair[1].decimal_odds)
        if odds_0 <= Decimal("1") or odds_1 <= Decimal("1"):
            continue
        complete.append((odds_0, odds_1))
    if len(complete) < 2:
        return None
    with localcontext() as decimal_context:
        decimal_context.prec = 50
        inv_0 = [Decimal("1") / odds_0 for odds_0, _ in complete]
        inv_1 = [Decimal("1") / odds_1 for _, odds_1 in complete]
        sum_0 = sum(inv_0, Decimal("0"))
        sum_1 = sum(inv_1, Decimal("0"))
        total = sum_0 + sum_1
        fair_prob_0 = sum_0 / total
        fair_prob_1 = sum_1 / total
        fair_odds_0 = Decimal("1") / fair_prob_0
        fair_odds_1 = Decimal("1") / fair_prob_1
        grade_score = _grade_score(inv_0, inv_1)
    return _FairInputs(
        fair_decimal_odds=(
            _fixed_decimal(fair_odds_0, 6),
            _fixed_decimal(fair_odds_1, 6),
        ),
        fair_probabilities=(
            _fixed_decimal(fair_prob_0, 12),
            _fixed_decimal(fair_prob_1, 12),
        ),
        n_complete=len(complete),
        n_eff=_fixed_decimal(Decimal(len(complete)), 12),
        grade_score=_fixed_decimal(grade_score, 12),
        grade=_grade_letter(grade_score),
    )


@dataclass(frozen=True, slots=True)
class _FairInputs:
    fair_decimal_odds: tuple[str, str]
    fair_probabilities: tuple[str, str]
    n_complete: int
    n_eff: str
    grade_score: str
    grade: Literal["A", "B", "C", "D", "F"]


def _book_quotes(
    *,
    market: LegacyMarketMetaRow,
    side_keys: tuple[str, str],
    books: Mapping[int, LegacyBookRow],
    latest_ticks: Mapping[tuple[int, int], LegacyOddsTickRow],
) -> list[BookQuoteV1]:
    """Build one quote contract for each latest side quote."""
    quotes: list[BookQuoteV1] = []
    for tick in _ordered_latest_ticks(latest_ticks):
        book = books.get(tick.book_id)
        if book is None or tick.outcome_index not in {0, 1}:
            continue
        side_key = side_keys[tick.outcome_index]
        payload_hash = _quote_payload_hash(market, book, tick, side_key)
        quotes.append(
            BookQuoteV1(
                book_id=book.normalized_name,
                outcome_id=str(tick.outcome_index),
                side_key=side_key,
                american_odds=None,
                decimal_odds=tick.decimal_odds,
                fair_probability=None,
                quote_event_ts_us=tick.ts_us,
                quote_provider_ts_us=None,
                quote_received_ts_us=tick.ts_us,
                payload_hash=payload_hash,
                is_stale=False,
                is_exchange=book.is_exchange,
            )
        )
    return quotes


def _market_state(
    *,
    market: LegacyMarketMetaRow,
    side_keys: tuple[str, str],
    quotes: list[BookQuoteV1],
    fair: _FairInputs,
    watermark_us: int,
) -> MarketStateV1:
    """Build MarketStateV1 from projected quote and fair-odds inputs."""
    fair_odds = {
        side_keys[0]: fair.fair_decimal_odds[0],
        side_keys[1]: fair.fair_decimal_odds[1],
    }
    fair_probabilities = {
        side_keys[0]: fair.fair_probabilities[0],
        side_keys[1]: fair.fair_probabilities[1],
    }
    return MarketStateV1(
        current_home_spread_points=market.line if market.market_type == "spread" else None,
        home_cover_threshold_points=_home_cover_threshold(market),
        latest_quotes=quotes,
        fair_odds_available=True,
        fair_decimal_odds=fair_odds,
        fair_probabilities=fair_probabilities,
        fair_probability_ci_lo={},
        fair_probability_ci_hi={},
        book_count=len({quote.book_id for quote in quotes}),
        n_complete=fair.n_complete,
        n_eff=fair.n_eff,
        grade=fair.grade,
        grade_score=fair.grade_score,
        mean_decay="1.000000000000",
        stale_book_count=0,
        consensus_dispersion=None,
        market_exclusion_flags=[],
        is_suspended=False,
        is_ambiguous=False,
        max_event_ts_us=watermark_us,
        max_received_ts_us=watermark_us,
    )


def _snapshot_at_watermark(
    *,
    market: LegacyMarketMetaRow,
    market_state: MarketStateV1,
    envelopes: tuple[EngineEventEnvelopeV1, ...],
    watermark_us: int,
) -> SnapshotAtWatermarkV1:
    """Build a hashed SnapshotAtWatermarkV1 from projected state."""
    snapshot = SnapshotAtWatermarkV1(
        event_id=market.event_id,
        market_key=market.market_key,
        prediction_event_ts_us=watermark_us,
        prediction_receive_watermark_us=watermark_us,
        max_event_ts_us=watermark_us,
        max_provider_ts_us=None,
        max_received_ts_us=watermark_us,
        engine_contract_version=LEGACY_ENGINE_CONTRACT_VERSION,
        normalizer_version=LEGACY_NORMALIZER_VERSION,
        source_payload_hashes=[envelope.payload_hash for envelope in envelopes],
        snapshot_hash="0" * 64,
        market_snapshot={
            "event_id": market.event_id,
            "market_key": market.market_key,
            "schema_family": "legacy_bridge",
            "state": market_state.model_dump(mode="python"),
        },
        game_state_snapshot=None,
    )
    return model_with_hash(snapshot, "snapshot_hash")


def _tick_envelope(
    market: LegacyMarketMetaRow,
    side_keys: tuple[str, str],
    book: LegacyBookRow,
    tick: LegacyOddsTickRow,
) -> EngineEventEnvelopeV1:
    """Project one legacy odds tick into an EngineEventEnvelopeV1-shaped row."""
    side_key = side_keys[tick.outcome_index]
    payload = {
        "payload_type": "odds_tick",
        "event_id": market.event_id,
        "market_key": market.market_key,
        "book_id": book.normalized_name,
        "book_name": book.name,
        "outcome_id": str(tick.outcome_index),
        "side_key": side_key,
        "decimal_odds": tick.decimal_odds,
        "is_exchange": book.is_exchange,
        "is_synthetic": book.is_synthetic,
    }
    payload_hash = canonical_sha256(payload)
    return EngineEventEnvelopeV1(
        event_ts_us=tick.ts_us,
        provider_ts_us=None,
        received_ts_us=tick.ts_us,
        source="odds",
        source_priority=10,
        partition_id=0,
        partition_seq=tick.ts_us,
        identity_key=f"{market.market_key}:{book.book_id}:{tick.outcome_index}:{tick.ts_us}",
        payload_hash=payload_hash,
        normalizer_version=LEGACY_NORMALIZER_VERSION,
        ordering_quality="legacy_approx",
        payload=payload,
    )


def _current_market(row: Mapping[str, object]) -> LegacyMarketMetaRow:
    """Convert the current JSONB-outcomes market row shape."""
    outcomes = json.loads(str(row["outcomes"]))
    if not isinstance(outcomes, list) or len(outcomes) != 2:
        raise TimescaleAdapterError("non-binary market metadata")
    labels = tuple(str(item.get("label", "")) for item in outcomes)
    if len(labels) != 2 or not all(labels):
        raise TimescaleAdapterError("ambiguous market metadata")
    return LegacyMarketMetaRow(
        market_key=str(row["market_key"]),
        event_id=str(row["event_id"]),
        sport=str(row["sport"]),
        market_type=str(row["market_type"]),
        period=str(row["period"] or "full"),
        labels=(labels[0], labels[1]),
        home_team=_optional_str(row.get("home_team")),
        away_team=_optional_str(row.get("away_team")),
        line=_fixed_decimal_or_none(row.get("line"), 6),
        commence_time_us=_timestamp_us_or_none(row.get("commence_time")),
    )


def _legacy_market(row: Mapping[str, object]) -> LegacyMarketMetaRow:
    """Convert the older label-column market row shape."""
    return LegacyMarketMetaRow(
        market_key=str(row["market_key"]),
        event_id=str(row["event_id"]),
        sport=str(row["sport"]),
        market_type=str(row["market_type"]),
        period=str(row["period"] or "full"),
        labels=(str(row["label_0"]), str(row["label_1"])),
        home_team=_optional_str(row.get("home_team")),
        away_team=_optional_str(row.get("away_team")),
        line=_fixed_decimal_or_none(row.get("line"), 6),
        commence_time_us=_timestamp_us_or_none(row.get("commence_time")),
    )


def _tick(row: Mapping[str, object], timestamp_kind: TimestampKind) -> LegacyOddsTickRow:
    """Convert one DB tick row into the legacy tick contract."""
    raw_odds = str(row["odds"])
    return LegacyOddsTickRow(
        market_key=str(row["market_key"]),
        book_id=_int_value(row["book_id"]),
        outcome_index=_int_value(row["outcome_index"]),
        decimal_odds=_normalized_odds_or_raw(raw_odds),
        ts_us=_timestamp_us(row["ts"], timestamp_kind),
        meta_hash=(
            canonical_sha256(json.loads(str(row["meta"])))
            if row.get("meta") is not None
            else None
        ),
    )


def _normalized_odds_or_raw(raw_odds: str) -> str:
    """Normalize valid odds while leaving invalid odds rejectable downstream."""
    try:
        return _fixed_decimal(_decimal(raw_odds), 6)
    except TimescaleAdapterError:
        return raw_odds


def _limit_markets(
    markets: Sequence[LegacyMarketMetaRow],
    config: HistoricalBacktestConfigV1,
) -> list[LegacyMarketMetaRow]:
    """Apply deterministic game and market bounds after schema projection."""
    limited: list[LegacyMarketMetaRow] = []
    seen_games: set[str] = set()
    for market in markets:
        if not _is_core_legacy_market(market, config.market_type):
            continue
        if market.event_id not in seen_games and len(seen_games) >= config.max_games:
            continue
        seen_games.add(market.event_id)
        limited.append(market)
        if len(limited) >= config.max_markets:
            break
    return limited


def _is_core_legacy_market(
    market: LegacyMarketMetaRow,
    requested_market_type: str,
) -> bool:
    """Filter bridge metadata to full-game core moneyline/spread/total markets."""
    market_type = requested_market_type.lower()
    key = market.market_key.lower()
    if market_type == "moneyline":
        return key.endswith(":moneyline") or ":moneyline:" in key
    if market_type == "spread":
        return key.endswith(":spread") or ":spread:" in key
    if market_type == "total":
        return key.endswith(":total") or ":total:" in key
    return True


def _group_ticks(
    ticks: Sequence[LegacyOddsTickRow],
    market_by_key: Mapping[str, LegacyMarketMetaRow],
    book_by_id: Mapping[int, LegacyBookRow],
) -> _GroupedTicks:
    """Group usable ticks while recording unsupported source rows."""
    grouped: dict[str, list[LegacyOddsTickRow]] = defaultdict(list)
    rejected: dict[str, dict[str, int]] = defaultdict(dict)
    for tick in ticks:
        rejection = _tick_rejection_reason(tick, market_by_key, book_by_id)
        if rejection is not None:
            _increment_rejection(rejected[tick.market_key], rejection)
            continue
        grouped[tick.market_key].append(tick)
    return _GroupedTicks(
        ticks_by_market=dict(grouped),
        rejected_counts_by_market={key: dict(value) for key, value in rejected.items()},
    )


def _tick_rejection_reason(
    tick: LegacyOddsTickRow,
    market_by_key: Mapping[str, LegacyMarketMetaRow],
    book_by_id: Mapping[int, LegacyBookRow],
) -> RejectedReason | None:
    """Return why a legacy tick cannot be used, or None when usable."""
    if tick.market_key not in market_by_key:
        return "missing_metadata"
    if tick.book_id not in book_by_id:
        return "unknown_book_id"
    if tick.outcome_index not in {0, 1}:
        return "non_binary_market"
    try:
        decimal_odds = _decimal(tick.decimal_odds)
    except TimescaleAdapterError:
        return "invalid_odds"
    if decimal_odds <= Decimal("1"):
        return "invalid_odds"
    return None


def _increment_rejection(counts: dict[str, int], reason: RejectedReason) -> None:
    """Increment one source-row rejection counter."""
    counts[reason] = counts.get(reason, 0) + 1


def _latest_complete_book_ticks(
    latest_ticks: Mapping[tuple[int, int], LegacyOddsTickRow],
) -> dict[int, tuple[LegacyOddsTickRow, LegacyOddsTickRow]]:
    """Return latest two-sided ticks by book."""
    by_book: dict[int, dict[int, LegacyOddsTickRow]] = defaultdict(dict)
    for (book_id, outcome_index), tick in latest_ticks.items():
        by_book[book_id][outcome_index] = tick
    complete: dict[int, tuple[LegacyOddsTickRow, LegacyOddsTickRow]] = {}
    for book_id, sides in by_book.items():
        if 0 in sides and 1 in sides:
            complete[book_id] = (sides[0], sides[1])
    return complete


def _ordered_latest_ticks(
    latest_ticks: Mapping[tuple[int, int], LegacyOddsTickRow],
) -> list[LegacyOddsTickRow]:
    """Return latest ticks in stable book/outcome order."""
    return [
        latest_ticks[key]
        for key in sorted(latest_ticks, key=lambda item: (item[0], item[1]))
    ]


def _quote_payload_hash(
    market: LegacyMarketMetaRow,
    book: LegacyBookRow,
    tick: LegacyOddsTickRow,
    side_key: str,
) -> str:
    """Hash the source fields that identify one projected quote."""
    return canonical_sha256(
        {
            "book_id": book.normalized_name,
            "decimal_odds": tick.decimal_odds,
            "market_key": market.market_key,
            "side_key": side_key,
            "ts_us": tick.ts_us,
        }
    )


def _grade_score(inv_0: Sequence[Decimal], inv_1: Sequence[Decimal]) -> Decimal:
    """Compute deterministic smoke confidence from size, agreement, freshness."""
    n_complete = len(inv_0)
    size_score = min(Decimal(n_complete) / Decimal("3"), Decimal("1"))
    cv = max(_coefficient_of_variation(inv_0), _coefficient_of_variation(inv_1))
    agreement_score = max(Decimal("1") - cv, Decimal("0"))
    return (
        Decimal("0.4") * size_score
        + Decimal("0.4") * agreement_score
        + Decimal("0.2")
    )


def _coefficient_of_variation(values: Sequence[Decimal]) -> Decimal:
    """Return the population coefficient of variation for deterministic smoke."""
    if not values:
        return Decimal("1")
    mean = sum(values, Decimal("0")) / Decimal(len(values))
    if mean == 0:
        return Decimal("1")
    variance = sum((value - mean) ** 2 for value in values) / Decimal(len(values))
    return variance.sqrt() / mean


def _grade_letter(score: Decimal) -> Literal["A", "B", "C", "D", "F"]:
    """Map confidence score to the documented letter grade."""
    if score >= Decimal("0.85"):
        return "A"
    if score >= Decimal("0.70"):
        return "B"
    if score >= Decimal("0.55"):
        return "C"
    if score >= Decimal("0.40"):
        return "D"
    return "F"


def _home_cover_threshold(market: LegacyMarketMetaRow) -> str | None:
    """Convert home spread line to the home cover threshold."""
    if market.market_type != "spread" or market.line is None:
        return None
    return _fixed_decimal(-_decimal(market.line), 6)


def _timestamp_kind(data_type: str) -> TimestampKind:
    """Classify the legacy ts column type."""
    normalized = data_type.lower()
    if "timestamp" in normalized:
        return "timestamptz"
    if normalized in {"double precision", "real", "numeric", "integer", "bigint"}:
        return "epoch_seconds"
    raise TimescaleAdapterError(f"unsupported odds_ticks.ts data type: {data_type}")


def _timestamp_us(value: object, timestamp_kind: TimestampKind) -> int:
    """Convert a DB timestamp value to integer microseconds."""
    if timestamp_kind == "timestamptz":
        if not isinstance(value, datetime):
            raise TimescaleAdapterError("expected datetime ts value")
        return int(value.astimezone(timezone.utc).timestamp() * 1_000_000)
    decimal_value = _decimal(value)
    return int((decimal_value * Decimal("1000000")).to_integral_value())


def _timestamp_us_or_none(value: object) -> int | None:
    """Convert an optional DB timestamp value to integer microseconds."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return int(value.astimezone(timezone.utc).timestamp() * 1_000_000)
    return int((_decimal(value) * Decimal("1000000")).to_integral_value())


def _parse_datetime(value: str | None) -> datetime | None:
    """Parse optional ISO8601 datetime config strings for asyncpg."""
    if value is None:
        return None
    raw = value.replace("Z", "+00:00")
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_datetime_us(value: str | None) -> int | None:
    """Parse optional ISO8601 config strings to epoch microseconds."""
    parsed = _parse_datetime(value)
    if parsed is None:
        return None
    return int(parsed.timestamp() * 1_000_000)


def _us_to_epoch_decimal(value: int | None) -> Decimal | None:
    """Convert optional microseconds to epoch seconds for float legacy schemas."""
    if value is None:
        return None
    return Decimal(value) / Decimal("1000000")


def _decimal(value: object) -> Decimal:
    """Convert stringlike values to finite Decimal."""
    try:
        decimal = Decimal(str(value))
    except InvalidOperation as exc:
        raise TimescaleAdapterError(f"invalid decimal value: {value}") from exc
    if not decimal.is_finite():
        raise TimescaleAdapterError("decimal value must be finite")
    return decimal


def _int_value(value: object) -> int:
    """Convert DB scalar values to int with an explicit error path."""
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        return int(value)
    raise TimescaleAdapterError(f"expected integer value, got {type(value)!r}")


def _fixed_decimal(value: Decimal, scale: int) -> str:
    """Quantize a Decimal to a fixed string scale."""
    with localcontext() as decimal_context:
        decimal_context.prec = max(50, len(value.as_tuple().digits) + scale + 2)
        quantum = Decimal("1").scaleb(-scale)
        quantized = value.quantize(quantum, rounding=ROUND_HALF_EVEN)
    if quantized == 0:
        quantized = abs(quantized)
    return f"{quantized:.{scale}f}"


def _fixed_decimal_or_none(value: object, scale: int) -> str | None:
    """Return a fixed decimal string or null for absent DB values."""
    if value is None:
        return None
    return _fixed_decimal(_decimal(value), scale)


def _optional_str(value: object) -> str | None:
    """Return a string for non-empty DB values."""
    if value is None:
        return None
    text = str(value)
    return text or None


def _normalize_dsn(value: str) -> str:
    """Normalize SQLAlchemy async URLs for direct asyncpg use."""
    return value.replace("postgresql+asyncpg://", "postgresql://")


def _load_local_env_files() -> None:
    """Load DSN variables from nearby .env files without overriding the shell."""
    seen: set[Path] = set()
    cwd = Path.cwd()
    for base in (cwd, *cwd.parents):
        env_path = base / ".env"
        if env_path in seen:
            continue
        seen.add(env_path)
        if env_path.is_file():
            _load_env_file(env_path)


def _load_env_file(path: Path) -> None:
    """Load simple KEY=value lines needed by the read-only smoke CLI."""
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        key, value = _parse_env_line(raw_line)
        if key is None:
            continue
        os.environ.setdefault(key, value)


def _parse_env_line(raw_line: str) -> tuple[str | None, str]:
    """Parse one basic dotenv assignment line."""
    stripped = raw_line.strip()
    if not stripped or stripped.startswith("#") or "=" not in stripped:
        return (None, "")
    key, raw_value = stripped.split("=", 1)
    key = key.strip()
    if not key:
        return (None, "")
    value = raw_value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        value = value[1:-1]
    return (key, value)


def _require_tables(columns: Mapping[str, Mapping[str, str]]) -> None:
    """Require all legacy bridge tables needed for a smoke adapter."""
    missing = {"odds_ticks", "market_meta", "book_registry"} - set(columns)
    if missing:
        raise TimescaleAdapterError(f"missing legacy bridge tables: {sorted(missing)}")


def _validate_legacy_config(config: HistoricalBacktestConfigV1) -> None:
    """Reject configs outside the legacy approximate smoke contract."""
    if config.source_type != "timescale_projection":
        raise TimescaleAdapterError("Timescale adapter requires timescale_projection")
    if config.schema_family != "legacy_bridge":
        raise TimescaleAdapterError("Timescale legacy adapter requires legacy_bridge")
    if config.evidence_grade != "historical_legacy_approx":
        raise TimescaleAdapterError("legacy adapter only emits historical_legacy_approx")
    if not config.allow_legacy_approx:
        raise TimescaleAdapterError("legacy adapter requires allow_legacy_approx")


def _strip_sql_strings(query: str) -> str:
    """Remove single-quoted literals before scanning SQL keywords."""
    return re.sub(r"'(?:''|[^'])*'", "''", query)


_SCHEMA_SQL = """
SELECT table_name, column_name, data_type
FROM information_schema.columns
WHERE table_schema = current_schema()
  AND table_name = ANY($1::text[])
ORDER BY table_name, ordinal_position
"""

_BOOKS_WITH_FLAGS_SQL = """
SELECT id, name, is_exchange, is_synthetic
FROM book_registry
ORDER BY id
"""

_BOOKS_BASIC_SQL = """
SELECT id, name
FROM book_registry
ORDER BY id
"""

_CURRENT_MARKETS_SQL = """
SELECT
  m.market_key,
  m.event_id,
  m.sport,
  m.market_type,
  m.outcomes::text AS outcomes,
  m.line::text AS line,
  m.period,
  g.home_team,
  g.away_team,
  g.commence_time
FROM market_meta m
JOIN games g ON g.event_id = m.event_id
WHERE m.sport = $1
  AND m.market_type = $2
  AND m.period = $3
  AND (
    ($2 = 'moneyline' AND (m.market_key LIKE '%:moneyline' OR m.market_key LIKE '%:moneyline:%'))
    OR ($2 = 'spread' AND (m.market_key LIKE '%:spread' OR m.market_key LIKE '%:spread:%'))
    OR ($2 = 'total' AND (m.market_key LIKE '%:total' OR m.market_key LIKE '%:total:%'))
    OR $2 NOT IN ('moneyline', 'spread', 'total')
  )
ORDER BY m.market_key
LIMIT $4
"""

_LEGACY_MARKETS_SQL = """
SELECT
  market_key,
  event_id,
  sport,
  market_type,
  label_0,
  label_1,
  line::text AS line,
  period,
  home_team,
  away_team,
  NULL::timestamptz AS commence_time
FROM market_meta
WHERE sport = $1
  AND market_type = $2
  AND COALESCE(period, 'full') = $3
  AND (
    ($2 = 'moneyline' AND (market_key LIKE '%:moneyline' OR market_key LIKE '%:moneyline:%'))
    OR ($2 = 'spread' AND (market_key LIKE '%:spread' OR market_key LIKE '%:spread:%'))
    OR ($2 = 'total' AND (market_key LIKE '%:total' OR market_key LIKE '%:total:%'))
    OR $2 NOT IN ('moneyline', 'spread', 'total')
  )
ORDER BY market_key
LIMIT $4
"""

_CURRENT_TICKS_TS_SQL = """
WITH distinct_watermarks AS (
  SELECT DISTINCT market_key, ts
  FROM odds_ticks
  WHERE market_key = ANY($1::text[])
    AND ($2::timestamptz IS NULL OR ts >= $2::timestamptz)
    AND ($3::timestamptz IS NULL OR ts <= $3::timestamptz)
),
selected_watermarks AS (
  SELECT market_key, ts
  FROM (
    SELECT
      market_key,
      ts,
      row_number() OVER (PARTITION BY market_key ORDER BY ts) AS watermark_rank
    FROM distinct_watermarks
  ) ranked
  WHERE watermark_rank <= $4
)
SELECT
  o.market_key,
  o.book_id,
  o.outcome_id AS outcome_index,
  o.odds::text AS odds,
  o.ts,
  o.meta::text AS meta
FROM odds_ticks o
JOIN selected_watermarks w ON w.market_key = o.market_key AND w.ts = o.ts
ORDER BY o.market_key, o.ts, o.book_id, o.outcome_id
"""

_LEGACY_TICKS_TS_SQL = """
WITH distinct_watermarks AS (
  SELECT DISTINCT market_key, ts
  FROM odds_ticks
  WHERE market_key = ANY($1::text[])
    AND ($2::timestamptz IS NULL OR ts >= $2::timestamptz)
    AND ($3::timestamptz IS NULL OR ts <= $3::timestamptz)
),
selected_watermarks AS (
  SELECT market_key, ts
  FROM (
    SELECT
      market_key,
      ts,
      row_number() OVER (PARTITION BY market_key ORDER BY ts) AS watermark_rank
    FROM distinct_watermarks
  ) ranked
  WHERE watermark_rank <= $4
)
SELECT
  o.market_key,
  o.book_id,
  o.side AS outcome_index,
  o.odds::text AS odds,
  o.ts,
  o.meta::text AS meta
FROM odds_ticks o
JOIN selected_watermarks w ON w.market_key = o.market_key AND w.ts = o.ts
ORDER BY o.market_key, o.ts, o.book_id, o.side
"""

_CURRENT_TICKS_EPOCH_SQL = """
WITH distinct_watermarks AS (
  SELECT DISTINCT market_key, ts
  FROM odds_ticks
  WHERE market_key = ANY($1::text[])
    AND ($2::double precision IS NULL OR ts >= $2::double precision)
    AND ($3::double precision IS NULL OR ts <= $3::double precision)
),
selected_watermarks AS (
  SELECT market_key, ts
  FROM (
    SELECT
      market_key,
      ts,
      row_number() OVER (PARTITION BY market_key ORDER BY ts) AS watermark_rank
    FROM distinct_watermarks
  ) ranked
  WHERE watermark_rank <= $4
)
SELECT
  o.market_key,
  o.book_id,
  o.outcome_id AS outcome_index,
  o.odds::text AS odds,
  o.ts,
  o.meta::text AS meta
FROM odds_ticks o
JOIN selected_watermarks w ON w.market_key = o.market_key AND w.ts = o.ts
ORDER BY o.market_key, o.ts, o.book_id, o.outcome_id
"""

_LEGACY_TICKS_EPOCH_SQL = """
WITH distinct_watermarks AS (
  SELECT DISTINCT market_key, ts
  FROM odds_ticks
  WHERE market_key = ANY($1::text[])
    AND ($2::double precision IS NULL OR ts >= $2::double precision)
    AND ($3::double precision IS NULL OR ts <= $3::double precision)
),
selected_watermarks AS (
  SELECT market_key, ts
  FROM (
    SELECT
      market_key,
      ts,
      row_number() OVER (PARTITION BY market_key ORDER BY ts) AS watermark_rank
    FROM distinct_watermarks
  ) ranked
  WHERE watermark_rank <= $4
)
SELECT
  o.market_key,
  o.book_id,
  o.side AS outcome_index,
  o.odds::text AS odds,
  o.ts,
  o.meta::text AS meta
FROM odds_ticks o
JOIN selected_watermarks w ON w.market_key = o.market_key AND w.ts = o.ts
ORDER BY o.market_key, o.ts, o.book_id, o.side
"""
