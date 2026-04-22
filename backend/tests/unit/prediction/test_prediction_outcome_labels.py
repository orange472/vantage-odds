"""Outcome label edge-case tests."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from typing import cast

from prediction.core.hashing.canonical import canonical_sha256
from prediction.pipeline.adapters.envelopes import EngineEventEnvelopeV1
from prediction.pipeline.adapters.timescale import ProjectedMarketSnapshot
from prediction.pipeline.labels.full_game import (
    FullGameResult,
    _match_scoreboard_results,
    _ScoreboardResult,
    resolve_full_game_label,
)
from prediction.pipeline.labels.outcome import resolve_home_spread_label


def test_home_spread_label_win_loss_push_unresolved_and_ambiguous() -> None:
    """Outcome labels cover the first fixture edge cases by hand."""
    assert _label(102, 96, "4.500000").label_value is True
    assert _label(100, 96, "4.500000").label_value is False

    push = _label(100, 96, "4.000000")
    assert push.label_value is None
    assert push.exclusion_reason == "push"

    unresolved = resolve_home_spread_label(
        [],
        event_id="nba_fixture_001",
        threshold_points="4.500000",
    )
    assert unresolved.label_value is None
    assert unresolved.exclusion_reason == "unresolved_result"

    ambiguous = resolve_home_spread_label(
        [_terminal(102, 96)],
        event_id="nba_fixture_001",
        threshold_points="4.500000",
        ambiguous_market=True,
    )
    assert ambiguous.label_value is None
    assert ambiguous.exclusion_reason == "ambiguous_market"


def test_full_game_market_labels_cover_moneyline_spread_total_and_push() -> None:
    """Full-game labels settle selected sides with hand-computed outcomes."""
    result = FullGameResult(
        event_id="game",
        home_team="Knicks",
        away_team="Nets",
        final_home_score=102,
        final_away_score=96,
    )

    assert resolve_full_game_label(_fg("moneyline"), "home", result).label_value is True
    assert resolve_full_game_label(_fg("moneyline"), "away", result).label_value is False
    assert (
        resolve_full_game_label(_fg("spread", "-4.500000"), "home", result).label_value
        is True
    )
    assert (
        resolve_full_game_label(_fg("spread", "-4.500000"), "away", result).label_value
        is False
    )
    assert (
        resolve_full_game_label(_fg("total", "197.500000"), "over", result).label_value
        is True
    )
    assert (
        resolve_full_game_label(_fg("total", "197.500000"), "under", result).label_value
        is False
    )

    spread_push = resolve_full_game_label(_fg("spread", "-6.000000"), "home", result)
    total_push = resolve_full_game_label(_fg("total", "198.000000"), "over", result)

    assert spread_push.label_value is None
    assert spread_push.exclusion_reason == "push"
    assert total_push.label_value is None
    assert total_push.exclusion_reason == "push"

    mismatch = resolve_full_game_label(
        _fg("moneyline"),
        "home",
        FullGameResult(
            event_id="game",
            home_team="Nets",
            away_team="Knicks",
            final_home_score=102,
            final_away_score=96,
        ),
    )
    assert mismatch.label_value is None
    assert mismatch.exclusion_reason == "terminal_team_mismatch"

    wrong_event = resolve_full_game_label(
        _fg("moneyline"),
        "home",
        FullGameResult(
            event_id="other_game",
            home_team="Knicks",
            away_team="Nets",
            final_home_score=102,
            final_away_score=96,
        ),
    )
    assert wrong_event.label_value is None
    assert wrong_event.exclusion_reason == "terminal_event_mismatch"


def test_nba_api_scoreboard_matching_uses_event_date() -> None:
    """Same-team scoreboard matches require the event's local NBA game date."""
    snapshot = _fg(
        "moneyline",
        event_id="game",
        commence_time_us=_ts_us(2026, 4, 15, 23, 30),
    )
    matched = _match_scoreboard_results(
        [snapshot],
        [
            _scoreboard_result("old", 2026, 4, 14, 88, 80),
            _scoreboard_result("right", 2026, 4, 15, 102, 96),
        ],
    )

    assert matched.ambiguous_event_ids == set()
    assert matched.results_by_event_id["game"].source_game_id == "right"
    assert matched.results_by_event_id["game"].final_home_score == 102


def _label(home: int, away: int, threshold: str):
    return resolve_home_spread_label(
        [_terminal(home, away)],
        event_id="nba_fixture_001",
        threshold_points=threshold,
    )


def _fg(
    market_type: str,
    line: str | None = None,
    *,
    event_id: str = "game",
    commence_time_us: int | None = None,
) -> ProjectedMarketSnapshot:
    """Build the minimal projected snapshot shape needed by label tests."""
    return cast(
        ProjectedMarketSnapshot,
        SimpleNamespace(
            event_id=event_id,
            market_type=market_type,
            market_period="full",
            line=line,
            home_team="Knicks",
            away_team="Nets",
            commence_time_us=commence_time_us,
            prediction_event_ts_us=_ts_us(2026, 4, 15, 23, 30),
        ),
    )


def _scoreboard_result(
    source_game_id: str,
    year: int,
    month: int,
    day: int,
    home_score: int,
    away_score: int,
) -> _ScoreboardResult:
    """Build one parsed scoreboard result for matching tests."""
    return _ScoreboardResult(
        source_game_id=source_game_id,
        game_date=datetime(year, month, day, tzinfo=timezone.utc).date(),
        home_team="Knicks",
        away_team="Nets",
        final_home_score=home_score,
        final_away_score=away_score,
    )


def _ts_us(year: int, month: int, day: int, hour: int, minute: int) -> int:
    """Return a UTC timestamp in microseconds for a test datetime."""
    dt = datetime(year, month, day, hour, minute, tzinfo=timezone.utc)
    return int(dt.timestamp() * 1_000_000)


def _terminal(home: int, away: int) -> EngineEventEnvelopeV1:
    payload = {
        "payload_type": "terminal_result",
        "event_id": "nba_fixture_001",
        "sport_key": "basketball_nba",
        "status": "final",
        "final_score_home": home,
        "final_score_away": away,
    }
    return EngineEventEnvelopeV1(
        event_ts_us=20_000_000,
        provider_ts_us=20_000_000,
        received_ts_us=20_100_000,
        source="play_by_play",
        source_priority=2,
        partition_id=0,
        partition_seq=1,
        identity_key=f"terminal:{home}:{away}",
        payload_hash=canonical_sha256(payload),
        normalizer_version="fixture.normalizer.v1",
        ordering_quality="exact",
        payload=payload,
    )
