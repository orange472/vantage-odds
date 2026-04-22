"""Tests for the market_forecasting smoke model family."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from prediction.backtesting.cli import (
    timescale_market_forecasting_smoke as portfolio_cli,
)
from prediction.backtesting.market_forecasting import (
    MarketForecastingDecisionConfig,
    backtest_market_forecasting_model,
    train_and_backtest_market_forecasting,
)
from prediction.core.contracts.context import BookQuoteV1, MarketStateV1
from prediction.models.market_forecasting.artifact import (
    MarketForecastingTrainingConfig,
    load_artifact,
    save_artifact,
    train_artifact,
    train_test_split,
)
from prediction.models.market_forecasting.dataset import (
    FEATURE_NAMES,
    MarketForecastingDatasetConfig,
    MarketForecastingExample,
    build_examples,
)
from prediction.pipeline.adapters.envelopes import SnapshotAtWatermarkV1
from prediction.pipeline.adapters.timescale import ProjectedMarketSnapshot
from prediction.pipeline.labels.full_game import (
    FullGameResult,
    StaticFullGameLabelResolver,
)


def test_market_forecasting_examples_use_future_fair_probability_labels() -> None:
    """Future fair movement is the target while terminal labels settle ROI only."""
    snapshots = [
        _snapshot("event-1", "event-1:moneyline", 1_000_000, "0.500000000000"),
        _snapshot("event-1", "event-1:moneyline", 61_000_000, "0.600000000000"),
    ]
    resolver = StaticFullGameLabelResolver(
        {
            "event-1": FullGameResult(
                event_id="event-1",
                home_team="Knicks",
                away_team="Nets",
                final_home_score=102,
                final_away_score=96,
            )
        }
    )

    examples = build_examples(
        snapshots,
        config=MarketForecastingDatasetConfig(
            executable_books=("DraftKings", "FanDuel"),
            horizon_seconds=60,
            window_seconds=0,
        ),
        label_resolver=resolver,
    )
    home = _example(examples, "home")

    assert home.current_fair_probability == "0.500000000000"
    assert home.future_fair_probability == "0.600000000000"
    assert home.future_receive_watermark_us == 61_000_000
    assert home.target_logit_delta == "0.405465108108"
    assert home.settlement_label_value is True
    assert home.features[0] == "0.500000000000"
    assert home.features[1] == "0.000000000000"
    assert home.features[2] == "2.100000000000"


def test_market_forecasting_fake_model_injection_uses_backtesting_bankroll() -> None:
    """Any predictor can be injected without importing a specific model plugin."""
    snapshots = [
        _snapshot("event-1", "event-1:moneyline", 1_000_000, "0.500000000000"),
        _snapshot("event-1", "event-1:moneyline", 61_000_000, "0.600000000000"),
    ]
    examples = build_examples(
        snapshots,
        config=MarketForecastingDatasetConfig(horizon_seconds=60, window_seconds=0),
        label_resolver=StaticFullGameLabelResolver(
            {
                "event-1": FullGameResult(
                    event_id="event-1",
                    home_team="Knicks",
                    away_team="Nets",
                    final_home_score=102,
                    final_away_score=96,
                )
            }
        ),
    )

    _, report = backtest_market_forecasting_model(
        _FakeBullishModel(),
        [_example(examples, "home")],
        decision_config=MarketForecastingDecisionConfig(min_ev=0.02),
        initial_bankroll="100.000000000000",
    )

    assert report.bet_count == 1
    assert report.win_count == 1
    assert report.bankroll["final_bankroll"] == "102.200000000000"
    assert report.bankroll["roi"] == "0.022000000000"


def test_market_forecasting_train_split_and_artifact_roundtrip(tmp_path: Path) -> None:
    """The smoke artifact trains on early events and roundtrips predictions."""
    examples = _multi_event_examples()
    artifact, decisions, report = train_and_backtest_market_forecasting(
        examples,
        initial_bankroll="100.000000000000",
    )
    path = tmp_path / "market_forecasting.json"

    save_artifact(artifact, path)
    loaded = load_artifact(path)
    payload = json.loads(path.read_text(encoding="utf-8"))

    assert report.train_count == 4
    assert report.test_count == 2
    assert report.decision_count == len(decisions)
    assert report.model_hash == (
        "419baff8e820c5f6d5dd2ecdfcabe0ae7c96c27ae240ad4188ed856862e51029"
    )
    assert payload["coefficients"][:3] == [
        "0.009926756487",
        "-0.008551195722",
        "-0.008551195722",
    ]
    assert payload["training_config"] == {
        "embargo_seconds": 0,
        "epochs": 120,
        "l2": "0.001000000000",
        "learning_rate": "0.040000000000",
        "train_fraction": "0.700000000000",
    }
    assert loaded.model_hash() == artifact.model_hash()
    assert abs(
        loaded.predict_future_probability(examples[-1])
        - artifact.predict_future_probability(examples[-1])
    ) < 0.000000000001


def test_market_forecasting_audit_detail_records_params_and_bets() -> None:
    """The smoke CLI audit helpers expose model parameters and executed bets."""
    snapshots = [
        _snapshot("event-1", "event-1:moneyline", 1_000_000, "0.500000000000"),
        _snapshot("event-1", "event-1:moneyline", 61_000_000, "0.600000000000"),
    ]
    examples = build_examples(
        snapshots,
        config=MarketForecastingDatasetConfig(horizon_seconds=60, window_seconds=0),
        label_resolver=StaticFullGameLabelResolver(
            {
                "event-1": FullGameResult(
                    event_id="event-1",
                    home_team="Knicks",
                    away_team="Nets",
                    final_home_score=102,
                    final_away_score=96,
                )
            }
        ),
    )
    home = _example(examples, "home")
    decisions, _ = backtest_market_forecasting_model(
        _FakeBullishModel(),
        [home],
        decision_config=MarketForecastingDecisionConfig(min_ev=0.02),
        initial_bankroll="100.000000000000",
    )
    artifact = train_artifact(
        [home],
        MarketForecastingTrainingConfig(epochs=0, learning_rate=0.0, l2=0.0),
    )

    bet_details = portfolio_cli._model_bet_details(decisions, examples)
    artifact_detail = portfolio_cli._model_artifact_detail(artifact)

    assert bet_details == [
        {
            "current_fair_probability": "0.500000000000",
            "decision": "bet",
            "decision_hash": "ecc13365a438775b344282f2d0bf3bc15a25fbd2df469ad56c41161cc277c8f3",
            "event_id": "event-1",
            "ev": "0.302000000000",
            "features": {
                "book_count": "2.000000000000",
                "fair_logit": "0.000000000000",
                "fair_probability": "0.500000000000",
                "grade_score": "0.950000000000",
                "market_edge": "0.023809523810",
                "n_eff": "2.000000000000",
                "offered_decimal_odds": "2.100000000000",
                "offered_implied_probability": "0.476190476190",
            },
            "future_fair_probability": "0.600000000000",
            "future_receive_watermark_us": 61_000_000,
            "market_key": "event-1:moneyline",
            "market_period": "full",
            "market_type": "moneyline",
            "offered_decimal_odds": "2.100000",
            "pnl_flat_stake": "1.100000000000",
            "predicted_future_fair_probability": "0.620000000000",
            "prediction_receive_watermark_us": 1_000_000,
            "row_id": "event-1:moneyline:home:1000000",
            "selected_book_id": "DraftKings",
            "settlement_is_push": False,
            "settlement_label_value": True,
            "side_key": "home",
            "stake_fraction": "0.020000000000",
            "target_logit_delta": "0.405465108108",
        }
    ]
    assert artifact_detail["model_hash"] == artifact.model_hash()
    assert artifact_detail["feature_names"] == list(FEATURE_NAMES)
    assert portfolio_cli._detail_output_path("/tmp/run.json", None) == Path(
        "/tmp/run.detail.json"
    )


def test_market_forecasting_loads_fixed_smoke_payload_with_hand_probability(
    tmp_path: Path,
) -> None:
    """A fixed loaded payload produces the hand-computed 0.60 probability."""
    path = tmp_path / "fixed_market_forecasting.json"
    payload = {
        "coefficients": ["0.405465108108", *(["0.000000000000"] * len(FEATURE_NAMES))],
        "feature_names": list(FEATURE_NAMES),
        "means": ["0.000000000000"] * len(FEATURE_NAMES),
        "model_family": "market_forecasting",
        "model_version": "logit_delta_linear_v1",
        "scales": ["1.000000000000"] * len(FEATURE_NAMES),
        "training_config": {
            "embargo_seconds": 0,
            "epochs": 0,
            "l2": "0.000000000000",
            "learning_rate": "0.000000000000",
            "train_fraction": "0.700000000000",
        },
    }
    path.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    example = _example(
        build_examples(
            [
                _snapshot("event-1", "event-1:moneyline", 1_000_000, "0.500000000000"),
                _snapshot("event-1", "event-1:moneyline", 61_000_000, "0.600000000000"),
            ],
            config=MarketForecastingDatasetConfig(horizon_seconds=60, window_seconds=0),
        ),
        "home",
    )

    loaded = load_artifact(path)

    assert loaded.model_hash() == (
        "46ac4fb4051ad994a780853565998b0da7fe34d1fb9cf5d03f992091ea583b98"
    )
    assert f"{loaded.predict_future_probability(example):.12f}" == "0.600000000000"


def test_market_forecasting_split_purges_overlapping_future_labels() -> None:
    """Training labels that overlap the test feature window are purged."""
    examples = build_examples(
        [
            _snapshot("event-1", "event-1:moneyline", 1_000_000, "0.500000000000"),
            _snapshot("event-2", "event-2:moneyline", 2_000_000, "0.490000000000"),
            _snapshot("event-1", "event-1:moneyline", 61_000_000, "0.600000000000"),
            _snapshot("event-2", "event-2:moneyline", 62_000_000, "0.580000000000"),
        ],
        config=MarketForecastingDatasetConfig(horizon_seconds=60, window_seconds=0),
    )

    train, test = train_test_split(examples, MarketForecastingTrainingConfig())

    assert train == []
    assert [example.event_id for example in test] == ["event-2", "event-2"]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"train_fraction": 0.0},
        {"train_fraction": 1.0},
        {"embargo_seconds": -1},
        {"epochs": -1},
        {"learning_rate": -0.1},
        {"l2": -0.1},
    ],
)
def test_market_forecasting_training_config_rejects_leaky_values(
    kwargs: dict[str, object],
) -> None:
    """Training config rejects ranges that can disable leakage controls."""
    with pytest.raises(ValueError):
        MarketForecastingTrainingConfig(**kwargs)


def _multi_event_examples() -> list[MarketForecastingExample]:
    """Build three event groups so temporal train/test behavior is observable."""
    snapshots: list[ProjectedMarketSnapshot] = []
    for index, (start, future) in enumerate(
        [
            ("0.500000000000", "0.600000000000"),
            ("0.490000000000", "0.580000000000"),
            ("0.510000000000", "0.620000000000"),
        ],
        start=1,
    ):
        event_id = f"event-{index}"
        market_key = f"{event_id}:moneyline"
        start_us = index * 200_000_000
        snapshots.append(_snapshot(event_id, market_key, start_us, start))
        snapshots.append(_snapshot(event_id, market_key, start_us + 60_000_000, future))
    return build_examples(
        snapshots,
        config=MarketForecastingDatasetConfig(horizon_seconds=60, window_seconds=0),
    )


def _snapshot(
    event_id: str,
    market_key: str,
    watermark_us: int,
    home_probability: str,
) -> ProjectedMarketSnapshot:
    """Build a projected two-sided moneyline snapshot for tests."""
    away_probability = "0.400000000000" if home_probability == "0.600000000000" else "0.500000000000"
    if home_probability == "0.580000000000":
        away_probability = "0.420000000000"
    if home_probability == "0.620000000000":
        away_probability = "0.380000000000"
    quotes = [
        _quote("DraftKings", "home", "2.100000", watermark_us),
        _quote("DraftKings", "away", "1.900000", watermark_us),
        _quote("FanDuel", "home", "2.050000", watermark_us),
        _quote("FanDuel", "away", "1.950000", watermark_us),
    ]
    market_state = _market_state(
        market_key,
        watermark_us,
        quotes,
        home_probability,
        away_probability,
    )
    snapshot = SnapshotAtWatermarkV1(
        event_id=event_id,
        market_key=market_key,
        prediction_event_ts_us=watermark_us,
        prediction_receive_watermark_us=watermark_us,
        max_event_ts_us=watermark_us,
        max_provider_ts_us=None,
        max_received_ts_us=watermark_us,
        engine_contract_version="timescale_legacy_bridge.v1",
        normalizer_version="test",
        source_payload_hashes=[],
        snapshot_hash="a" * 64,
        market_snapshot={"market_key": market_key},
        game_state_snapshot=None,
    )
    return ProjectedMarketSnapshot(
        snapshot=snapshot,
        market_state=market_state,
        offered_quotes=tuple(quotes),
        envelopes=(),
        event_id=event_id,
        market_key=market_key,
        prediction_event_ts_us=watermark_us,
        prediction_receive_watermark_us=watermark_us,
        side_keys=("home", "away"),
        market_type="moneyline",
        market_period="full",
        line=None,
        home_team="Knicks",
        away_team="Nets",
    )


def _market_state(
    market_key: str,
    watermark_us: int,
    quotes: list[BookQuoteV1],
    home_probability: str,
    away_probability: str,
) -> MarketStateV1:
    """Build a market state with supplied fair probabilities."""
    return MarketStateV1(
        current_home_spread_points=None,
        home_cover_threshold_points=None,
        latest_quotes=quotes,
        fair_odds_available=True,
        fair_decimal_odds={"home": "2.000000", "away": "2.000000"},
        fair_probabilities={"home": home_probability, "away": away_probability},
        fair_probability_ci_lo={},
        fair_probability_ci_hi={},
        book_count=2,
        n_complete=2,
        n_eff="2.000000000000",
        grade="A",
        grade_score="0.950000000000",
        mean_decay="0.000000000000",
        stale_book_count=0,
        consensus_dispersion="0.010000000000",
        market_exclusion_flags=[],
        is_suspended=False,
        is_ambiguous=False,
        max_event_ts_us=watermark_us,
        max_received_ts_us=watermark_us,
    )


def _quote(
    book_id: str,
    side_key: str,
    decimal_odds: str,
    watermark_us: int,
) -> BookQuoteV1:
    """Build a book quote for tests."""
    return BookQuoteV1(
        book_id=book_id,
        outcome_id=side_key,
        side_key=side_key,
        american_odds=None,
        decimal_odds=decimal_odds,
        fair_probability=None,
        quote_event_ts_us=watermark_us,
        quote_provider_ts_us=None,
        quote_received_ts_us=watermark_us,
        payload_hash="b" * 64,
        is_stale=False,
        is_exchange=False,
    )


def _example(
    examples: list[MarketForecastingExample],
    side_key: str,
) -> MarketForecastingExample:
    """Return the first example for a side key."""
    for example in examples:
        if example.side_key == side_key:
            return example
    raise AssertionError(f"missing side example: {side_key}")


class _FakeBullishModel:
    """Fake injectable predictor used to test decision boundaries."""

    model_family = "fake_market_forecaster"
    model_version = "bullish_v1"

    def predict_future_probability(self, example: MarketForecastingExample) -> float:
        """Return a probability high enough to place a bet."""
        return 0.62

    def model_hash(self) -> str:
        """Return a deterministic fake model hash."""
        return "f" * 64
