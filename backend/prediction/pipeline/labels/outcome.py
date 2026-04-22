"""Outcome label helpers for spread fixtures."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from prediction.pipeline.adapters.envelopes import (
    EngineEventEnvelopeV1,
    replay_sort_key,
)


@dataclass(frozen=True, slots=True)
class SpreadOutcomeLabel:
    """Resolved home-spread outcome label for one fixture example."""

    final_home_margin: int | None
    home_cover_threshold_points: str
    label_value: bool | None
    exclusion_reason: str | None
    label_resolution_received_ts_us: int | None


def resolve_home_spread_label(
    envelopes: list[EngineEventEnvelopeV1],
    *,
    event_id: str,
    threshold_points: str | None,
    ambiguous_market: bool = False,
) -> SpreadOutcomeLabel:
    """Resolve win/loss/push/unresolved/ambiguous outcomes from terminal rows."""
    if threshold_points is None:
        return _excluded_label("0.000000", "ambiguous_market")
    if ambiguous_market:
        return _excluded_label(threshold_points, "ambiguous_market")

    terminal = _terminal_result(envelopes, event_id)
    if terminal is None:
        return _excluded_label(threshold_points, "unresolved_result")
    return _settle_home_spread_label(terminal, threshold_points)


def _excluded_label(threshold_points: str, reason: str) -> SpreadOutcomeLabel:
    """Return an unresolved or excluded spread label."""
    return SpreadOutcomeLabel(None, threshold_points, None, reason, None)


def _terminal_result(
    envelopes: list[EngineEventEnvelopeV1],
    event_id: str,
) -> EngineEventEnvelopeV1 | None:
    """Return the latest terminal result envelope for an event."""
    terminal = None
    for envelope in sorted(envelopes, key=replay_sort_key):
        if _is_terminal_result(envelope, event_id):
            terminal = envelope
    return terminal


def _is_terminal_result(envelope: EngineEventEnvelopeV1, event_id: str) -> bool:
    """Return true for terminal result envelopes matching the event."""
    return (
        envelope.payload.get("payload_type") == "terminal_result"
        and envelope.payload.get("event_id") == event_id
    )


def _settle_home_spread_label(
    terminal: EngineEventEnvelopeV1,
    threshold_points: str,
) -> SpreadOutcomeLabel:
    """Settle the binary home-spread cover label from terminal score."""
    home_score = int(terminal.payload["final_score_home"])
    away_score = int(terminal.payload["final_score_away"])
    margin = home_score - away_score
    threshold = Decimal(threshold_points)
    if Decimal(margin) == threshold:
        return SpreadOutcomeLabel(
            margin,
            threshold_points,
            None,
            "push",
            terminal.received_ts_us,
        )
    return SpreadOutcomeLabel(
        margin,
        threshold_points,
        Decimal(margin) > threshold,
        None,
        terminal.received_ts_us,
    )
