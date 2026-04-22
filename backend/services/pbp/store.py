"""PBP event buffer + Timescale COPY drain + hot-tier history.

Pure data structure — no asyncio task lives here. The owning
:class:`PBPManager` drives ``drain()`` on a periodic loop and handles
lifecycle. ``init_history_schema()`` is NOT called here on the hot
path; the manager initializes the schema once at startup.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from config import (
    PBP_FLUSH_TIMEOUT,
    PBP_HOT_HISTORY_SIZE,
    PBP_POISON_BATCH_FAILURES,
    PERSIST_PBP_EVENTS,
)
from schemas.pbp import PlayEvent
from services.market.timescale import epoch_to_utc, get_history_pool, parse_datetime
from utils.logger import get_logger

logger = get_logger("PBPStore")


@dataclass
class PBPStore:
    """Buffer + hot-tier + Timescale drain for parsed PBP events."""

    _pending: list[dict[str, Any]] = field(default_factory=list)
    _quarantined: list[dict[str, Any]] = field(default_factory=list)
    _history: dict[str, deque[PlayEvent]] = field(default_factory=dict)

    _flush_attempts: int = 0
    _flush_failures: int = 0
    _consecutive_flush_failures: int = 0
    _requeued_rows: int = 0
    _quarantined_rows: int = 0
    _inserted_rows: int = 0
    _last_flush_attempt: float = 0.0
    _last_flush_success: float = 0.0
    _last_staged_count: int = 0
    _last_inserted_count: int = 0
    _last_flush_error: str | None = None
    _last_successful_insert_time: float = 0.0
    _last_failed_batch_signature: tuple[str, ...] | None = None
    _same_batch_failures: int = 0
    _forced_batch_size: int | None = None

    # -- Recording --

    def record(self, event: PlayEvent) -> None:
        """Encode event, append to hot-tier history. Sync; call from the loop."""
        self._pending.append(_play_to_row(event))
        ring = self._history.get(event.event_id)
        if ring is None:
            ring = deque(maxlen=PBP_HOT_HISTORY_SIZE)
            self._history[event.event_id] = ring
        ring.append(event)

    # -- Hot-tier queries --

    def get_live_state(self, event_id: str) -> PlayEvent | None:
        """Latest event for a game."""
        ring = self._history.get(event_id)
        return ring[-1] if ring else None

    def get_history(self, event_id: str, n: int = 10) -> list[PlayEvent]:
        """Last N events for a game (for agent context)."""
        ring = self._history.get(event_id)
        if not ring:
            return []
        return list(ring)[-n:]

    def remove_game(self, event_id: str) -> None:
        """Drop ended game from hot-tier."""
        self._history.pop(event_id, None)

    # -- DB persistence --

    async def drain(self) -> int:
        """Drain pending and persist to DB. Returns row count inserted."""
        if not self._pending and not self._quarantined:
            return 0
        self._flush_attempts += 1
        self._last_flush_attempt = time.time()
        if not PERSIST_PBP_EVENTS:
            self._pending.clear()
            self._quarantined.clear()
            self._last_flush_error = None
            self._consecutive_flush_failures = 0
            self._last_staged_count = 0
            self._last_inserted_count = 0
            return 0

        rows, from_quarantine = self._dequeue_flush_rows()
        self._last_staged_count = len(rows)
        self._last_inserted_count = 0

        try:
            inserted = await asyncio.wait_for(
                self._persist_rows(rows),
                timeout=PBP_FLUSH_TIMEOUT,
            )
        except Exception as e:
            self._handle_flush_failure(rows, e, from_quarantine=from_quarantine)
            return 0

        inserted = int(inserted or 0)
        self._inserted_rows += inserted
        self._last_inserted_count = inserted
        self._last_flush_success = time.time()
        self._last_flush_error = None
        self._consecutive_flush_failures = 0
        self._last_failed_batch_signature = None
        self._same_batch_failures = 0
        if not self._pending:
            self._forced_batch_size = None
        if inserted:
            self._last_successful_insert_time = time.monotonic()
        logger.info(f"Flushed {inserted} PBP events ({len(rows)} staged)")
        return inserted

    async def _persist_rows(self, rows: list[dict[str, Any]]) -> int:
        pool = await get_history_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                await _upsert_games(conn, rows)
                await conn.execute(_STAGE_PLAY_EVENTS_SQL)
                await conn.copy_records_to_table(
                    "stage_play_events",
                    records=[_row_to_copy_record(r) for r in rows],
                    columns=(
                        "ts",
                        "wall_clock",
                        "provider_event_key",
                        "content_hash",
                        "event_id",
                        "sport",
                        "period",
                        "clock",
                        "sequence",
                        "score_home",
                        "score_away",
                        "event_type",
                        "player_id",
                        "player",
                        "team",
                        "description",
                        "details",
                    ),
                )
                inserted = await conn.fetchval(_INSERT_STAGED_PLAY_EVENTS_SQL)
        return int(inserted or 0)

    def _dequeue_flush_rows(self) -> tuple[list[dict[str, Any]], bool]:
        if self._pending:
            batch_size = self._forced_batch_size or len(self._pending)
            batch_size = max(1, min(batch_size, len(self._pending)))
            rows = self._pending[:batch_size]
            del self._pending[:batch_size]
            return rows, False
        return [self._quarantined.pop(0)], True

    def _handle_flush_failure(
        self,
        rows: list[dict[str, Any]],
        error: Exception,
        *,
        from_quarantine: bool,
    ) -> None:
        self._flush_failures += 1
        self._consecutive_flush_failures += 1
        self._last_flush_error = f"{type(error).__name__}: {error}"

        signature = tuple(str(row.get("provider_event_key", "")) for row in rows)
        if signature == self._last_failed_batch_signature:
            self._same_batch_failures += 1
        else:
            self._last_failed_batch_signature = signature
            self._same_batch_failures = 1

        if from_quarantine:
            self._quarantined.extend(rows)
            logger.exception(f"PBP quarantine retry failed ({len(rows)} rows)")
            return

        if self._same_batch_failures >= PBP_POISON_BATCH_FAILURES:
            if len(rows) > 1:
                self._forced_batch_size = max(1, len(rows) // 2)
                self._pending = rows + self._pending
                self._requeued_rows += len(rows)
                logger.exception(
                    "PBP drain failed repeatedly (%d rows), splitting future attempts",
                    len(rows),
                )
                return

            self._quarantined.extend(rows)
            self._quarantined_rows += len(rows)
            logger.exception(
                "PBP drain failed repeatedly for one row, quarantining provider_event_key=%s",
                rows[0].get("provider_event_key"),
            )
            return

        self._pending = rows + self._pending
        self._requeued_rows += len(rows)
        logger.exception(f"PBP drain failed ({len(rows)} rows), re-enqueuing")

    def get_stats(self) -> dict[str, Any]:
        """Persistence and hot-tier stats for the /health endpoint.

        Key names are contractually stable — ``main._apply_pbp_health``
        reads them directly. See plan §5.
        """
        now = time.monotonic()
        return {
            "pending_rows": len(self._pending) + len(self._quarantined),
            "normal_pending_rows": len(self._pending),
            "quarantined_rows": len(self._quarantined),
            "hot_games": len(self._history),
            "flush_attempts": self._flush_attempts,
            "flush_failures": self._flush_failures,
            "consecutive_flush_failures": self._consecutive_flush_failures,
            "requeued_rows": self._requeued_rows,
            "total_quarantined_rows": self._quarantined_rows,
            "inserted_rows": self._inserted_rows,
            "last_flush_attempt": self._last_flush_attempt or None,
            "last_flush_success": self._last_flush_success or None,
            "last_staged_count": self._last_staged_count,
            "last_inserted_count": self._last_inserted_count,
            "last_flush_error": self._last_flush_error,
            "seconds_since_last_flush_attempt": (
                round(time.time() - self._last_flush_attempt, 1)
                if self._last_flush_attempt
                else None
            ),
            "seconds_since_last_flush_success": (
                round(time.time() - self._last_flush_success, 1)
                if self._last_flush_success
                else None
            ),
            "seconds_since_successful_insert": (
                round(now - self._last_successful_insert_time, 1)
                if self._last_successful_insert_time
                else None
            ),
        }


def _provider_event_key(event: PlayEvent) -> str:
    if event.action_id:
        return f"{event.provider}:{event.event_id}:{event.stream}:{event.action_id}"
    return f"{event.provider}:{event.event_id}:hash:{event.content_hash}"


def _sequence(event: PlayEvent) -> int:
    if event.action_id and event.action_id.isdigit():
        return int(event.action_id) % 32767
    if event.play_type == "game_end":
        return 32766
    if event.play_type == "period_score":
        return 32765
    return 0


def _play_to_row(event: PlayEvent) -> dict[str, Any]:
    """Encode a PlayEvent as a DB-insertable dict."""
    details = dict(event.details)
    details["_ingest"] = {
        "provider": event.provider,
        "stream": event.stream,
        "action_id": event.action_id,
    }

    return {
        "ts": event.timestamp,
        "wall_clock": None,
        "provider_event_key": _provider_event_key(event),
        "content_hash": event.content_hash,
        "event_id": event.event_id,
        "sport": event.sport,
        "game_label": event.game_label,
        "period": event.period,
        "clock": event.clock,
        "sequence": _sequence(event),
        "score_home": event.score_home,
        "score_away": event.score_away,
        "event_type": event.play_type,
        "player_id": None,
        "player": details.get("player"),
        "team": details.get("team"),
        "description": event.description,
        "details": details,
    }


def _row_to_copy_record(row: dict[str, Any]) -> tuple:
    return (
        epoch_to_utc(float(row["ts"])),
        parse_datetime(row["wall_clock"]),
        row["provider_event_key"],
        row["content_hash"],
        row["event_id"],
        row["sport"],
        int(row["period"]),
        row["clock"],
        int(row["sequence"]),
        int(row["score_home"]),
        int(row["score_away"]),
        row["event_type"],
        row["player_id"],
        row["player"],
        row["team"],
        row["description"],
        json.dumps(row["details"], separators=(",", ":")),
    )


async def _upsert_games(conn: Any, rows: list[dict[str, Any]]) -> None:
    records: dict[str, tuple] = {}
    for row in rows:
        home = _detail(row, "home_team") or "Unknown"
        away = _detail(row, "away_team") or "Unknown"
        game_label = row["game_label"] or f"{home} vs {away}"
        if home == "Unknown" and away == "Unknown":
            parsed_home, parsed_away = _parse_game_label(game_label)
            home = parsed_home or home
            away = parsed_away or away
        records[row["event_id"]] = (
            row["event_id"],
            row["sport"],
            home,
            away,
            None,
            game_label,
        )

    await conn.executemany(
        """
        INSERT INTO games
            (event_id, sport, home_team, away_team, commence_time, game_label)
        VALUES ($1, $2, $3, $4, $5, $6)
        ON CONFLICT (event_id) DO UPDATE SET
            sport = EXCLUDED.sport,
            home_team = COALESCE(NULLIF(EXCLUDED.home_team, 'Unknown'), games.home_team),
            away_team = COALESCE(NULLIF(EXCLUDED.away_team, 'Unknown'), games.away_team),
            game_label = EXCLUDED.game_label
        """,
        list(records.values()),
    )


def _detail(row: dict[str, Any], key: str) -> str | None:
    value = row["details"].get(key)
    return str(value) if value else None


def _parse_game_label(game_label: str) -> tuple[str | None, str | None]:
    teams = game_label.split(",", 1)[0]
    if " vs " not in teams:
        return None, None
    home, away = teams.split(" vs ", 1)
    return home.strip() or None, away.strip() or None


_STAGE_PLAY_EVENTS_SQL = """
CREATE TEMP TABLE IF NOT EXISTS stage_play_events (
    ts                 TIMESTAMPTZ NOT NULL,
    wall_clock         TIMESTAMPTZ,
    provider_event_key TEXT NOT NULL,
    content_hash       TEXT NOT NULL,
    event_id           TEXT NOT NULL,
    sport              TEXT NOT NULL,
    period             SMALLINT NOT NULL,
    clock              TEXT,
    sequence           SMALLINT NOT NULL,
    score_home         SMALLINT NOT NULL,
    score_away         SMALLINT NOT NULL,
    event_type         TEXT NOT NULL,
    player_id          TEXT,
    player             TEXT,
    team               TEXT,
    description        TEXT,
    details            JSONB
) ON COMMIT DROP
"""

_INSERT_STAGED_PLAY_EVENTS_SQL = """
WITH stage_dedup AS (
    SELECT DISTINCT ON (provider_event_key)
        ts, wall_clock, provider_event_key, content_hash, event_id, sport,
        period, clock, sequence, score_home, score_away, event_type,
        player_id, player, team, description, details
    FROM stage_play_events
    ORDER BY provider_event_key, ts
),
inserted_dedup AS (
    INSERT INTO pbp_dedup (provider_event_key, content_hash)
    SELECT provider_event_key, content_hash
    FROM stage_dedup
    ON CONFLICT (provider_event_key) DO NOTHING
    RETURNING provider_event_key
),
inserted_events AS (
    INSERT INTO play_events (
        ts, wall_clock, provider_event_key, content_hash, event_id, sport,
        period, clock, sequence, score_home, score_away, event_type,
        player_id, player, team, description, details
    )
    SELECT
        s.ts, s.wall_clock, s.provider_event_key, s.content_hash, s.event_id,
        s.sport, s.period, s.clock, s.sequence, s.score_home, s.score_away,
        s.event_type, s.player_id, s.player, s.team, s.description, s.details
    FROM stage_dedup s
    JOIN inserted_dedup d USING (provider_event_key)
    RETURNING 1
)
SELECT count(*) FROM inserted_events
"""
