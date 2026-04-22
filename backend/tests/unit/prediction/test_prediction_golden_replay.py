"""Golden fixture replay tests for prediction state."""

from __future__ import annotations

import pytest

from prediction.core.hashing.canonical import CanonicalHashError, canonical_sha256
from prediction.pipeline.adapters.envelopes import EngineEventEnvelopeV1
from prediction.pipeline.state.replay import (
    ReplayStateError,
    build_context_from_envelopes,
    build_snapshot_at_watermark,
    ordered_envelopes,
)
from tests.unit.prediction.helpers import (
    golden_request,
    load_expected_hashes,
    load_golden_envelopes,
)


def test_golden_context_excludes_late_odds_correction_by_receive_watermark() -> None:
    """Late old-event-time odds correction is unavailable at the watermark."""
    envelopes = load_golden_envelopes()
    request = golden_request()
    context = build_context_from_envelopes(envelopes, request)
    expected_hashes = load_expected_hashes()

    assert context.streaming_context_hash == expected_hashes["streaming_context_hash"]
    assert context.market_state.current_home_spread_points == "-4.500000"
    assert context.market_state.home_cover_threshold_points == "4.500000"
    assert context.game_state.period == 4
    assert context.game_state.clock_seconds_remaining == 300
    assert context.game_state.score_home == 90
    assert context.game_state.score_away == 88
    assert context.game_state.score_margin_home == 2
    assert context.game_state.total_points == 178
    assert context.max_received_ts_us == 10_100_000
    assert "948fa1e1c6a65883e847b146ac33b7795037879247a534b9c60c550a615bd186" not in (
        context.source_payload_hashes
    )


def test_snapshot_at_watermark_is_closed_and_hashed() -> None:
    """SnapshotAtWatermarkV1 records the same availability boundary."""
    snapshot = build_snapshot_at_watermark(load_golden_envelopes(), golden_request())
    expected_hashes = load_expected_hashes()

    assert snapshot.snapshot_hash == expected_hashes["snapshot_hash"]
    assert snapshot.max_received_ts_us <= snapshot.prediction_receive_watermark_us
    assert snapshot.source_payload_hashes == [
        "bd9bfee88cf49eec78d2e16ff521f1cee763c723ca6485e19fd254e5d715d178",
        "15cc79f77b5527a9e2a90c3b0c8d33d65a1ed3c69d39f641ae39368f1f96be4c",
        "ae39d3a12a0c816c481aa6bd3e78ba0b9a45e30f60d99bef01ac58fc00943c5b",
    ]


def test_equal_timestamps_sort_by_documented_replay_key() -> None:
    """Replay ordering uses source priority, partition, sequence, and identity."""
    envelopes = [
        _minimal_envelope("d", source_priority=1, partition_id=1, partition_seq=1),
        _minimal_envelope("b", source_priority=1, partition_id=0, partition_seq=2),
        _minimal_envelope("a", source_priority=1, partition_id=0, partition_seq=1),
        _minimal_envelope("e", source_priority=1, partition_id=1, partition_seq=1),
        _minimal_envelope("c", source_priority=0, partition_id=9, partition_seq=9),
    ]

    assert [envelope.identity_key for envelope in ordered_envelopes(envelopes)] == [
        "c",
        "a",
        "b",
        "d",
        "e",
    ]


def test_legacy_approx_rows_are_rejected_for_hard_parity() -> None:
    """Hard replay parity excludes weak legacy ordering rows."""
    legacy = _minimal_envelope(
        "legacy",
        source_priority=0,
        partition_id=0,
        partition_seq=0,
    ).model_copy(update={"ordering_quality": "legacy_approx"})

    with pytest.raises(ReplayStateError, match="legacy approximate"):
        ordered_envelopes([legacy])

    assert ordered_envelopes([legacy], allow_legacy_approx=True)[0] == legacy


