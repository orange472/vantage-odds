"""Shared helpers for prediction unit tests."""

from __future__ import annotations

import json
from pathlib import Path

from prediction.pipeline.adapters.envelopes import EngineEventEnvelopeV1
from prediction.pipeline.state.replay import ReplayRequest

FIXTURE_DIR = Path(
    "tests/data/prediction/golden/nba_live_spread_watermark_v1"
)


def load_golden_envelopes() -> list[EngineEventEnvelopeV1]:
    """Load the synthetic golden replay fixture."""
    payload = json.loads((FIXTURE_DIR / "envelopes.json").read_text())
    return [EngineEventEnvelopeV1.model_validate(item) for item in payload]


def load_expected_hashes() -> dict[str, str]:
    """Load checked-in expected hash constants for the golden fixture."""
    return json.loads((FIXTURE_DIR / "expected_hashes.json").read_text())


def golden_request() -> ReplayRequest:
    """Return the prediction request for the golden fixture."""
    return ReplayRequest(
        fixture_id="nba_live_spread_watermark_v1",
        event_id="nba_fixture_001",
        market_key="nba_fixture_001:spread:full_game",
        side_key="home",
        side_role="home",
        prediction_event_ts_us=10_000_000,
        prediction_receive_watermark_us=10_500_000,
    )
