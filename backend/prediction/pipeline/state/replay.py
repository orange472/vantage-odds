"""Deterministic fixture replay into StreamingContextV1."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from prediction.core.contracts.context import (
    BookQuoteV1,
    GameStateV1,
    MarketStateV1,
    StreamingContextV1,
    StreamingWindowV1,
    context_without_hash,
)
from prediction.core.hashing.canonical import (
    CanonicalHashError,
    canonical_sha256,
    model_with_hash,
)
from prediction.pipeline.adapters.envelopes import (
    EngineEventEnvelopeV1,
    SnapshotAtWatermarkV1,
    replay_sort_key,
)

STATE_BUILDER_VERSION = "prediction_state_builder.fixture.v1"
ENGINE_CONTRACT_VERSION = "engine_event_envelope.fixture.v1"


class ReplayStateError(ValueError):
    """Raised when fixture replay cannot produce deterministic state."""


@dataclass(slots=True)
class ReplayRequest:
    """Prediction timestamp and identity requested from a fixture replay."""

    fixture_id: str
    event_id: str
    market_key: str
    side_key: str
    side_role: str
    prediction_event_ts_us: int
    prediction_receive_watermark_us: int


@dataclass(slots=True)
class _ReplayAccumulator:
    metadata: dict[str, Any] | None = None
    game_payload: dict[str, Any] | None = None
    latest_quotes: list[BookQuoteV1] = field(default_factory=list)
    latest_odds_payload: dict[str, Any] | None = None
    pbp_hashes: list[str] = field(default_factory=list)
    odds_hashes: list[str] = field(default_factory=list)
    source_hashes: list[str] = field(default_factory=list)
    max_event_ts_us: int = 0
    max_provider_ts_us: int | None = None
    max_received_ts_us: int = 0
    max_market_event_ts_us: int = 0
    max_market_received_ts_us: int = 0


def ordered_envelopes(
    envelopes: list[EngineEventEnvelopeV1],
    *,
    allow_legacy_approx: bool = False,
) -> list[EngineEventEnvelopeV1]:
    """Return envelopes sorted by the Engine V2 deterministic replay key."""
    if not allow_legacy_approx:
        legacy = [
            envelope.identity_key
            for envelope in envelopes
            if envelope.ordering_quality == "legacy_approx"
        ]
        if legacy:
            raise ReplayStateError(f"legacy approximate rows not allowed: {legacy}")
    return sorted(envelopes, key=replay_sort_key)


def validate_payload_hashes(envelopes: list[EngineEventEnvelopeV1]) -> None:
    """Validate every envelope payload hash against canonical payload JSON."""
    for envelope in envelopes:
        actual = canonical_sha256(envelope.payload)
        if actual != envelope.payload_hash:
            raise CanonicalHashError(
                f"payload hash mismatch for {envelope.identity_key}: "
                f"expected {actual}, got {envelope.payload_hash}"
            )


def eligible_state_envelopes(
    envelopes: list[EngineEventEnvelopeV1],
    request: ReplayRequest,
) -> list[EngineEventEnvelopeV1]:
    """Return envelopes available for state without crossing time guards."""
    eligible: list[EngineEventEnvelopeV1] = []
    for envelope in ordered_envelopes(envelopes):
        if envelope.received_ts_us > request.prediction_receive_watermark_us:
            continue
        if envelope.event_ts_us > request.prediction_event_ts_us:
            continue
        if _matches_replay_request(envelope, request):
            eligible.append(envelope)
    return eligible


def build_context_from_envelopes(
    envelopes: list[EngineEventEnvelopeV1],
    request: ReplayRequest,
    *,
    validate_payload_hash: bool = True,
) -> StreamingContextV1:
    """Replay eligible envelopes into a hashed StreamingContextV1."""
    if validate_payload_hash:
        validate_payload_hashes(envelopes)
    eligible = eligible_state_envelopes(envelopes, request)
    accumulator = _fold_envelopes(eligible)
    snapshot = build_snapshot_at_watermark(envelopes, request)
    context = context_without_hash(
        **_context_payload(envelopes, request, accumulator, snapshot, eligible)
    )
    return model_with_hash(context, "streaming_context_hash")


def _context_payload(
    envelopes: list[EngineEventEnvelopeV1],
    request: ReplayRequest,
    accumulator: _ReplayAccumulator,
    snapshot: SnapshotAtWatermarkV1,
    eligible: list[EngineEventEnvelopeV1],
) -> dict[str, Any]:
    """Build the unhashed StreamingContextV1 payload from replay parts."""
    metadata = _required_metadata(accumulator)
    game_state = _build_game_state(accumulator)
    market_state = _build_market_state(accumulator)
    return {
        "context_id": (
            f"{request.fixture_id}:{request.event_id}:{request.market_key}:"
            f"{request.prediction_event_ts_us}:"
            f"{request.prediction_receive_watermark_us}"
        ),
        "event_id": request.event_id,
        "sport_key": metadata["sport_key"],
        "league": metadata["league"],
        "season": metadata["season"],
        "season_type": metadata.get("season_type"),
        "market_key": request.market_key,
        "market_type": metadata["market_type"],
        "side_key": request.side_key,
        "side_role": request.side_role,
        "line": metadata.get("line"),
        "prediction_event_ts_us": request.prediction_event_ts_us,
        "prediction_receive_watermark_us": request.prediction_receive_watermark_us,
        "home_team_id": metadata["home_team_id"],
        "away_team_id": metadata["away_team_id"],
        "player_ids": [],
        "book_ids": sorted({quote.book_id for quote in market_state.latest_quotes}),
        "game_state": game_state,
        "market_state": market_state,
        "streaming_window": _streaming_window(metadata, accumulator, eligible),
        "engine_contract_version": ENGINE_CONTRACT_VERSION,
        "normalizer_version": _normalizer_version(envelopes),
        "state_builder_version": STATE_BUILDER_VERSION,
        "feature_context_config_hash": _feature_context_config_hash(request),
        "max_event_ts_us": accumulator.max_event_ts_us,
        "max_provider_ts_us": accumulator.max_provider_ts_us,
        "max_received_ts_us": accumulator.max_received_ts_us,
        "replay_export_identity": request.fixture_id,
        "snapshot_hash": snapshot.snapshot_hash,
        "source_payload_hashes": accumulator.source_hashes,
    }


def _streaming_window(
    metadata: dict[str, Any],
    accumulator: _ReplayAccumulator,
    eligible: list[EngineEventEnvelopeV1],
) -> StreamingWindowV1:
    """Build the bounded feature window for the replayed context."""
    return StreamingWindowV1(
        lookback_seconds=metadata.get("lookback_seconds", 900),
        pbp_event_hashes=accumulator.pbp_hashes,
        odds_event_hashes=accumulator.odds_hashes,
        min_event_ts_us=min((envelope.event_ts_us for envelope in eligible), default=None),
        max_event_ts_us=accumulator.max_event_ts_us or None,
        max_received_ts_us=accumulator.max_received_ts_us,
    )


def _feature_context_config_hash(request: ReplayRequest) -> str:
    """Hash the replay state-builder config that produced the context."""
    return canonical_sha256(
        {
            "state_builder_version": STATE_BUILDER_VERSION,
            "fixture_id": request.fixture_id,
        }
    )


def build_snapshot_at_watermark(
    envelopes: list[EngineEventEnvelopeV1],
    request: ReplayRequest,
) -> SnapshotAtWatermarkV1:
    """Build the fixture SnapshotAtWatermarkV1 parity wrapper."""
    validate_payload_hashes(envelopes)
    accumulator = _fold_envelopes(eligible_state_envelopes(envelopes, request))
    metadata = _required_metadata(accumulator)
    game_state = _build_game_state(accumulator)
    market_state = _build_market_state(accumulator)
    snapshot = SnapshotAtWatermarkV1(
        event_id=request.event_id,
        market_key=request.market_key,
        prediction_event_ts_us=request.prediction_event_ts_us,
        prediction_receive_watermark_us=request.prediction_receive_watermark_us,
        max_event_ts_us=accumulator.max_event_ts_us,
        max_provider_ts_us=accumulator.max_provider_ts_us,
        max_received_ts_us=accumulator.max_received_ts_us,
        engine_contract_version=ENGINE_CONTRACT_VERSION,
        normalizer_version=_normalizer_version(envelopes),
        source_payload_hashes=accumulator.source_hashes,
        snapshot_hash="0" * 64,
        market_snapshot={
            "market_key": request.market_key,
            "event_id": request.event_id,
            "sport_key": metadata["sport_key"],
            "market_type": metadata["market_type"],
            "line": metadata.get("line"),
            "state": market_state.model_dump(mode="python"),
        },
        game_state_snapshot={
            "event_id": request.event_id,
            "sport_key": metadata["sport_key"],
            "state": game_state.model_dump(mode="python"),
        },
    )
    snapshot = model_with_hash(snapshot, "snapshot_hash")
    snapshot.assert_watermark_closed()
    return snapshot


def _fold_envelopes(envelopes: list[EngineEventEnvelopeV1]) -> _ReplayAccumulator:
    accumulator = _ReplayAccumulator()
    for envelope in envelopes:
        _record_envelope_bounds(accumulator, envelope)
        _fold_envelope_payload(accumulator, envelope)
    return accumulator


def _record_envelope_bounds(
    accumulator: _ReplayAccumulator,
    envelope: EngineEventEnvelopeV1,
) -> None:
    """Record source hashes and max replay timestamps."""
    accumulator.source_hashes.append(envelope.payload_hash)
    accumulator.max_event_ts_us = max(accumulator.max_event_ts_us, envelope.event_ts_us)
    accumulator.max_received_ts_us = max(
        accumulator.max_received_ts_us,
        envelope.received_ts_us,
    )
    if envelope.provider_ts_us is not None:
        accumulator.max_provider_ts_us = _max_optional_timestamp(
            accumulator.max_provider_ts_us,
            envelope.provider_ts_us,
        )


def _max_optional_timestamp(current: int | None, candidate: int) -> int:
    """Return the maximum timestamp when the current value may be absent."""
    if current is None:
        return candidate
    return max(current, candidate)


def _fold_envelope_payload(
    accumulator: _ReplayAccumulator,
    envelope: EngineEventEnvelopeV1,
) -> None:
    """Fold one supported payload into the replay accumulator."""
    payload_type = envelope.payload.get("payload_type")
    if payload_type == "market_metadata":
        accumulator.metadata = envelope.payload
        return
    if payload_type == "odds_tick":
        _fold_odds(envelope, accumulator)
        return
    if payload_type == "pbp_state":
        accumulator.game_payload = envelope.payload
        accumulator.pbp_hashes.append(envelope.payload_hash)
        return
    if payload_type == "terminal_result":
        return
    raise ReplayStateError(f"unsupported payload_type: {payload_type}")


def _fold_odds(
    envelope: EngineEventEnvelopeV1,
    accumulator: _ReplayAccumulator,
) -> None:
    payload = envelope.payload
    accumulator.latest_odds_payload = payload
    accumulator.odds_hashes.append(envelope.payload_hash)
    accumulator.max_market_event_ts_us = max(
        accumulator.max_market_event_ts_us,
        envelope.event_ts_us,
    )
    accumulator.max_market_received_ts_us = max(
        accumulator.max_market_received_ts_us,
        envelope.received_ts_us,
    )
    latest_quotes: list[BookQuoteV1] = []
    for quote in payload["quotes"]:
        latest_quotes.append(
            BookQuoteV1(
                book_id=quote["book_id"],
                outcome_id=quote["outcome_id"],
                side_key=quote["side_key"],
                american_odds=quote.get("american_odds"),
                decimal_odds=quote.get("decimal_odds"),
                fair_probability=quote.get("fair_probability"),
                quote_event_ts_us=envelope.event_ts_us,
                quote_provider_ts_us=envelope.provider_ts_us,
                quote_received_ts_us=envelope.received_ts_us,
                payload_hash=envelope.payload_hash,
                is_stale=quote.get("is_stale", False),
                is_exchange=quote.get("is_exchange", False),
            )
        )
    accumulator.latest_quotes = latest_quotes


def _build_game_state(accumulator: _ReplayAccumulator) -> GameStateV1:
    payload = accumulator.game_payload
    if payload is None:
        raise ReplayStateError("fixture did not produce game state")
    score_home = int(payload["score_home"])
    score_away = int(payload["score_away"])
    return GameStateV1(
        status=payload["status"],
        period=int(payload["period"]),
        clock_seconds_remaining=payload.get("clock_seconds_remaining"),
        is_overtime=bool(payload["is_overtime"]),
        score_home=score_home,
        score_away=score_away,
        score_margin_home=score_home - score_away,
        total_points=score_home + score_away,
        possession_team_id=payload.get("possession_team_id"),
        max_event_ts_us=accumulator.max_event_ts_us,
        max_received_ts_us=accumulator.max_received_ts_us,
    )


def _build_market_state(accumulator: _ReplayAccumulator) -> MarketStateV1:
    payload = accumulator.latest_odds_payload
    if payload is None:
        raise ReplayStateError("fixture did not produce market state")
    flags = payload.get("market_exclusion_flags", [])
    return MarketStateV1(
        current_home_spread_points=payload.get("current_home_spread_points"),
        home_cover_threshold_points=payload.get("home_cover_threshold_points"),
        latest_quotes=accumulator.latest_quotes,
        fair_odds_available=bool(payload.get("fair_odds_available", False)),
        fair_decimal_odds=payload.get("fair_decimal_odds", {}),
        fair_probabilities=payload.get("fair_probabilities", {}),
        fair_probability_ci_lo=payload.get("fair_probability_ci_lo", {}),
        fair_probability_ci_hi=payload.get("fair_probability_ci_hi", {}),
        book_count=int(payload.get("book_count", len(accumulator.latest_quotes))),
        n_complete=int(payload.get("n_complete", 0)),
        n_eff=payload.get("n_eff"),
        grade=payload.get("grade", "F"),
        grade_score=payload.get("grade_score"),
        mean_decay=payload.get("mean_decay"),
        stale_book_count=int(payload.get("stale_book_count", 0)),
        consensus_dispersion=payload.get("consensus_dispersion"),
        market_exclusion_flags=flags,
        is_suspended=bool(payload.get("is_suspended", False)),
        is_ambiguous=bool(payload.get("is_ambiguous", False)),
        max_event_ts_us=accumulator.max_market_event_ts_us,
        max_received_ts_us=accumulator.max_market_received_ts_us,
    )


def _required_metadata(accumulator: _ReplayAccumulator) -> dict[str, Any]:
    if accumulator.metadata is None:
        raise ReplayStateError("fixture did not include market metadata")
    return accumulator.metadata


def _normalizer_version(envelopes: list[EngineEventEnvelopeV1]) -> str:
    versions = {envelope.normalizer_version for envelope in envelopes}
    if not versions:
        raise ReplayStateError("empty envelope fixture")
    if len(versions) != 1:
        raise ReplayStateError(f"multiple normalizer versions: {sorted(versions)}")
    return next(iter(versions))


def _matches_replay_request(
    envelope: EngineEventEnvelopeV1,
    request: ReplayRequest,
) -> bool:
    event_id = envelope.payload.get("event_id")
    market_key = envelope.payload.get("market_key")
    payload_type = envelope.payload.get("payload_type")
    if not isinstance(event_id, str):
        raise ReplayStateError(f"{envelope.identity_key} missing event_id")
    if payload_type == "odds_tick":
        return _matches_odds_envelope(event_id, market_key, request)
    if payload_type == "market_metadata":
        return _matches_metadata_envelope(event_id, market_key, request)
    if payload_type in {"pbp_state", "terminal_result"}:
        return event_id == request.event_id
    raise ReplayStateError(f"unsupported payload_type: {payload_type}")


def _matches_odds_envelope(
    event_id: str,
    market_key: Any,
    request: ReplayRequest,
) -> bool:
    """Match odds payloads while rejecting conflicting market identity."""
    if market_key == request.market_key and event_id != request.event_id:
        raise ReplayStateError("odds market_key matched but event_id differed")
    if event_id == request.event_id and market_key not in {request.market_key, None}:
        raise ReplayStateError("event_id matched but odds market_key differed")
    return event_id == request.event_id and market_key == request.market_key


def _matches_metadata_envelope(
    event_id: str,
    market_key: Any,
    request: ReplayRequest,
) -> bool:
    """Match metadata payloads while rejecting conflicting event identity."""
    if market_key == request.market_key and event_id != request.event_id:
        raise ReplayStateError("metadata market_key matched but event_id differed")
    return event_id == request.event_id and market_key == request.market_key
