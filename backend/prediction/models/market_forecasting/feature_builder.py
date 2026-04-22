"""Feature builder for market_forecasting live/context features."""

from __future__ import annotations

import math
from decimal import Decimal

from prediction.core.contracts.common import CanonicalScalar
from prediction.core.contracts.context import BookQuoteV1, StreamingContextV1
from prediction.core.contracts.features import (
    CandidateFeatureColumnV1,
    CandidateFeatureFrameV1,
    CandidateFeatureRowV1,
    candidate_frame_without_hash,
)
from prediction.core.hashing.canonical import canonical_sha256, model_with_hash
from prediction.models.market_forecasting.dataset import FEATURE_NAMES

FEATURE_BUILDER_VERSION = "market_forecasting.feature_builder.v1"
FEATURE_BUILDER_CONFIG_HASH = canonical_sha256(
    {"feature_builder": FEATURE_BUILDER_VERSION}
)


def build_candidate_frame(context: StreamingContextV1) -> CandidateFeatureFrameV1:
    """Build point-in-time market-forecasting candidate features."""
    fair_probability = _fair_probability_or_none(context)
    quote = _best_quote(context)
    rows: list[CandidateFeatureRowV1] = []
    if fair_probability is not None and quote is not None and quote.decimal_odds is not None:
        rows.append(_candidate_row(context, fair_probability, Decimal(quote.decimal_odds)))
    frame = candidate_frame_without_hash(
        frame_id=f"{context.context_id}:market_forecasting:candidates",
        model_family="market_forecasting",
        feature_builder_version=FEATURE_BUILDER_VERSION,
        feature_builder_config_hash=FEATURE_BUILDER_CONFIG_HASH,
        context_hash=context.streaming_context_hash,
        columns=_candidate_columns(),
        rows=rows,
    )
    return model_with_hash(frame, "candidate_feature_frame_hash")


def _candidate_row(
    context: StreamingContextV1,
    fair_probability: Decimal,
    offered: Decimal,
) -> CandidateFeatureRowV1:
    """Build one market-forecasting candidate row."""
    return CandidateFeatureRowV1(
        row_id=(
            f"{context.market_key}:{context.side_key}:"
            f"{context.prediction_receive_watermark_us}"
        ),
        event_id=context.event_id,
        market_key=context.market_key,
        side_key=context.side_key,
        prediction_event_ts_us=context.prediction_event_ts_us,
        prediction_receive_watermark_us=context.prediction_receive_watermark_us,
        feature_event_ts_max_us=context.market_state.max_event_ts_us,
        feature_provider_ts_max_us=context.max_provider_ts_us,
        feature_received_ts_max_us=context.market_state.max_received_ts_us,
        values=_candidate_values(context, fair_probability, offered),
    )


def _candidate_columns() -> list[CandidateFeatureColumnV1]:
    """Return ordered candidate column metadata."""
    return [
        CandidateFeatureColumnV1(
            name=name,
            logical_type="float",
            physical_dtype="decimal_string",
            nullable=False,
            hash_scale=12,
            provenance_tags=["market_state", "odds_tick"],
        )
        for name in FEATURE_NAMES
    ]


def _candidate_values(
    context: StreamingContextV1,
    fair_probability: Decimal,
    offered: Decimal,
) -> dict[str, CanonicalScalar]:
    """Return ordered candidate feature values for one context."""
    implied = Decimal("1") / offered if offered > Decimal("1") else Decimal("0")
    values = (
        fair_probability,
        _logit(fair_probability),
        offered,
        implied,
        fair_probability - implied,
        _decimal_or_default(context.market_state.grade_score),
        _decimal_or_default(context.market_state.n_eff),
        Decimal(context.market_state.book_count),
    )
    return {
        name: _fixed(value)
        for name, value in zip(FEATURE_NAMES, values, strict=True)
    }


def _fair_probability_or_none(context: StreamingContextV1) -> Decimal | None:
    """Return the side fair probability, or None when unavailable."""
    value = context.market_state.fair_probabilities.get(context.side_key)
    if value is None:
        return None
    return Decimal(value)


def _best_quote(context: StreamingContextV1) -> BookQuoteV1 | None:
    """Return the best non-exchange quote for the requested side."""
    candidates = [
        quote
        for quote in context.market_state.latest_quotes
        if quote.side_key == context.side_key
        and not quote.is_exchange
        and quote.decimal_odds is not None
    ]
    if not candidates:
        return None
    return sorted(
        candidates,
        key=lambda quote: (-Decimal(quote.decimal_odds or "0"), quote.book_id),
    )[0]


def _decimal_or_default(
    value: str | None,
    *,
    default: str = "0.000000000000",
) -> Decimal:
    """Convert an optional decimal string with a deterministic fallback."""
    if value is None:
        return Decimal(default)
    return Decimal(value)


def _logit(probability: Decimal) -> Decimal:
    """Return a clipped probability logit."""
    clipped = min(max(probability, Decimal("0.000001")), Decimal("0.999999"))
    odds = clipped / (Decimal("1") - clipped)
    return Decimal(str(math.log(float(odds))))


def _fixed(value: Decimal) -> str:
    """Return a fixed-scale decimal string."""
    return f"{value.quantize(Decimal('0.000000000001')):.12f}"
