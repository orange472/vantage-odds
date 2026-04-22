"""Minimal live-spread plugin manifest entrypoints."""

from __future__ import annotations


def training_config() -> dict[str, str]:
    """Return fixture-only training configuration."""
    return {"mode": "fixture_only"}


def evaluation_config() -> dict[str, str]:
    """Return fixture-only evaluation configuration."""
    return {"mode": "fixture_only"}


def backtest_config() -> dict[str, str]:
    """Return fixture-only backtest configuration."""
    return {"mode": "fixture_only"}
