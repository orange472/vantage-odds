"""Point-in-time odds-tick examples for market forecasting."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from prediction.core.contracts.context import BookQuoteV1
from prediction.pipeline.adapters.timescale import (
    ProjectedMarketSnapshot,
    normalize_book_name,
)
from prediction.pipeline.labels.full_game import FullGameLabelResolver

FEATURE_NAMES = (
    "fair_probability",
    "fair_logit",
    "offered_decimal_odds",
    "offered_implied_probability",
    "market_edge",
    "grade_score",
    "n_eff",
    "book_count",
)

_ONE = Decimal("1")
_SYNTHETIC_BOOK_IDS = frozenset({"fair", "__fair__"})


@dataclass(frozen=True, slots=True)
class MarketForecastingExample:
    """One odds-tick training or evaluation row with a future fair label."""

    row_id: str
    event_id: str
    market_key: str
    market_type: str
    market_period: str
    side_key: str
    prediction_receive_watermark_us: int
    future_receive_watermark_us: int
    selected_book_id: str
    offered_decimal_odds: str
    current_fair_probability: str
    future_fair_probability: str
    target_logit_delta: str
    features: tuple[str, ...]
    settlement_label_value: bool | None
    settlement_is_push: bool


@dataclass(frozen=True, slots=True)
class MarketForecastingDatasetConfig:
    """Dataset label horizon and executable-book selection config."""

    executable_books: tuple[str, ...] = ("DraftKings", "FanDuel")
    horizon_seconds: int = 3600
    window_seconds: int = 3600


@dataclass(frozen=True, slots=True)
class _CurrentSideState:
    """One snapshot side that has all point-in-time model inputs."""

    quote: BookQuoteV1
    fair_probability: Decimal
    features: tuple[str, ...]


def build_examples(
    snapshots: Sequence[ProjectedMarketSnapshot],
    *,
    config: MarketForecastingDatasetConfig | None = None,
    label_resolver: FullGameLabelResolver | None = None,
) -> list[MarketForecastingExample]:
    """Build examples labeled by future fair probability at a fixed horizon."""
    dataset_config = config or MarketForecastingDatasetConfig()
    _validate_config(dataset_config)
    filters = _executable_filters(dataset_config)
    by_market = _snapshots_by_market(snapshots)
    examples: list[MarketForecastingExample] = []
    for snapshot in sorted(snapshots, key=_snapshot_sort_key):
        examples.extend(
            _examples_for_snapshot(
                snapshot,
                by_market.get(snapshot.market_key, []),
                dataset_config,
                filters,
                label_resolver,
            )
        )
    return examples


def _validate_config(config: MarketForecastingDatasetConfig) -> None:
    """Validate market-forecasting dataset horizon/window settings."""
    if config.horizon_seconds <= 0:
        raise ValueError("market_forecasting horizon_seconds must be positive")
    if config.window_seconds < 0:
        raise ValueError("market_forecasting window_seconds cannot be negative")


def _executable_filters(config: MarketForecastingDatasetConfig) -> set[str]:
    """Return normalized executable book filters."""
    return {normalize_book_name(book) for book in config.executable_books}


def _examples_for_snapshot(
    snapshot: ProjectedMarketSnapshot,
    market_snapshots: Sequence[ProjectedMarketSnapshot],
    config: MarketForecastingDatasetConfig,
    filters: set[str],
    label_resolver: FullGameLabelResolver | None,
) -> list[MarketForecastingExample]:
    """Build all side examples for one snapshot."""
    return [
        example
        for side_key in snapshot.side_keys
        if (
            example := _example_for_side(
                snapshot,
                side_key,
                market_snapshots,
                config,
                filters,
                label_resolver,
            )
        )
        is not None
    ]


def _example_for_side(
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
    market_snapshots: Sequence[ProjectedMarketSnapshot],
    config: MarketForecastingDatasetConfig,
    filters: set[str],
    label_resolver: FullGameLabelResolver | None,
) -> MarketForecastingExample | None:
    """Build one side example and update lag state without leaking future data."""
    current = _current_side_state(snapshot, side_key, filters)
    if current is None:
        return None
    future = _future_snapshot(snapshot, side_key, market_snapshots, config)
    if future is None:
        return None
    return _example(
        snapshot=snapshot,
        side_key=side_key,
        current=current,
        future=future,
        label_resolver=label_resolver,
    )


def _current_side_state(
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
    filters: set[str],
) -> _CurrentSideState | None:
    """Return point-in-time model inputs for one snapshot side."""
    quote = _best_quote(snapshot, side_key, filters)
    fair_probability = _decimal_or_none(
        snapshot.market_state.fair_probabilities.get(side_key)
    )
    if quote is None or fair_probability is None or quote.decimal_odds is None:
        return None
    offered = Decimal(quote.decimal_odds)
    if offered <= _ONE:
        return None
    features = _features(
        snapshot,
        offered,
        fair_probability,
    )
    return _CurrentSideState(quote, fair_probability, features)


def _future_snapshot(
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
    market_snapshots: Sequence[ProjectedMarketSnapshot],
    config: MarketForecastingDatasetConfig,
) -> ProjectedMarketSnapshot | None:
    """Return the first future snapshot with a fair label inside the window."""
    target = (
        snapshot.prediction_receive_watermark_us
        + config.horizon_seconds * 1_000_000
    )
    upper = target + config.window_seconds * 1_000_000
    for future in market_snapshots:
        future_ts = future.prediction_receive_watermark_us
        if future_ts <= snapshot.prediction_receive_watermark_us:
            continue
        if future_ts < target or future_ts > upper:
            continue
        if side_key in future.market_state.fair_probabilities:
            return future
    return None


def _example(
    *,
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
    current: _CurrentSideState,
    future: ProjectedMarketSnapshot,
    label_resolver: FullGameLabelResolver | None,
) -> MarketForecastingExample:
    """Build one validated market-forecasting example."""
    future_probability = Decimal(future.market_state.fair_probabilities[side_key])
    target_delta = _logit(future_probability) - _logit(current.fair_probability)
    terminal_label = None
    if label_resolver is not None:
        terminal_label = label_resolver.resolve(snapshot, side_key)
    return MarketForecastingExample(
        row_id=(
            f"{snapshot.market_key}:{side_key}:"
            f"{snapshot.prediction_receive_watermark_us}"
        ),
        event_id=snapshot.event_id,
        market_key=snapshot.market_key,
        market_type=snapshot.market_type,
        market_period=snapshot.market_period,
        side_key=side_key,
        prediction_receive_watermark_us=snapshot.prediction_receive_watermark_us,
        future_receive_watermark_us=future.prediction_receive_watermark_us,
        selected_book_id=current.quote.book_id,
        offered_decimal_odds=current.quote.decimal_odds or "0.000000",
        current_fair_probability=_fixed(current.fair_probability, 12),
        future_fair_probability=_fixed(future_probability, 12),
        target_logit_delta=_fixed(target_delta, 12),
        features=current.features,
        settlement_label_value=(
            None if terminal_label is None else terminal_label.label_value
        ),
        settlement_is_push=False if terminal_label is None else terminal_label.is_push,
    )


def _features(
    snapshot: ProjectedMarketSnapshot,
    offered: Decimal,
    fair_probability: Decimal,
) -> tuple[str, ...]:
    """Return odds-derived point-in-time features for one side."""
    implied = _ONE / offered
    values = (
        fair_probability,
        _logit(fair_probability),
        offered,
        implied,
        fair_probability - implied,
        _decimal_or_zero(snapshot.market_state.grade_score),
        _decimal_or_zero(snapshot.market_state.n_eff),
        Decimal(snapshot.market_state.book_count),
    )
    return tuple(_fixed(value, 12) for value in values)


def _best_quote(
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
    filters: set[str],
) -> BookQuoteV1 | None:
    """Return the best executable quote by price with stable tie-breaks."""
    candidates = [
        quote
        for quote in snapshot.offered_quotes
        if _is_executable_quote(snapshot, quote, side_key, filters)
        and quote.decimal_odds is not None
    ]
    if not candidates:
        return None
    return sorted(
        candidates,
        key=lambda quote: (
            -Decimal(str(quote.decimal_odds)),
            normalize_book_name(quote.book_id),
            quote.payload_hash,
        ),
    )[0]


def _is_executable_quote(
    snapshot: ProjectedMarketSnapshot,
    quote: BookQuoteV1,
    side_key: str,
    filters: set[str],
) -> bool:
    """Return true when a quote is eligible for model-side execution."""
    book_id = normalize_book_name(quote.book_id)
    synthetic = {
        normalize_book_name(book) for book in snapshot.synthetic_book_ids
    } | _SYNTHETIC_BOOK_IDS
    if quote.side_key != side_key:
        return False
    if quote.is_exchange or book_id in synthetic:
        return False
    return not filters or book_id in filters


def _snapshots_by_market(
    snapshots: Sequence[ProjectedMarketSnapshot],
) -> dict[str, list[ProjectedMarketSnapshot]]:
    """Index snapshots by market in deterministic receive-watermark order."""
    grouped: dict[str, list[ProjectedMarketSnapshot]] = {}
    for snapshot in sorted(snapshots, key=_snapshot_sort_key):
        grouped.setdefault(snapshot.market_key, []).append(snapshot)
    return grouped


def _snapshot_sort_key(snapshot: ProjectedMarketSnapshot) -> tuple[int, str]:
    """Return deterministic snapshot ordering."""
    return (snapshot.prediction_receive_watermark_us, snapshot.market_key)


def _decimal_or_none(value: str | None) -> Decimal | None:
    """Convert an optional decimal string to Decimal."""
    if value is None:
        return None
    return Decimal(value)


def _decimal_or_zero(value: str | None) -> Decimal:
    """Convert an optional decimal string, defaulting to zero."""
    if value is None:
        return Decimal("0")
    return Decimal(value)


def _logit(probability: Decimal) -> Decimal:
    """Return a clipped probability logit."""
    clipped = min(max(probability, Decimal("0.000001")), Decimal("0.999999"))
    odds = clipped / (_ONE - clipped)
    return Decimal(str(math.log(float(odds))))


def _fixed(value: Decimal, scale: int) -> str:
    """Quantize a Decimal using round-half-even and fixed scale."""
    with localcontext() as decimal_context:
        decimal_context.prec = max(50, len(value.as_tuple().digits) + scale + 2)
        quantum = Decimal("1").scaleb(-scale)
        quantized = value.quantize(quantum, rounding=ROUND_HALF_EVEN)
    if quantized == 0:
        quantized = abs(quantized)
    return f"{quantized:.{scale}f}"
