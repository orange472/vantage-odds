"""Market-forecasting plugin manifest entrypoints."""

from __future__ import annotations


def feature_builder_config() -> dict[str, str]:
    """Return the odds-tick feature builder mode for this model family."""
    return {"mode": "timescale_projected_snapshot_odds_ticks"}


def label_builder_config() -> dict[str, str]:
    """Return the future-fair-probability label builder mode."""
    return {
        "mode": "future_fair_probability_logit_delta",
        "target": "future_fair_probability",
    }


def training_config() -> dict[str, str]:
    """Return default smoke training metadata for market forecasting."""
    return {
        "mode": "historical_legacy_approx_smoke",
        "model_version": "logit_delta_linear_v1",
    }


def evaluation_config() -> dict[str, str]:
    """Return default smoke evaluation metadata."""
    return {"mode": "terminal_settlement_diagnostic"}


def backtest_config() -> dict[str, str]:
    """Return default smoke backtest metadata."""
    return {"mode": "forecast_then_backtesting_decision_layer"}

