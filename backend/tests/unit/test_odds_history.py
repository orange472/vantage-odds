"""Unit tests for OddsHistory ring buffer + overflow + COPY encoding."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from services.market.odds_history import OddsHistory, _tick_to_copy_record
from services.market.persistence_types import (
    FAIR_BOOK,
    TickDict,
)


class _FakeRegistry:
    """Deterministic registry for unit tests. Does NOT hit the DB."""

    def __init__(self) -> None:
        self._name_to_idx: dict[str, int] = {}
        self._idx_to_name: list[str] = ["__fair__"]

    def register(self, book: str) -> int:
        if (idx := self._name_to_idx.get(book)) is not None:
            return idx
        idx = len(self._idx_to_name)
        self._name_to_idx[book] = idx
        self._idx_to_name.append(book)
        return idx

    def name(self, idx: int) -> str:
        return self._idx_to_name[idx]

    async def persist(self) -> None:
        return


def _no_meta(_key: str) -> dict | None:
    return None


def _make_history(
    capacity: int = 4,
    meta_provider: Callable[[str], dict | None] = _no_meta,
    loop: asyncio.AbstractEventLoop | None = None,
) -> OddsHistory:
    return OddsHistory(
        registry=_FakeRegistry(),  # type: ignore[arg-type]
        meta_provider=meta_provider,
        loop=loop or asyncio.new_event_loop(),
        capacity=capacity,
    )


def test_record_writes_into_active_buffer():
    """First record populates an active MarketBuffer; pending stays empty."""
    history = _make_history(capacity=4)
    history.record("mk:1", "dk", 0, 1.91, 1_000_000.0)

    assert history.market_count == 1
    # Still in active buffer — pending not touched until flush.
    assert history.pending_count == 0


def test_buffer_full_rolls_to_pending():
    """Recording beyond ``capacity`` flushes the active buffer into pending.

    Hand-computed: with capacity=3, recording 4 ticks should leave
    3 in pending (the filled buffer) and 1 in the active buffer.
    """
    history = _make_history(capacity=3)
    base = 1_000_000.0
    for i in range(4):
        history.record("mk:1", "dk", 0, 1.50 + i * 0.01, base + i)

    # With capacity=3: 4th record triggers flush of the 3 filled, then
    # writes itself into the emptied buffer.
    assert history.pending_count == 3


def test_ts_delta_overflow_forces_rebuild():
    """``ts - base_ts > MAX_TS_DELTA`` (65535 s ≈ 18.2 h) forces flush + rebase."""
    history = _make_history(capacity=100)
    history.record("mk:1", "dk", 0, 1.91, 1_000_000.0)
    # Jump 20 hours forward; exceeds MAX_TS_DELTA (65535).
    history.record("mk:1", "dk", 1, 1.95, 1_000_000.0 + 72_000)

    # The first tick is rolled to pending; the second starts a fresh base.
    assert history.pending_count == 1


def test_flush_active_buffers_empties_markets_into_pending():
    history = _make_history(capacity=4)
    for i in range(3):
        history.record("mk:1", "dk", 0, 1.50 + i * 0.01, 1_000_000.0 + i)

    flushed = history.flush_active_buffers()

    assert flushed == 3
    assert history.pending_count == 3


def test_tick_to_copy_record_encoding():
    """Hand-verified DB row encoding for the COPY path."""
    tick: TickDict = {
        "market_key": "abc:moneyline",
        "book_id": 7,
        "side": 1,
        "odds": 2.5,
        "ts": 1_776_207_600.0,  # 2026-04-14T23:00:00Z
        "meta": {"depth": 42},
    }
    row = _tick_to_copy_record(tick)

    # Expected: (utc_dt, market_key, book_id, outcome_id, odds, meta_json)
    assert row[0] == datetime(2026, 4, 14, 23, 0, 0, tzinfo=timezone.utc)
    assert row[1] == "abc:moneyline"
    assert row[2] == 7
    assert row[3] == 1
    assert row[4] == 2.5
    assert json.loads(row[5]) == {"depth": 42}


def test_tick_to_copy_record_null_meta():
    tick: TickDict = {
        "market_key": "abc:total",
        "book_id": 0,
        "side": 0,
        "odds": 1.91,
        "ts": 1_776_207_600.0,
        "meta": None,
    }
    row = _tick_to_copy_record(tick)
    assert row[5] is None


def test_maybe_schedule_flush_fires_once_on_threshold_cross():
    """Proactive overflow: when pending crosses the flush threshold, the
    drain must be scheduled on the event loop exactly once per cross.

    Uses a magic-mock loop so we can assert ``call_soon_threadsafe``
    was invoked the expected number of times without actually running
    the DB drain.
    """
    from services.market import odds_history as mod

    # Drop the threshold so we can cross it in a test.
    monkey_flush_threshold = 2
    monkey_drop_threshold = 1_000_000

    orig_flush_threshold = mod.PENDING_QUEUE_FLUSH_THRESHOLD
    orig_drop_threshold = mod.PENDING_QUEUE_DROP_THRESHOLD
    mod.PENDING_QUEUE_FLUSH_THRESHOLD = monkey_flush_threshold
    mod.PENDING_QUEUE_DROP_THRESHOLD = monkey_drop_threshold

    try:
        fake_loop = MagicMock()
        history = _make_history(capacity=2, loop=fake_loop)

        base = 1_000_000.0
        # capacity=2: rolls happen on the 3rd and 5th records. Pending
        # sequence: 0 → 0 → 2 (3rd) → 2 → 4 (5th). The 5th roll is the
        # first time pending > FLUSH_THRESHOLD=2, triggering the overflow
        # schedule once.
        for i in range(6):
            history.record("mk:1", "dk", 0, 1.50, base + i)

        assert fake_loop.call_soon_threadsafe.call_count == 1
    finally:
        mod.PENDING_QUEUE_FLUSH_THRESHOLD = orig_flush_threshold
        mod.PENDING_QUEUE_DROP_THRESHOLD = orig_drop_threshold


def test_fair_book_records_at_reserved_index():
    """``FAIR_BOOK`` sentinel must encode as FAIR_INDEX without registry lookup."""
    history = _make_history(capacity=2)
    history.record("mk:1", FAIR_BOOK, 0, 1.93, 1_000_000.0)

    ticks = history.get_ticks("mk:1")
    assert ticks is not None
    assert len(ticks) == 1
    assert int(ticks[0]["book_idx"]) == 0


def test_drop_overflow_trims_to_warn_threshold():
    """Over the drop threshold, oldest ticks are dropped down to warn threshold.

    This is the last-resort backpressure valve — we never want the
    deque to grow unbounded when the DB is unreachable.
    """
    from services.market import odds_history as mod

    orig_drop = mod.PENDING_QUEUE_DROP_THRESHOLD
    orig_warn = mod.PENDING_QUEUE_WARN_THRESHOLD
    orig_flush = mod.PENDING_QUEUE_FLUSH_THRESHOLD
    mod.PENDING_QUEUE_DROP_THRESHOLD = 4
    mod.PENDING_QUEUE_WARN_THRESHOLD = 2
    mod.PENDING_QUEUE_FLUSH_THRESHOLD = 1_000_000  # disable the proactive path

    try:
        fake_loop = MagicMock()
        history = _make_history(capacity=1, loop=fake_loop)

        # capacity=1 → every record rolls to pending immediately.
        # After 6 records, pending would be 6 but gets trimmed to warn(=2).
        for i in range(6):
            history.record("mk:1", "dk", 0, 1.50, 1_000_000.0 + i)

        assert history.pending_count == 2
    finally:
        mod.PENDING_QUEUE_DROP_THRESHOLD = orig_drop
        mod.PENDING_QUEUE_WARN_THRESHOLD = orig_warn
        mod.PENDING_QUEUE_FLUSH_THRESHOLD = orig_flush


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
