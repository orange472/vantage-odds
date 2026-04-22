"""Backtest decisions and bankroll accounting for market forecasts."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Protocol

from prediction.backtesting.bankroll import BankrollBetV1, simulate_bankroll
from prediction.models.market_forecasting.artifact import (
    MarketForecastingArtifact,
    MarketForecastingTrainingConfig,
    constant_artifact,
    train_artifact,
    train_test_split,
)
from prediction.models.market_forecasting.dataset import MarketForecastingExample


@dataclass(frozen=True, slots=True)
class MarketForecastingDecisionConfig:
    """Decision-layer config for forecast-driven paper bets."""

    min_ev: float = 0.02
    max_stake_fraction: float = 0.02
    kelly_fraction: float = 0.25

    def __post_init__(self) -> None:
        """Reject non-finite or negative decision sizing values."""
        for name, value in (
            ("min_ev", self.min_ev),
            ("max_stake_fraction", self.max_stake_fraction),
            ("kelly_fraction", self.kelly_fraction),
        ):
            if not math.isfinite(value):
                raise ValueError(f"{name} must be finite")
        if self.max_stake_fraction < 0:
            raise ValueError("max_stake_fraction must be non-negative")
        if self.kelly_fraction < 0:
            raise ValueError("kelly_fraction must be non-negative")


@dataclass(frozen=True, slots=True)
class MarketForecastingDecision:
    """One decision made from a market-forecast probability."""

    row_id: str
    event_id: str
    market_key: str
    market_type: str
    side_key: str
    prediction_receive_watermark_us: int
    decision: str
    predicted_future_fair_probability: str
    current_fair_probability: str
    offered_decimal_odds: str
    ev: str
    stake_fraction: str
    settlement_label_value: bool | None
    settlement_is_push: bool
    pnl_flat_stake: str | None


@dataclass(frozen=True, slots=True)
class MarketForecastingBacktestReport:
    """Compact market-forecasting smoke backtest report."""

    model_family: str
    model_version: str
    model_hash: str
    train_count: int
    test_count: int
    decision_count: int
    bet_count: int
    abstain_count: int
    win_count: int
    loss_count: int
    push_count: int
    avg_ev: str | None
    avg_stake_fraction: str | None
    bankroll: dict[str, object]


class MarketForecastingPredictor(Protocol):
    """Protocol for injectable market-forecasting predictors."""

    @property
    def model_family(self) -> str:
        """Return the model-family identifier."""
        ...

    @property
    def model_version(self) -> str:
        """Return the model-version identifier."""
        ...

    def predict_future_probability(self, example: MarketForecastingExample) -> float:
        """Forecast future fair probability for one example."""
        ...

    def model_hash(self) -> str:
        """Return a deterministic model identity hash."""
        ...


def train_and_backtest_market_forecasting(
    examples: Sequence[MarketForecastingExample],
    *,
    training_config: MarketForecastingTrainingConfig | None = None,
    decision_config: MarketForecastingDecisionConfig | None = None,
    initial_bankroll: str = "100.000000000000",
    require_settlement_labels: bool = False,
) -> tuple[
    MarketForecastingArtifact,
    list[MarketForecastingDecision],
    MarketForecastingBacktestReport,
]:
    """Train a market forecaster and evaluate held-out decision performance."""
    model_config = training_config or MarketForecastingTrainingConfig()
    train_examples, test_examples = _training_and_decision_examples(
        examples,
        model_config,
        require_settlement_labels,
    )
    artifact = (
        train_artifact(train_examples, model_config)
        if train_examples
        else constant_artifact(train_examples, model_config)
    )
    decisions, report = backtest_market_forecasting_model(
        artifact,
        test_examples,
        decision_config=decision_config,
        initial_bankroll=initial_bankroll,
        train_count=len(train_examples),
    )
    return artifact, decisions, report


def _training_and_decision_examples(
    examples: Sequence[MarketForecastingExample],
    config: MarketForecastingTrainingConfig,
    require_settlement_labels: bool,
) -> tuple[list[MarketForecastingExample], list[MarketForecastingExample]]:
    """Return train rows and held-out decision rows for the requested mode."""
    if not require_settlement_labels:
        return train_test_split(examples, config)
    settled = _settlement_examples(examples)
    if len(_ordered_events(settled)) < 2:
        train_examples, test_examples = train_test_split(examples, config)
        return train_examples, _settlement_examples(test_examples)
    return _settled_evaluation_split(examples, settled, config)


def _settled_evaluation_split(
    examples: Sequence[MarketForecastingExample],
    settled: Sequence[MarketForecastingExample],
    config: MarketForecastingTrainingConfig,
) -> tuple[list[MarketForecastingExample], list[MarketForecastingExample]]:
    """Use terminal labels only to choose the held-out settlement cohort."""
    ordered_events = _ordered_events(settled)
    split_index = _split_index(len(ordered_events), config.train_fraction)
    for candidate_index in range(split_index, len(ordered_events)):
        evaluation_events = set(ordered_events[candidate_index:])
        decision_examples = [
            example for example in settled if example.event_id in evaluation_events
        ]
        train_examples = _purged_training_examples(
            examples,
            evaluation_events,
            decision_examples,
            config,
        )
        if train_examples or candidate_index == len(ordered_events) - 1:
            return (train_examples, decision_examples)
    return ([], [])


def _purged_training_examples(
    examples: Sequence[MarketForecastingExample],
    evaluation_events: set[str],
    decision_examples: Sequence[MarketForecastingExample],
    config: MarketForecastingTrainingConfig,
) -> list[MarketForecastingExample]:
    """Keep all non-evaluation examples whose future labels precede evaluation."""
    if not decision_examples:
        return []
    evaluation_start = min(
        example.prediction_receive_watermark_us for example in decision_examples
    )
    cutoff = evaluation_start - config.embargo_seconds * 1_000_000
    return [
        example
        for example in examples
        if example.event_id not in evaluation_events
        and example.future_receive_watermark_us < cutoff
    ]


def _settlement_examples(
    examples: Sequence[MarketForecastingExample],
) -> list[MarketForecastingExample]:
    """Keep evaluation examples with terminal win/loss/push settlement labels."""
    return [
        example
        for example in examples
        if example.settlement_label_value is not None or example.settlement_is_push
    ]


def _ordered_events(examples: Sequence[MarketForecastingExample]) -> list[str]:
    """Return event ids ordered by first prediction timestamp."""
    first_ts: dict[str, int] = {}
    for example in sorted(examples, key=lambda item: item.prediction_receive_watermark_us):
        first_ts.setdefault(example.event_id, example.prediction_receive_watermark_us)
    return [item[0] for item in sorted(first_ts.items(), key=lambda item: (item[1], item[0]))]


def _split_index(count: int, train_fraction: float) -> int:
    """Return a non-empty/non-full event split index."""
    raw = int(count * train_fraction)
    return min(max(raw, 1), count - 1)


def backtest_market_forecasting_model(
    model: MarketForecastingPredictor,
    examples: Sequence[MarketForecastingExample],
    *,
    decision_config: MarketForecastingDecisionConfig | None = None,
    initial_bankroll: str = "100.000000000000",
    train_count: int = 0,
) -> tuple[list[MarketForecastingDecision], MarketForecastingBacktestReport]:
    """Evaluate any injectable market forecaster against settlement labels."""
    config = decision_config or MarketForecastingDecisionConfig()
    decisions = [decide_market_forecast(model, example, config) for example in examples]
    _, bankroll = simulate_bankroll(
        decisions_to_bankroll_bets(
            decisions,
            subject_id=f"{model.model_family}.{model.model_version}",
        ),
        initial_bankroll=initial_bankroll,
    )
    return (
        decisions,
        _report(
            model=model,
            train_count=train_count,
            test_count=len(examples),
            decisions=decisions,
            bankroll=asdict(bankroll),
        ),
    )


def decide_market_forecast(
    model: MarketForecastingPredictor,
    example: MarketForecastingExample,
    config: MarketForecastingDecisionConfig,
) -> MarketForecastingDecision:
    """Turn one model forecast into a decision-layer paper bet."""
    predicted = _clamp_probability(model.predict_future_probability(example))
    offered = float(example.offered_decimal_odds)
    ev = predicted * (offered - 1.0) - (1.0 - predicted)
    stake_fraction = _stake_fraction(predicted, offered, ev, config)
    decision = "bet" if stake_fraction > 0 else "abstain"
    pnl = _pnl_flat(example, decision)
    return MarketForecastingDecision(
        row_id=example.row_id,
        event_id=example.event_id,
        market_key=example.market_key,
        market_type=example.market_type,
        side_key=example.side_key,
        prediction_receive_watermark_us=example.prediction_receive_watermark_us,
        decision=decision,
        predicted_future_fair_probability=_fixed(predicted),
        current_fair_probability=example.current_fair_probability,
        offered_decimal_odds=example.offered_decimal_odds,
        ev=_fixed(ev),
        stake_fraction=_fixed(stake_fraction),
        settlement_label_value=example.settlement_label_value,
        settlement_is_push=example.settlement_is_push,
        pnl_flat_stake=pnl,
    )


def decisions_to_bankroll_bets(
    decisions: Sequence[MarketForecastingDecision],
    *,
    subject_id: str = "market_forecasting.logit_delta_linear_v1",
) -> list[BankrollBetV1]:
    """Convert model decisions to shared bankroll inputs."""
    return [
        BankrollBetV1(
            row_id=decision.row_id,
            subject_id=subject_id,
            event_id=decision.event_id,
            market_key=decision.market_key,
            side_key=decision.side_key,
            prediction_receive_watermark_us=decision.prediction_receive_watermark_us,
            decision=decision.decision,
            offered_decimal_odds=decision.offered_decimal_odds,
            stake_fraction=decision.stake_fraction,
            label_value=decision.settlement_label_value,
            pnl_flat_stake=decision.pnl_flat_stake,
        )
        for decision in decisions
    ]


def _report(
    *,
    model: MarketForecastingPredictor,
    train_count: int,
    test_count: int,
    decisions: Sequence[MarketForecastingDecision],
    bankroll: dict[str, object],
) -> MarketForecastingBacktestReport:
    """Build the compact smoke report for market forecasting."""
    bet_decisions = [decision for decision in decisions if decision.decision == "bet"]
    ev_values = [float(decision.ev) for decision in decisions]
    stake_values = [float(decision.stake_fraction) for decision in bet_decisions]
    return MarketForecastingBacktestReport(
        model_family=model.model_family,
        model_version=model.model_version,
        model_hash=model.model_hash(),
        train_count=train_count,
        test_count=test_count,
        decision_count=len(decisions),
        bet_count=len(bet_decisions),
        abstain_count=len(decisions) - len(bet_decisions),
        win_count=sum(1 for decision in bet_decisions if decision.settlement_label_value is True),
        loss_count=sum(1 for decision in bet_decisions if decision.settlement_label_value is False),
        push_count=sum(1 for decision in bet_decisions if decision.settlement_is_push),
        avg_ev=_mean_or_none(ev_values),
        avg_stake_fraction=_mean_or_none(stake_values),
        bankroll=bankroll,
    )


def _stake_fraction(
    probability: float,
    offered_decimal_odds: float,
    ev: float,
    config: MarketForecastingDecisionConfig,
) -> float:
    """Return capped fractional Kelly stake for a forecast edge."""
    if ev < config.min_ev or offered_decimal_odds <= 1:
        return 0.0
    full_kelly = ev / (offered_decimal_odds - 1.0)
    if full_kelly <= 0:
        return 0.0
    return min(config.max_stake_fraction, config.kelly_fraction * full_kelly)


def _pnl_flat(
    example: MarketForecastingExample,
    decision: str,
) -> str | None:
    """Return flat-stake P&L for settled model bets."""
    if decision != "bet":
        return None
    if example.settlement_is_push:
        return _fixed(0.0)
    if example.settlement_label_value is True:
        return _fixed(float(example.offered_decimal_odds) - 1.0)
    if example.settlement_label_value is False:
        return _fixed(-1.0)
    return None


def _clamp_probability(value: float) -> float:
    """Clamp model probabilities into a valid EV calculation range."""
    return min(max(value, 0.000001), 0.999999)


def _mean_or_none(values: Sequence[float]) -> str | None:
    """Return a fixed-scale arithmetic mean for non-empty values."""
    if not values:
        return None
    return _fixed(sum(values) / len(values))


def _fixed(value: float) -> str:
    """Return a stable fixed-scale decimal string."""
    rounded = 0.0 if abs(value) < 0.0000000000005 else value
    return f"{rounded:.12f}"
