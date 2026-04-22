"""Deterministic linear artifact for future fair-probability forecasting."""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from prediction.core.hashing.canonical import canonical_sha256
from prediction.models.market_forecasting.dataset import (
    FEATURE_NAMES,
    MarketForecastingExample,
)


@dataclass(frozen=True, slots=True)
class MarketForecastingTrainingConfig:
    """Training config for the logit-delta linear forecaster."""

    train_fraction: float = 0.7
    embargo_seconds: int = 0
    epochs: int = 120
    learning_rate: float = 0.04
    l2: float = 0.001

    def __post_init__(self) -> None:
        """Reject training configs that can disable temporal leakage guards."""
        if not math.isfinite(self.train_fraction) or not 0 < self.train_fraction < 1:
            raise ValueError("train_fraction must be finite and between 0 and 1")
        if self.embargo_seconds < 0:
            raise ValueError("embargo_seconds must be non-negative")
        if self.epochs < 0:
            raise ValueError("epochs must be non-negative")
        for name, value in (
            ("learning_rate", self.learning_rate),
            ("l2", self.l2),
        ):
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class MarketForecastingArtifact:
    """Standardized linear model that forecasts future fair probability."""

    model_family: str
    model_version: str
    feature_names: tuple[str, ...]
    coefficients: tuple[float, ...]
    means: tuple[float, ...]
    scales: tuple[float, ...]
    training_config: MarketForecastingTrainingConfig

    def predict_logit_delta(self, example: MarketForecastingExample) -> float:
        """Forecast future fair logit movement for one odds-tick example."""
        score = self.coefficients[0]
        for coefficient, value in zip(
            self.coefficients[1:],
            _standardized_features(example, self.means, self.scales),
            strict=True,
        ):
            score += coefficient * value
        return score

    def predict_future_probability(
        self,
        example: MarketForecastingExample,
    ) -> float:
        """Forecast future fair probability for one odds-tick example."""
        current_logit = _logit(float(example.current_fair_probability))
        return _sigmoid(current_logit + self.predict_logit_delta(example))

    def model_hash(self) -> str:
        """Return a stable canonical hash for the artifact."""
        return canonical_sha256(artifact_payload(self))


def train_artifact(
    examples: Sequence[MarketForecastingExample],
    config: MarketForecastingTrainingConfig | None = None,
) -> MarketForecastingArtifact:
    """Fit a deterministic ridge-style linear forecaster."""
    training_config = config or MarketForecastingTrainingConfig()
    means, scales = _normalization(examples)
    coefficients = [0.0] * (len(FEATURE_NAMES) + 1)
    rows = [
        (_standardized_features(example, means, scales), float(example.target_logit_delta))
        for example in examples
    ]
    for _ in range(training_config.epochs):
        gradients = _gradients(coefficients, rows, training_config.l2)
        coefficients = [
            coefficient - training_config.learning_rate * gradient
            for coefficient, gradient in zip(coefficients, gradients, strict=True)
        ]
    return MarketForecastingArtifact(
        model_family="market_forecasting",
        model_version="logit_delta_linear_v1",
        feature_names=FEATURE_NAMES,
        coefficients=tuple(coefficients),
        means=means,
        scales=scales,
        training_config=training_config,
    )


def train_test_split(
    examples: Sequence[MarketForecastingExample],
    config: MarketForecastingTrainingConfig,
) -> tuple[list[MarketForecastingExample], list[MarketForecastingExample]]:
    """Split examples chronologically and purge overlapping future labels."""
    ordered_events = _ordered_events(examples)
    if len(ordered_events) < 2:
        return (list(examples), [])
    split_index = _split_index(len(ordered_events), config.train_fraction)
    train_events = set(ordered_events[:split_index])
    initial_train = [example for example in examples if example.event_id in train_events]
    test = [example for example in examples if example.event_id not in train_events]
    return (_purge_overlapping_train(initial_train, test, config), test)


def save_artifact(artifact: MarketForecastingArtifact, path: Path) -> None:
    """Save a market-forecasting artifact as canonical JSON-compatible data."""
    path.write_text(
        json.dumps(artifact_payload(artifact), sort_keys=True, separators=(",", ":"))
        + "\n",
        encoding="utf-8",
    )


