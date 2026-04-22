"""Fixture-shaped Engine V2 replay and snapshot contracts."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import field_validator

from prediction.core.contracts.common import HashValidatedModel, reject_float_values

EnvelopeSource = Literal["market_metadata", "odds", "play_by_play"]
OrderingQuality = Literal["exact", "legacy_approx"]


class EngineEventEnvelopeV1(HashValidatedModel):
    """Python fixture contract mirroring the Engine V2 modeling envelope."""

    schema_version: Literal["engine_event_envelope.v1"] = (
        "engine_event_envelope.v1"
    )
    event_ts_us: int
    provider_ts_us: int | None = None
    received_ts_us: int
    source: EnvelopeSource
    source_priority: int
    partition_id: int
    partition_seq: int
    identity_key: str
    payload_hash: str
    normalizer_version: str
    ordering_quality: OrderingQuality = "exact"
    payload: dict[str, Any]

    @field_validator("payload")
    @classmethod
    def _validate_payload(cls, value: dict[str, Any]) -> dict[str, Any]:
        reject_float_values(value, path="payload")
        return value


class SnapshotAtWatermarkV1(HashValidatedModel):
    """Synthetic snapshot-at-watermark wrapper used as a parity oracle."""

    schema_version: Literal["snapshot_at_watermark.v1"] = (
        "snapshot_at_watermark.v1"
    )
    event_id: str
    market_key: str | None = None
    prediction_event_ts_us: int
    prediction_receive_watermark_us: int
    max_event_ts_us: int
    max_provider_ts_us: int | None = None
    max_received_ts_us: int
    engine_contract_version: str
    normalizer_version: str
    source_payload_hashes: list[str]
    snapshot_hash: str
    market_snapshot: dict[str, Any] | None = None
    game_state_snapshot: dict[str, Any] | None = None

    @field_validator("market_snapshot", "game_state_snapshot")
    @classmethod
    def _validate_snapshots(
        cls,
        value: dict[str, Any] | None,
    ) -> dict[str, Any] | None:
        if value is None:
            return value
        reject_float_values(value, path="snapshot")
        return value

    def assert_watermark_closed(self) -> None:
        """Fail when the snapshot includes data received after the watermark."""
        if self.max_received_ts_us > self.prediction_receive_watermark_us:
            raise ValueError("snapshot max_received_ts_us exceeds prediction watermark")


def replay_sort_key(envelope: EngineEventEnvelopeV1) -> tuple[int, int, int, int, str]:
    """Return the documented deterministic replay ordering key."""
    return (
        envelope.event_ts_us,
        envelope.source_priority,
        envelope.partition_id,
        envelope.partition_seq,
        envelope.identity_key,
    )
