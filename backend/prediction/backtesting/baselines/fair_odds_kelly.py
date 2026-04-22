"""Deterministic fair-odds Kelly backtesting baseline."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation, localcontext
from typing import Literal

from prediction.backtesting.contracts import (
    FairOddsKellyConfigV1,
    FairOddsKellyDecisionV1,
)
from prediction.core.contracts.context import BookQuoteV1, MarketStateV1

AbstentionReason = Literal[
    "fair_odds_unavailable",
    "incomplete_market",
    "unresolvable_side",
    "insufficient_books",
    "insufficient_n_eff",
    "low_grade",
    "stale_snapshot",
    "low_ev",
    "suspended_market",
    "ambiguous_market",
    "watermark_violation",
]

_ZERO = Decimal("0")
_ONE = Decimal("1")
_ODDS_SCALE = 6
_RATE_SCALE = 12
_GRADE_RANK = {"F": 0, "D": 1, "C": 2, "B": 3, "A": 4}
_KNOWN_FLAGS = frozenset(
    {
        "fair_odds_unavailable",
        "incomplete_market",
        "unresolvable_side",
        "stale_snapshot",
        "stale_market",
        "ambiguous_market",
        "suspended_market",
    }
)
_PAIRED_SIDES = {
    "home": "away",
    "away": "home",
    "over": "under",
    "under": "over",
    "yes": "no",
    "no": "yes",
}


@dataclass(frozen=True, slots=True)
class _DecisionContext:
    market: MarketStateV1
    quote: BookQuoteV1
    config: FairOddsKellyConfigV1
    snapshot_hash: str
    prediction_receive_watermark_us: int
    snapshot_max_received_ts_us: int
    offered_odds: Decimal | None
    fair_probability: Decimal | None


def decide_fair_odds_kelly(
    market_state: MarketStateV1,
    offered_quote: BookQuoteV1,
    config: FairOddsKellyConfigV1,
    snapshot_hash: str,
    prediction_receive_watermark_us: int,
    snapshot_max_received_ts_us: int,
) -> FairOddsKellyDecisionV1:
    """Return the fair-odds Kelly bet or abstention for one offered quote."""
    context = _DecisionContext(
        market=market_state,
        quote=offered_quote,
        config=config,
        snapshot_hash=snapshot_hash,
        prediction_receive_watermark_us=prediction_receive_watermark_us,
        snapshot_max_received_ts_us=snapshot_max_received_ts_us,
        offered_odds=_decimal_or_none(offered_quote.decimal_odds),
        fair_probability=_decimal_or_none(
            market_state.fair_probabilities.get(offered_quote.side_key)
        ),
    )
    reason = _first_abstention_reason(context)
    if reason is not None:
        return _abstain(context, reason)
    return _bet_decision(context)


def _first_abstention_reason(context: _DecisionContext) -> AbstentionReason | None:
    for gate in (
        _watermark_gate,
        _fair_odds_gate,
        _market_resolution_gate,
        _quote_resolution_gate,
        _market_state_gate,
        _liquidity_gate,
        _confidence_gate,
        _freshness_gate,
        _ev_gate,
    ):
        reason = gate(context)
        if reason is not None:
            return reason
    return None


def _watermark_gate(context: _DecisionContext) -> AbstentionReason | None:
    if context.snapshot_max_received_ts_us > context.prediction_receive_watermark_us:
        return "watermark_violation"
    if context.quote.quote_received_ts_us > context.prediction_receive_watermark_us:
        return "watermark_violation"
    return None


def _fair_odds_gate(context: _DecisionContext) -> AbstentionReason | None:
    if not context.market.fair_odds_available:
        return "fair_odds_unavailable"
    if _has_flag(context.market, "fair_odds_unavailable"):
        return "fair_odds_unavailable"
    return None


def _market_resolution_gate(context: _DecisionContext) -> AbstentionReason | None:
    if _has_flag(context.market, "incomplete_market"):
        return "incomplete_market"
    if _unknown_flags(context.market):
        return "unresolvable_side"
    side_keys = set(context.market.fair_probabilities)
    if len(side_keys) < 2:
        return "incomplete_market"
    if not _has_supported_binary_sides(context.quote.side_key, side_keys):
        return "unresolvable_side"
    return None


def _quote_resolution_gate(context: _DecisionContext) -> AbstentionReason | None:
    if not _quote_is_in_snapshot(context):
        return "unresolvable_side"
    if not _has_valid_offered_odds(context):
        return "unresolvable_side"
    if not _has_valid_fair_probability(context):
        return "unresolvable_side"
    if _has_flag(context.market, "unresolvable_side"):
        return "unresolvable_side"
    return None


def _market_state_gate(context: _DecisionContext) -> AbstentionReason | None:
    if _is_stale(context):
        return "stale_snapshot"
    if _is_ambiguous(context):
        return "ambiguous_market"
    if _is_suspended(context):
        return "suspended_market"
    return None


def _liquidity_gate(context: _DecisionContext) -> AbstentionReason | None:
    if context.market.n_complete < context.config.min_raw_books:
        return "insufficient_books"
    n_eff = _decimal_or_none(context.market.n_eff)
    if n_eff is None or n_eff < _decimal(context.config.min_n_eff):
        return "insufficient_n_eff"
    return None


def _confidence_gate(context: _DecisionContext) -> AbstentionReason | None:
    grade_score = _decimal_or_none(context.market.grade_score)
    if grade_score is not None:
        if grade_score >= _decimal(context.config.min_grade_score):
            return None
        return "low_grade"
    if _GRADE_RANK[context.market.grade] >= _GRADE_RANK["B"]:
        return None
    return "low_grade"


def _freshness_gate(context: _DecisionContext) -> AbstentionReason | None:
    if context.config.min_freshness_score is None:
        return None
    freshness = _decimal_or_none(context.market.mean_decay)
    if freshness is None or freshness < _decimal(context.config.min_freshness_score):
        return "stale_snapshot"
    return None


def _ev_gate(context: _DecisionContext) -> AbstentionReason | None:
    ev, _ = _ev_and_full_kelly(context)
    if ev < _decimal(context.config.min_ev):
        return "low_ev"
    return None


def _bet_decision(context: _DecisionContext) -> FairOddsKellyDecisionV1:
    ev, full_kelly = _ev_and_full_kelly(context)
    stake_fraction = min(
        _decimal(context.config.kelly_fraction) * full_kelly,
        _decimal(context.config.max_stake_fraction),
    )
    return _decision(
        context,
        decision="bet",
        ev=ev,
        full_kelly_fraction=full_kelly,
        stake_fraction=stake_fraction,
        abstention_reason=None,
    )


def _abstain(
    context: _DecisionContext,
    reason: AbstentionReason,
) -> FairOddsKellyDecisionV1:
    ev = _ev_and_full_kelly(context)[0] if reason == "low_ev" else None
    return _decision(
        context,
        decision="abstain",
        ev=ev,
        full_kelly_fraction=None,
        stake_fraction=_ZERO,
        abstention_reason=reason,
    )


def _decision(
    context: _DecisionContext,
    *,
    decision: Literal["bet", "abstain"],
    ev: Decimal | None,
    full_kelly_fraction: Decimal | None,
    stake_fraction: Decimal,
    abstention_reason: AbstentionReason | None,
) -> FairOddsKellyDecisionV1:
    return FairOddsKellyDecisionV1(
        decision=decision,
        side=context.quote.side_key,
        offered_decimal_odds=_fixed_decimal_or_none(context.offered_odds, _ODDS_SCALE),
        fair_probability=_fixed_decimal_or_none(context.fair_probability, _RATE_SCALE),
        ev=_fixed_decimal_or_none(ev, _RATE_SCALE),
        full_kelly_fraction=_fixed_decimal_or_none(
            full_kelly_fraction,
            _RATE_SCALE,
        ),
        stake_fraction=_fixed_decimal(stake_fraction, _RATE_SCALE),
        abstention_reason=abstention_reason,
        snapshot_hash=context.snapshot_hash,
        prediction_receive_watermark_us=context.prediction_receive_watermark_us,
    )


def _ev_and_full_kelly(context: _DecisionContext) -> tuple[Decimal, Decimal]:
    if context.offered_odds is None or context.fair_probability is None:
        return _ZERO, _ZERO
    with localcontext() as decimal_context:
        decimal_context.prec = 50
        b = context.offered_odds - _ONE
        ev = context.fair_probability * b - (_ONE - context.fair_probability)
        return ev, max(ev / b, _ZERO)


def _quote_is_in_snapshot(context: _DecisionContext) -> bool:
    return any(quote == context.quote for quote in context.market.latest_quotes)


def _has_valid_offered_odds(context: _DecisionContext) -> bool:
    """Return true when the offered quote odds are usable."""
    return context.offered_odds is not None and context.offered_odds > _ONE


def _has_valid_fair_probability(context: _DecisionContext) -> bool:
    """Return true when the fair probability is present and bounded."""
    fair_probability = context.fair_probability
    return fair_probability is not None and _ZERO <= fair_probability <= _ONE


def _has_supported_binary_sides(offered_side: str, side_keys: set[str]) -> bool:
    """Return true when fair probabilities contain exactly the paired market."""
    paired_side = _PAIRED_SIDES.get(offered_side)
    if paired_side is None:
        return False
    return side_keys == {offered_side, paired_side}


def _is_stale(context: _DecisionContext) -> bool:
    """Return true when the market or quote is stale."""
    return context.quote.is_stale or _has_any_flag(
        context.market,
        ("stale_snapshot", "stale_market"),
    )


def _is_ambiguous(context: _DecisionContext) -> bool:
    """Return true when the market state is ambiguous."""
    return context.market.is_ambiguous or _has_flag(context.market, "ambiguous_market")


def _is_suspended(context: _DecisionContext) -> bool:
    """Return true when the market is suspended."""
    return context.market.is_suspended or _has_flag(context.market, "suspended_market")


def _has_flag(market_state: MarketStateV1, flag: str) -> bool:
    return flag in set(market_state.market_exclusion_flags)


def _has_any_flag(market_state: MarketStateV1, flags: tuple[str, ...]) -> bool:
    market_flags = set(market_state.market_exclusion_flags)
    return any(flag in market_flags for flag in flags)


def _unknown_flags(market_state: MarketStateV1) -> bool:
    return bool(set(market_state.market_exclusion_flags) - _KNOWN_FLAGS)


def _decimal(value: str) -> Decimal:
    return Decimal(value)


def _decimal_or_none(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        return Decimal(value)
    except InvalidOperation:
        return None


def _fixed_decimal_or_none(value: Decimal | None, scale: int) -> str | None:
    if value is None:
        return None
    return _fixed_decimal(value, scale)


def _fixed_decimal(value: Decimal, scale: int) -> str:
    with localcontext() as decimal_context:
        decimal_context.prec = max(50, len(value.as_tuple().digits) + scale + 2)
        quantum = Decimal("1").scaleb(-scale)
        quantized = value.quantize(quantum, rounding=ROUND_HALF_EVEN)
    if quantized == _ZERO:
        quantized = abs(quantized)
    return f"{quantized:.{scale}f}"
