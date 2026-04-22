"""Unit tests for the deterministic fair-odds Kelly baseline."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from prediction.backtesting.baselines.fair_odds_kelly import decide_fair_odds_kelly
from prediction.backtesting.contracts import (
    FairOddsKellyConfigV1,
    FairOddsKellyDecisionV1,
)
from prediction.core.contracts.context import BookQuoteV1, MarketStateV1

SNAPSHOT_HASH = "a" * 64
PAYLOAD_HASH = "b" * 64
WATERMARK_US = 1_000


def _quote(**overrides: object) -> BookQuoteV1:
    """Build a valid offered quote contract for baseline tests."""
    defaults: dict[str, object] = {
        "book_id": "draftkings",
        "outcome_id": "home-cover",
        "side_key": "home",
        "american_odds": 110,
        "decimal_odds": "2.10",
        "fair_probability": None,
        "quote_event_ts_us": 900,
        "quote_provider_ts_us": None,
        "quote_received_ts_us": 950,
        "payload_hash": PAYLOAD_HASH,
        "is_stale": False,
        "is_exchange": False,
    }
    defaults.update(overrides)
    return BookQuoteV1.model_validate(defaults)


def _market_state(
    *,
    latest_quote: BookQuoteV1 | None = None,
    **overrides: object,
) -> MarketStateV1:
    """Build a valid eligible market state contract for baseline tests."""
    quote = latest_quote or _quote()
    defaults: dict[str, object] = {
        "current_home_spread_points": None,
        "home_cover_threshold_points": None,
        "latest_quotes": [quote],
        "fair_odds_available": True,
        "fair_decimal_odds": {
            "home": "1.818182",
            "away": "2.222222",
        },
        "fair_probabilities": {
            "home": "0.550000000000",
            "away": "0.450000000000",
        },
        "fair_probability_ci_lo": {},
        "fair_probability_ci_hi": {},
        "book_count": 2,
        "n_complete": 2,
        "n_eff": "3.000000000000",
        "grade": "B",
        "grade_score": "0.900000000000",
        "mean_decay": "1.000000000000",
        "stale_book_count": 0,
        "consensus_dispersion": None,
        "market_exclusion_flags": [],
        "is_suspended": False,
        "is_ambiguous": False,
        "max_event_ts_us": 900,
        "max_received_ts_us": 950,
    }
    defaults.update(overrides)
    return MarketStateV1.model_validate(defaults)


def _decision(
    *,
    market_state: MarketStateV1 | None = None,
    offered_quote: BookQuoteV1 | None = None,
    config: FairOddsKellyConfigV1 | None = None,
    snapshot_max_received_ts_us: int = WATERMARK_US,
    prediction_receive_watermark_us: int = WATERMARK_US,
) -> FairOddsKellyDecisionV1:
    """Run the baseline with test defaults."""
    quote = offered_quote or _quote()
    market = market_state or _market_state(latest_quote=quote)
    return decide_fair_odds_kelly(
        market,
        quote,
        config or FairOddsKellyConfigV1(),
        SNAPSHOT_HASH,
        prediction_receive_watermark_us,
        snapshot_max_received_ts_us,
    )


def test_decide_fair_odds_kelly_sizes_hand_computed_value() -> None:
    """Emit the documented hand-computed EV, Kelly, and capped stake."""
    quote = _quote(decimal_odds="2.10")
    market = _market_state(latest_quote=quote)

    decision = _decision(market_state=market, offered_quote=quote)

    assert decision.model_dump() == {
        "schema_version": "fair_odds_kelly_decision.v1",
        "decision": "bet",
        "side": "home",
        "offered_decimal_odds": "2.100000",
        "fair_probability": "0.550000000000",
        "ev": "0.155000000000",
        "full_kelly_fraction": "0.140909090909",
        "stake_fraction": "0.020000000000",
        "abstention_reason": None,
        "snapshot_hash": SNAPSHOT_HASH,
        "prediction_receive_watermark_us": WATERMARK_US,
        "label_value": None,
        "label_source": None,
        "label_source_event_id": None,
        "label_source_game_id": None,
        "final_score_home": None,
        "final_score_away": None,
        "settlement_hash": None,
        "pnl_flat_stake": None,
        "pnl_stake_weighted": None,
        "closing_decimal_odds": None,
        "clv": None,
    }


@pytest.mark.parametrize(
    (
        "market_overrides",
        "quote_overrides",
        "config_overrides",
        "snapshot_max_received_ts_us",
        "expected_reason",
        "expected_ev",
    ),
    [
        pytest.param(
            {"fair_odds_available": False},
            {},
            {},
            WATERMARK_US,
            "fair_odds_unavailable",
            None,
            id="fair_odds_unavailable",
        ),
        pytest.param(
            {"market_exclusion_flags": ["fair_odds_unavailable"]},
            {},
            {},
            WATERMARK_US,
            "fair_odds_unavailable",
            None,
            id="fair_odds_unavailable_flag",
        ),
        pytest.param(
            {"market_exclusion_flags": ["incomplete_market"]},
            {},
            {},
            WATERMARK_US,
            "incomplete_market",
            None,
            id="incomplete_market_flag",
        ),
        pytest.param(
            {"market_exclusion_flags": ["unknown_provider_state"]},
            {},
            {},
            WATERMARK_US,
            "unresolvable_side",
            None,
            id="unknown_market_flag",
        ),
        pytest.param(
            {"market_exclusion_flags": ["unresolvable_side"]},
            {},
            {},
            WATERMARK_US,
            "unresolvable_side",
            None,
            id="unresolvable_side_flag",
        ),
        pytest.param(
            {},
            {"decimal_odds": "1.00"},
            {},
            WATERMARK_US,
            "unresolvable_side",
            None,
            id="invalid_offered_odds",
        ),
        pytest.param(
            {
                "fair_probabilities": {
                    "home": "1.100000000000",
                    "away": "-0.100000000000",
                }
            },
            {},
            {},
            WATERMARK_US,
            "unresolvable_side",
            None,
            id="fair_probability_out_of_range",
        ),
        pytest.param(
            {"n_complete": 1},
            {},
            {},
            WATERMARK_US,
            "insufficient_books",
            None,
            id="insufficient_books",
        ),
        pytest.param(
            {"n_eff": "2.500000000000"},
            {},
            {},
            WATERMARK_US,
            "insufficient_n_eff",
            None,
            id="insufficient_n_eff",
        ),
        pytest.param(
            {"grade": "C", "grade_score": "0.600000000000"},
            {},
            {},
            WATERMARK_US,
            "low_grade",
            None,
            id="low_grade",
        ),
        pytest.param(
            {
                "fair_probabilities": {
                    "home": "0.480000000000",
                    "away": "0.520000000000",
                },
            },
            {},
            {},
            WATERMARK_US,
            "low_ev",
            "0.008000000000",
            id="low_ev",
        ),
        pytest.param(
            {"mean_decay": "0.500000000000"},
            {},
            {"min_freshness_score": "0.900000000000"},
            WATERMARK_US,
            "stale_snapshot",
            None,
            id="stale_snapshot",
        ),
        pytest.param(
            {},
            {"is_stale": True},
            {},
            WATERMARK_US,
            "stale_snapshot",
            None,
            id="stale_quote",
        ),
        pytest.param(
            {"market_exclusion_flags": ["stale_market"]},
            {},
            {},
            WATERMARK_US,
            "stale_snapshot",
            None,
            id="stale_market_flag",
        ),
        pytest.param(
            {"is_ambiguous": True},
            {},
            {},
            WATERMARK_US,
            "ambiguous_market",
            None,
            id="ambiguous_market",
        ),
        pytest.param(
            {"is_suspended": True},
            {},
            {},
            WATERMARK_US,
            "suspended_market",
            None,
            id="suspended_market",
        ),
        pytest.param(
            {"fair_odds_available": False},
            {},
            {},
            WATERMARK_US + 1,
            "watermark_violation",
            None,
            id="watermark_violation",
        ),
        pytest.param(
            {},
            {"quote_received_ts_us": WATERMARK_US + 1},
            {},
            WATERMARK_US,
            "watermark_violation",
            None,
            id="offered_quote_watermark_violation",
        ),
    ],
)
def test_decide_fair_odds_kelly_abstains_for_documented_gates(
    market_overrides: dict[str, object],
    quote_overrides: dict[str, object],
    config_overrides: dict[str, object],
    snapshot_max_received_ts_us: int,
    expected_reason: str,
    expected_ev: str | None,
) -> None:
    """Emit a zero-stake abstention for each documented baseline gate."""
    quote = _quote(**quote_overrides)
    market = _market_state(latest_quote=quote, **market_overrides)
    config = FairOddsKellyConfigV1.model_validate(config_overrides)

    decision = _decision(
        market_state=market,
        offered_quote=quote,
        config=config,
        snapshot_max_received_ts_us=snapshot_max_received_ts_us,
    )

    assert decision.decision == "abstain"
    assert decision.abstention_reason == expected_reason
    assert decision.stake_fraction == "0.000000000000"
    assert decision.ev == expected_ev
    assert decision.snapshot_hash == SNAPSHOT_HASH
    assert decision.prediction_receive_watermark_us == WATERMARK_US


def test_decide_fair_odds_kelly_accepts_zero_min_ev_boundary() -> None:
    """A non-negative EV threshold of zero is valid and can still bet."""
    quote = _quote(decimal_odds="2.10")
    market = _market_state(
        latest_quote=quote,
        fair_probabilities={
            "home": "0.480000000000",
            "away": "0.520000000000",
        },
    )
    config = FairOddsKellyConfigV1.model_validate({"min_ev": "0.000000000000"})

    decision = _decision(market_state=market, offered_quote=quote, config=config)

    assert decision.decision == "bet"
    assert decision.abstention_reason is None
    assert decision.ev == "0.008000000000"
    assert decision.stake_fraction == "0.001818181818"


def test_decide_fair_odds_kelly_accepts_low_grade_with_sufficient_score() -> None:
    """A low letter grade can pass when grade_score meets the configured floor."""
    quote = _quote(decimal_odds="2.10")
    market = _market_state(
        latest_quote=quote,
        grade="C",
        grade_score="0.800000000000",
    )
    config = FairOddsKellyConfigV1.model_validate(
        {"min_grade_score": "0.700000000000"}
    )

    decision = _decision(market_state=market, offered_quote=quote, config=config)

    assert decision.decision == "bet"
    assert decision.abstention_reason is None
    assert decision.ev == "0.155000000000"
    assert decision.stake_fraction == "0.020000000000"


def test_decide_fair_odds_kelly_enforces_configured_grade_score_floor() -> None:
    """A B letter grade cannot bypass a stricter numeric grade-score floor."""
    quote = _quote(decimal_odds="2.10")
    market = _market_state(
        latest_quote=quote,
        grade="B",
        grade_score="0.900000000000",
    )
    config = FairOddsKellyConfigV1.model_validate(
        {"min_grade_score": "0.950000000000"}
    )

    decision = _decision(market_state=market, offered_quote=quote, config=config)

    assert decision.decision == "abstain"
    assert decision.abstention_reason == "low_grade"
    assert decision.stake_fraction == "0.000000000000"


def test_decide_fair_odds_kelly_accepts_configured_freshness_boundary() -> None:
    """A configured freshness floor passes when mean_decay meets it."""
    quote = _quote(decimal_odds="2.10")
    market = _market_state(latest_quote=quote, mean_decay="0.950000000000")
    config = FairOddsKellyConfigV1.model_validate(
        {"min_freshness_score": "0.900000000000"}
    )

    decision = _decision(market_state=market, offered_quote=quote, config=config)

    assert decision.decision == "bet"
    assert decision.abstention_reason is None
    assert decision.ev == "0.155000000000"
    assert decision.stake_fraction == "0.020000000000"


@pytest.mark.parametrize(
    ("market_overrides", "quote_overrides", "expected_reason"),
    [
        pytest.param(
            {
                "fair_probabilities": {
                    "home": "0.550000000000",
                },
            },
            {},
            "incomplete_market",
            id="incomplete_market",
        ),
        pytest.param(
            {
                "fair_probabilities": {
                    "away": "0.450000000000",
                    "draw": "0.550000000000",
                },
            },
            {},
            "unresolvable_side",
            id="unresolvable_side",
        ),
        pytest.param(
            {
                "fair_probabilities": {
                    "home": "0.550000000000",
                    "draw": "0.450000000000",
                },
            },
            {},
            "unresolvable_side",
            id="home_draw_missing_away",
        ),
        pytest.param(
            {
                "fair_probabilities": {
                    "home": "0.550000000000",
                    "away": "0.450000000000",
                    "draw": "0.100000000000",
                },
            },
            {},
            "unresolvable_side",
            id="extra_unknown_side",
        ),
        pytest.param(
            {
                "fair_probabilities": {
                    "home": "0.550000000000",
                    "draw": "0.450000000000",
                },
            },
            {"side_key": "draw"},
            "unresolvable_side",
            id="unknown_offered_side",
        ),
    ],
)
def test_decide_fair_odds_kelly_abstains_on_market_resolution_failures(
    market_overrides: dict[str, object],
    quote_overrides: dict[str, object],
    expected_reason: str,
) -> None:
    """Differentiate incomplete markets from unresolvable offered sides."""
    quote = _quote(**quote_overrides)
    market = _market_state(latest_quote=quote, **market_overrides)

    decision = _decision(market_state=market, offered_quote=quote)

    assert decision.decision == "abstain"
    assert decision.abstention_reason == expected_reason
    assert decision.stake_fraction == "0.000000000000"


@pytest.mark.parametrize(
    ("config_overrides", "message"),
    [
        pytest.param(
            {"max_stake_fraction": "-0.010000000000"},
            "max_stake_fraction",
            id="negative_max_stake",
        ),
        pytest.param(
            {"min_ev": "-0.010000000000"},
            "min_ev",
            id="negative_min_ev",
        ),
        pytest.param(
            {"kelly_fraction": "1.100000000000"},
            "kelly_fraction",
            id="kelly_fraction_above_one",
        ),
        pytest.param(
            {"min_raw_books": 0},
            "min_raw_books",
            id="zero_min_raw_books",
        ),
        pytest.param(
            {"min_n_eff": "-1.000000000000"},
            "min_n_eff",
            id="negative_min_n_eff",
        ),
        pytest.param(
            {"min_grade_score": "1.100000000000"},
            "min_grade_score",
            id="grade_score_above_one",
        ),
        pytest.param(
            {"min_freshness_score": "-0.100000000000"},
            "min_freshness_score",
            id="negative_freshness",
        ),
    ],
)
def test_fair_odds_kelly_config_rejects_invalid_risk_ranges(
    config_overrides: dict[str, object],
    message: str,
) -> None:
    """Risk configuration rejects negative or out-of-range values."""
    with pytest.raises(ValidationError, match=message):
        FairOddsKellyConfigV1.model_validate(config_overrides)


def test_decide_fair_odds_kelly_requires_quote_from_snapshot() -> None:
    """A caller cannot pass an offered quote absent from the market snapshot."""
    market_quote = _quote(decimal_odds="2.10")
    offered_quote = _quote(decimal_odds="2.20")
    market = _market_state(latest_quote=market_quote)

    decision = _decision(market_state=market, offered_quote=offered_quote)

    assert decision.decision == "abstain"
    assert decision.abstention_reason == "unresolvable_side"
    assert decision.stake_fraction == "0.000000000000"


def test_decide_fair_odds_kelly_requires_full_quote_identity() -> None:
    """A partial quote collision cannot satisfy snapshot membership."""
    market_quote = _quote(payload_hash=PAYLOAD_HASH)
    offered_quote = _quote(payload_hash="c" * 64)
    market = _market_state(latest_quote=market_quote)

    decision = _decision(market_state=market, offered_quote=offered_quote)

    assert decision.decision == "abstain"
    assert decision.abstention_reason == "unresolvable_side"
    assert decision.stake_fraction == "0.000000000000"
