"""Unit tests for PBPStore poison-batch + quarantine + dedup logic."""

from __future__ import annotations

from typing import Any

import pytest

from config import PBP_POISON_BATCH_FAILURES
from schemas.pbp import PlayEvent
from services.pbp.store import PBPStore, _play_to_row, _provider_event_key, _sequence


def _make_event(
    action_id: str = "1",
    content_hash: str = "abc",
    event_id: str = "e1",
    play_type: str = "new_play",
) -> PlayEvent:
    return PlayEvent(
        event_id=event_id,
        provider="bolt",
        sport="NBA",
        game_label="A vs B",
        timestamp=0.0,
        period=1,
        clock="12:00",
        score_home=0,
        score_away=0,
        play_type=play_type,
        description="",
        stream=4,
        action_id=action_id,
        content_hash=content_hash,
        details={},
    )


def test_provider_event_key_uses_action_id_when_present():
    event = _make_event(action_id="9001")
    assert _provider_event_key(event) == "bolt:e1:4:9001"


def test_provider_event_key_falls_back_to_content_hash():
    event = _make_event(action_id="", content_hash="feedface")
    assert _provider_event_key(event) == "bolt:e1:hash:feedface"


def test_sequence_digit_action_id_modulo_32767():
    event = _make_event(action_id="50000")
    # 50000 % 32767 = 17233 (hand-computed)
    assert _sequence(event) == 17233


def test_sequence_game_end_gets_reserved_slot():
    event = _make_event(action_id="", play_type="game_end")
    assert _sequence(event) == 32766


def test_sequence_period_score_gets_reserved_slot():
    event = _make_event(action_id="", play_type="period_score")
    assert _sequence(event) == 32765


def test_play_to_row_preserves_details_and_injects_ingest_metadata():
    event = _make_event(action_id="77")
    event.details["player"] = "Curry"
    event.details["team"] = "GSW"

    row = _play_to_row(event)

    assert row["provider_event_key"] == "bolt:e1:4:77"
    assert row["sequence"] == 77
    assert row["player"] == "Curry"
    assert row["team"] == "GSW"
    assert row["details"]["_ingest"] == {
        "provider": "bolt",
        "stream": 4,
        "action_id": "77",
    }


def test_record_appends_to_pending_and_hot_tier():
    store = PBPStore()
    event = _make_event(action_id="1")
    store.record(event)

    assert len(store._pending) == 1
    assert store.get_live_state("e1") is event


def test_get_history_returns_recent_events_in_order():
    store = PBPStore()
    for i in range(5):
        store.record(_make_event(action_id=str(i)))

    recent = store.get_history("e1", n=3)
    assert [e.action_id for e in recent] == ["2", "3", "4"]


async def _failing_persist(_rows: list[dict[str, Any]]) -> int:
    raise RuntimeError("simulated DB failure")


@pytest.mark.asyncio
async def test_repeated_failures_split_batch():
    """After ``PBP_POISON_BATCH_FAILURES`` same-batch failures on a
    multi-row batch, the batch should be split in half for the next
    attempt — isolating a poisoned row from dragging a healthy batch."""
    store = PBPStore()
    store._persist_rows = _failing_persist  # type: ignore[method-assign]

    for i in range(4):
        store.record(_make_event(action_id=str(i)))
    assert len(store._pending) == 4

    # Each call to drain() picks up all 4 (initial batch_size == len(pending)).
    # Each call counts as a same-batch failure since signatures match.
    for _ in range(PBP_POISON_BATCH_FAILURES):
        inserted = await store.drain()
        assert inserted == 0

    # After the Nth failure, future batches should be capped at 2 (len // 2).
    assert store._forced_batch_size == 2
    # Rows stay in pending, not lost.
    assert len(store._pending) == 4


@pytest.mark.asyncio
async def test_single_row_repeated_failure_quarantines():
    """A single poisoned row that repeatedly fails must be quarantined
    so the next drain can make progress on healthy rows."""
    store = PBPStore()
    store._persist_rows = _failing_persist  # type: ignore[method-assign]

    store.record(_make_event(action_id="1"))

    for _ in range(PBP_POISON_BATCH_FAILURES):
        await store.drain()

    assert len(store._pending) == 0
    assert len(store._quarantined) == 1
    assert store._quarantined_rows == 1


@pytest.mark.asyncio
async def test_drain_noop_when_empty():
    store = PBPStore()
    assert await store.drain() == 0


@pytest.mark.asyncio
async def test_drain_noop_when_persistence_disabled(monkeypatch):
    store = PBPStore()
    store.record(_make_event())

    monkeypatch.setattr("services.pbp.store.PERSIST_PBP_EVENTS", False)
    inserted = await store.drain()
    assert inserted == 0
    assert len(store._pending) == 0  # cleared even when disabled


def test_stats_preserves_health_contract_keys():
    """``main._apply_pbp_health`` reads these exact keys — rename = silent regression."""
    store = PBPStore()
    store.record(_make_event())
    stats = store.get_stats()

    # These are the keys main.py consumes today. The plan requires preservation.
    required = {
        "pending_rows",
        "consecutive_flush_failures",
        "quarantined_rows",
        "seconds_since_last_flush_success",
    }
    missing = required - set(stats)
    assert not missing, f"Missing health-contract keys: {missing}"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
