"""Tests for shared prediction bankroll accounting."""

from __future__ import annotations

from prediction.backtesting.bankroll import BankrollBetV1, simulate_bankroll


def test_bankroll_simulates_fractional_stakes_with_hand_computed_drawdown() -> None:
    """A $100 bankroll settles flat initial-bankroll fractions deterministically."""
    bets = [
        _bet("row:1", 1_000_000, "2.100000", "0.020000000000", True, "1.100000000000"),
        _bet("row:2", 2_000_000, "2.000000", "0.020000000000", False, "-1.000000000000"),
        _bet("row:3", 3_000_000, "1.910000", "0.020000000000", None, "0.000000000000"),
    ]

    ledger, summary = simulate_bankroll(
        bets,
        initial_bankroll="100.000000000000",
    )
    _, repeat = simulate_bankroll(bets, initial_bankroll="100.000000000000")

    assert [row.stake_amount for row in ledger] == [
        "2.000000000000",
        "2.000000000000",
        "2.000000000000",
    ]
    assert [row.pnl_amount for row in ledger] == [
        "2.200000000000",
        "-2.000000000000",
        "0.000000000000",
    ]
    assert summary.final_bankroll == "100.200000000000"
    assert summary.roi == "0.002000000000"
    assert summary.win_count == 1
    assert summary.loss_count == 1
    assert summary.push_count == 1
    assert summary.max_drawdown == "2.000000000000"
    assert summary.max_drawdown_fraction == "0.020000000000"
    assert summary.ledger_hash == repeat.ledger_hash
    assert summary.ledger_hash == (
        "d60e07d5b5b705faf7600311948c213f5bc60d88fc4ac13130d6addd7fe026a9"
    )


def test_bankroll_skips_invalid_rows_and_clamps_stake_to_initial_bankroll() -> None:
    """Smoke bankroll skips unsettleable rows and floors bankrupt ledgers."""
    bets = [
        _bet("row:win", 2_000_000, "3.000000", "0.100000000000", True, "2.000000000000"),
        _bet("row:missing_pnl", 1_500_000, "2.000000", "0.100000000000", True, None),
        _bet("row:zero_stake", 1_400_000, "2.000000", "0.000000000000", True, "1.000000000000"),
        _bet("row:loss", 1_000_000, "2.000000", "2.000000000000", False, "-1.000000000000"),
        _bet("row:abstain", 900_000, "2.000000", "0.100000000000", True, "1.000000000000", decision="abstain"),
    ]

    ledger, summary = simulate_bankroll(
        bets,
        initial_bankroll="50.000000000000",
    )

    assert [row.row_id for row in ledger] == ["row:loss", "row:win"]
    assert [row.stake_amount for row in ledger] == [
        "50.000000000000",
        "5.000000000000",
    ]
    assert [row.pnl_amount for row in ledger] == [
        "-50.000000000000",
        "10.000000000000",
    ]
    assert [row.bankroll_after for row in ledger] == [
        "0.000000000000",
        "10.000000000000",
    ]
    assert summary.final_bankroll == "10.000000000000"
    assert summary.roi == "-0.800000000000"
    assert summary.bet_count == 2
    assert summary.win_count == 1
    assert summary.loss_count == 1
    assert summary.max_drawdown == "50.000000000000"
    assert summary.max_drawdown_fraction == "1.000000000000"
    assert summary.ledger_hash == (
        "ac99ed15ba1c29a4d2c8258ff20a3342e8c6bc5846b8027d42207ff5bcf3c400"
    )


def test_bankroll_skips_negative_stakes_and_non_positive_initial_bankroll() -> None:
    """Negative stakes and zero bankroll produce no settled ledger rows."""
    negative_stake = _bet(
        "row:negative",
        1_000_000,
        "2.000000",
        "-0.100000000000",
        True,
        "1.000000000000",
    )
    valid = _bet(
        "row:valid",
        2_000_000,
        "2.000000",
        "0.100000000000",
        True,
        "1.000000000000",
    )

    ledger, summary = simulate_bankroll(
        [negative_stake],
        initial_bankroll="100.000000000000",
    )
    zero_ledger, zero_summary = simulate_bankroll(
        [valid],
        initial_bankroll="0.000000000000",
    )

    assert ledger == []
    assert summary.final_bankroll == "100.000000000000"
    assert summary.bet_count == 0
    assert summary.ledger_hash == (
        "4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945"
    )
    assert zero_ledger == []
    assert zero_summary.final_bankroll == "0.000000000000"
    assert zero_summary.roi == "0.000000000000"
    assert zero_summary.bet_count == 0


def _bet(
    row_id: str,
    watermark_us: int,
    odds: str,
    stake_fraction: str,
    label_value: bool | None,
    pnl: str | None,
    *,
    decision: str = "bet",
) -> BankrollBetV1:
    """Build a generic bankroll bet for tests."""
    return BankrollBetV1(
        row_id=row_id,
        subject_id="test_subject",
        event_id="event",
        market_key="event:spread",
        side_key="home",
        prediction_receive_watermark_us=watermark_us,
        decision=decision,
        offered_decimal_odds=odds,
        stake_fraction=stake_fraction,
        label_value=label_value,
        pnl_flat_stake=pnl,
    )