def test_future_event_time_received_before_watermark_is_excluded_from_state() -> None:
    """Semantic future events do not enter features even if already received."""
    envelopes = load_golden_envelopes()
    future_payload = {
        "payload_type": "pbp_state",
        "event_id": "nba_fixture_001",
        "sport_key": "basketball_nba",
        "status": "live",
        "period": 4,
        "clock_seconds_remaining": 299,
        "is_overtime": False,
        "score_home": 99,
        "score_away": 88,
        "possession_team_id": None,
    }
    envelopes.append(
        EngineEventEnvelopeV1(
            event_ts_us=10_000_001,
            provider_ts_us=10_000_001,
            received_ts_us=10_200_000,
            source="play_by_play",
            source_priority=2,
            partition_id=0,
            partition_seq=99,
            identity_key="future_pbp_received_before_watermark",
            payload_hash=canonical_sha256(future_payload),
            normalizer_version="fixture.normalizer.v1",
            ordering_quality="exact",
            payload=future_payload,
        )
    )

    context = build_context_from_envelopes(envelopes, golden_request())

    assert context.game_state.score_home == 90
    assert context.game_state.clock_seconds_remaining == 300


def test_replay_rejects_corrupt_payload_hashes() -> None:
    """Replay validates source payload hashes before folding state."""
    envelopes = load_golden_envelopes()
    envelopes[0] = envelopes[0].model_copy(update={"payload_hash": "0" * 64})

    with pytest.raises(CanonicalHashError, match="payload hash mismatch"):
        build_context_from_envelopes(envelopes, golden_request())


def test_replay_does_not_fold_unrelated_event_state() -> None:
    """Mixed-event exports cannot overwrite the requested game's state."""
    envelopes = load_golden_envelopes()
    foreign_payload = {
        "payload_type": "pbp_state",
        "event_id": "other_fixture",
        "sport_key": "basketball_nba",
        "status": "live",
        "period": 4,
        "clock_seconds_remaining": 100,
        "is_overtime": False,
        "score_home": 120,
        "score_away": 80,
        "possession_team_id": None,
    }
    envelopes.append(
        EngineEventEnvelopeV1(
            event_ts_us=10_000_000,
            provider_ts_us=10_000_000,
            received_ts_us=10_200_000,
            source="play_by_play",
            source_priority=2,
            partition_id=0,
            partition_seq=100,
            identity_key="other_fixture:pbp",
            payload_hash=canonical_sha256(foreign_payload),
            normalizer_version="fixture.normalizer.v1",
            ordering_quality="exact",
            payload=foreign_payload,
        )
    )

    context = build_context_from_envelopes(envelopes, golden_request())

    assert context.event_id == "nba_fixture_001"
    assert context.game_state.score_home == 90
    assert context.game_state.score_away == 88


def test_replay_fails_on_conflicting_market_identity() -> None:
    """A matching market key with a different event id is a hard data error."""
    envelopes = load_golden_envelopes()
    bad_payload = dict(envelopes[1].payload)
    bad_payload["event_id"] = "other_fixture"
    envelopes[1] = envelopes[1].model_copy(
        update={"payload": bad_payload, "payload_hash": canonical_sha256(bad_payload)}
    )

    with pytest.raises(ReplayStateError, match="market_key matched"):
        build_context_from_envelopes(envelopes, golden_request())


def _minimal_envelope(
    identity_key: str,
    *,
    source_priority: int,
    partition_id: int,
    partition_seq: int,
) -> EngineEventEnvelopeV1:
    payload = {
        "payload_type": "market_metadata",
        "event_id": "e",
        "sport_key": "basketball_nba",
    }
    return EngineEventEnvelopeV1(
        event_ts_us=1,
        provider_ts_us=1,
        received_ts_us=1,
        source="market_metadata",
        source_priority=source_priority,
        partition_id=partition_id,
        partition_seq=partition_seq,
        identity_key=identity_key,
        payload_hash=canonical_sha256(payload),
        normalizer_version="fixture.normalizer.v1",
        ordering_quality="exact",
        payload=payload,
    )