def load_artifact(path: Path) -> MarketForecastingArtifact:
    """Load a market-forecasting artifact saved by save_artifact."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("model_family") != "market_forecasting":
        raise ValueError("not a market_forecasting artifact")
    return MarketForecastingArtifact(
        model_family=str(payload["model_family"]),
        model_version=str(payload["model_version"]),
        feature_names=tuple(str(item) for item in payload["feature_names"]),
        coefficients=tuple(float(item) for item in payload["coefficients"]),
        means=tuple(float(item) for item in payload["means"]),
        scales=tuple(float(item) for item in payload["scales"]),
        training_config=_training_config_from_payload(payload["training_config"]),
    )


def constant_artifact(
    examples: Sequence[MarketForecastingExample],
    config: MarketForecastingTrainingConfig | None = None,
) -> MarketForecastingArtifact:
    """Build a deterministic constant artifact for tiny datasets."""
    training_config = config or MarketForecastingTrainingConfig()
    means = tuple(0.0 for _ in FEATURE_NAMES)
    scales = tuple(1.0 for _ in FEATURE_NAMES)
    target = (
        sum(float(example.target_logit_delta) for example in examples) / len(examples)
        if examples
        else 0.0
    )
    return MarketForecastingArtifact(
        model_family="market_forecasting",
        model_version="logit_delta_linear_v1",
        feature_names=FEATURE_NAMES,
        coefficients=(target, *means),
        means=means,
        scales=scales,
        training_config=training_config,
    )


def artifact_payload(artifact: MarketForecastingArtifact) -> dict[str, object]:
    """Return the stable artifact payload used for hashing and storage."""
    return {
        "coefficients": [_fixed_float(value) for value in artifact.coefficients],
        "feature_names": list(artifact.feature_names),
        "means": [_fixed_float(value) for value in artifact.means],
        "model_family": artifact.model_family,
        "model_version": artifact.model_version,
        "scales": [_fixed_float(value) for value in artifact.scales],
        "training_config": _training_config_payload(artifact.training_config),
    }


def _artifact_payload(artifact: MarketForecastingArtifact) -> dict[str, object]:
    """Return the legacy private artifact payload helper."""
    return artifact_payload(artifact)


def _training_config_payload(
    config: MarketForecastingTrainingConfig,
) -> dict[str, object]:
    """Return canonical training config values without binary floats."""
    return {
        "embargo_seconds": config.embargo_seconds,
        "epochs": config.epochs,
        "l2": _fixed_float(config.l2),
        "learning_rate": _fixed_float(config.learning_rate),
        "train_fraction": _fixed_float(config.train_fraction),
    }


def _training_config_from_payload(payload: object) -> MarketForecastingTrainingConfig:
    """Parse a saved canonical training config payload."""
    if not isinstance(payload, dict):
        raise ValueError("artifact training_config must be an object")
    return MarketForecastingTrainingConfig(
        train_fraction=float(payload["train_fraction"]),
        embargo_seconds=int(payload["embargo_seconds"]),
        epochs=int(payload["epochs"]),
        learning_rate=float(payload["learning_rate"]),
        l2=float(payload["l2"]),
    )


def _normalization(
    examples: Sequence[MarketForecastingExample],
) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Return feature means and nonzero population standard deviations."""
    if not examples:
        return (
            tuple(0.0 for _ in FEATURE_NAMES),
            tuple(1.0 for _ in FEATURE_NAMES),
        )
    matrix = [tuple(float(value) for value in example.features) for example in examples]
    columns = list(zip(*matrix, strict=True))
    means = tuple(sum(column) / len(column) for column in columns)
    scales = tuple(_scale(column, mean) for column, mean in zip(columns, means, strict=True))
    return means, scales


def _scale(values: Sequence[float], mean: float) -> float:
    """Return one feature's population standard deviation with unit fallback."""
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    scale = math.sqrt(variance)
    return scale if scale > 0 else 1.0


def _standardized_features(
    example: MarketForecastingExample,
    means: Sequence[float],
    scales: Sequence[float],
) -> tuple[float, ...]:
    """Return standardized feature values for one example."""
    return tuple(
        (float(value) - mean) / scale
        for value, mean, scale in zip(example.features, means, scales, strict=True)
    )


def _gradients(
    coefficients: Sequence[float],
    rows: Sequence[tuple[tuple[float, ...], float]],
    l2: float,
) -> list[float]:
    """Return mean squared-error gradients with L2 on non-intercept terms."""
    gradients = [0.0] * len(coefficients)
    if not rows:
        return gradients
    for features, target in rows:
        prediction = _linear_score(coefficients, features)
        error = prediction - target
        gradients[0] += error
        for index, value in enumerate(features, start=1):
            gradients[index] += error * value
    row_count = float(len(rows))
    averaged = [gradient / row_count for gradient in gradients]
    for index in range(1, len(averaged)):
        averaged[index] += l2 * coefficients[index]
    return averaged


def _linear_score(coefficients: Sequence[float], features: Sequence[float]) -> float:
    """Return a linear score."""
    score = coefficients[0]
    for coefficient, value in zip(coefficients[1:], features, strict=True):
        score += coefficient * value
    return score


def _ordered_events(examples: Sequence[MarketForecastingExample]) -> list[str]:
    """Return event ids ordered by first prediction timestamp."""
    first_ts: dict[str, int] = {}
    for example in sorted(examples, key=lambda item: item.prediction_receive_watermark_us):
        first_ts.setdefault(example.event_id, example.prediction_receive_watermark_us)
    return [item[0] for item in sorted(first_ts.items(), key=lambda item: (item[1], item[0]))]


def _purge_overlapping_train(
    train: Sequence[MarketForecastingExample],
    test: Sequence[MarketForecastingExample],
    config: MarketForecastingTrainingConfig,
) -> list[MarketForecastingExample]:
    """Drop training examples whose label horizon overlaps test features."""
    if not train or not test:
        return list(train)
    test_start = min(example.prediction_receive_watermark_us for example in test)
    cutoff = test_start - config.embargo_seconds * 1_000_000
    return [
        example
        for example in train
        if example.future_receive_watermark_us < cutoff
    ]


def _split_index(count: int, train_fraction: float) -> int:
    """Return a non-empty/non-full event split index when possible."""
    raw = int(count * train_fraction)
    return min(max(raw, 1), count - 1)


def _logit(probability: float) -> float:
    """Return a clipped probability logit."""
    clipped = min(max(probability, 0.000001), 0.999999)
    return math.log(clipped / (1.0 - clipped))


def _sigmoid(value: float) -> float:
    """Return a numerically stable sigmoid."""
    clipped = min(max(value, -40.0), 40.0)
    return 1.0 / (1.0 + math.exp(-clipped))


def _fixed_float(value: float) -> str:
    """Return a stable fixed-scale string for a float coefficient."""
    return f"{value:.12f}"
