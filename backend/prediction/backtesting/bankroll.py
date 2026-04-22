"""Deterministic bankroll accounting for prediction backtests."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from prediction.backtesting.contracts import FairOddsKellySmokeRowV1
from prediction.core.hashing.canonical import canonical_sha256

_ZERO = Decimal("0")
_ONE = Decimal("1")


@dataclass(frozen=True, slots=True)
class BankrollBetV1:
    """One settled or unsettled bet candidate for bankroll simulation."""

    row_id: str
    subject_id: str
    event_id: str
    market_key: str
    side_key: str
    prediction_receive_watermark_us: int
    decision: str
    offered_decimal_odds: str | None
    stake_fraction: str
    label_value: bool | None
    pnl_flat_stake: str | None = None


@dataclass(frozen=True, slots=True)
class BankrollLedgerRowV1:
    """One bankroll ledger entry after stake sizing and settlement."""

    row_id: str
    subject_id: str
    event_id: str
    market_key: str
    side_key: str
    prediction_receive_watermark_us: int
    offered_decimal_odds: str
    stake_amount: str
    pnl_amount: str
    bankroll_after: str
    label_value: bool | None


@dataclass(frozen=True, slots=True)
class BankrollSummaryV1:
    """Summary of sequential bankroll performance."""

    initial_bankroll: str
    final_bankroll: str
    roi: str
    bet_count: int
    win_count: int
    loss_count: int
    push_count: int
    max_drawdown: str
    max_drawdown_fraction: str
    ledger_hash: str | None = None


def fair_odds_rows_to_bankroll_bets(
    rows: Sequence[FairOddsKellySmokeRowV1],
) -> list[BankrollBetV1]:
    """Convert fair-odds smoke rows into generic bankroll bet inputs."""
    bets: list[BankrollBetV1] = []
    for row in rows:
        if row.decision is None:
            continue
        decision = row.decision
        bets.append(
            BankrollBetV1(
                row_id=row.row_id,
                subject_id="fair_odds_kelly.v1",
                event_id=row.event_id,
                market_key=row.market_key,
                side_key=row.side_key,
                prediction_receive_watermark_us=row.prediction_receive_watermark_us,
                decision=decision.decision,
                offered_decimal_odds=decision.offered_decimal_odds,
                stake_fraction=decision.stake_fraction,
                label_value=(
                    decision.label_value
                    if isinstance(decision.label_value, bool)
                    else None
                ),
                pnl_flat_stake=decision.pnl_flat_stake,
            )
        )
    return bets


def simulate_bankroll(
    bets: Iterable[BankrollBetV1],
    *,
    initial_bankroll: str = "100.000000000000",
) -> tuple[list[BankrollLedgerRowV1], BankrollSummaryV1]:
    """Settle smoke bets as fixed fractions of the initial bankroll."""
    initial = _decimal(initial_bankroll)
    bankroll = initial
    peak = initial
    max_drawdown = _ZERO
    ledger: list[BankrollLedgerRowV1] = []
    for bet in sorted(bets, key=_bet_sort_key):
        settled = _settled_ledger_row(bet, initial, bankroll)
        if settled is None:
            continue
        ledger.append(settled)
        bankroll = _decimal(settled.bankroll_after)
        peak = max(peak, bankroll)
        max_drawdown = max(max_drawdown, peak - bankroll)
    return ledger, _summary(initial_bankroll, bankroll, max_drawdown, ledger)


def _settled_ledger_row(
    bet: BankrollBetV1,
    initial_bankroll: Decimal,
    bankroll: Decimal,
) -> BankrollLedgerRowV1 | None:
    """Return one settled bankroll row, or None for abstain/unsettled rows."""
    if bet.decision != "bet":
        return None
    if bet.offered_decimal_odds is None or bet.pnl_flat_stake is None:
        return None
    stake_fraction = max(_decimal(bet.stake_fraction), _ZERO)
    if stake_fraction <= _ZERO or initial_bankroll <= _ZERO:
        return None
    stake = min(initial_bankroll * stake_fraction, initial_bankroll)
    pnl = stake * _decimal(bet.pnl_flat_stake)
    bankroll_after = max(bankroll + pnl, _ZERO)
    return BankrollLedgerRowV1(
        row_id=bet.row_id,
        subject_id=bet.subject_id,
        event_id=bet.event_id,
        market_key=bet.market_key,
        side_key=bet.side_key,
        prediction_receive_watermark_us=bet.prediction_receive_watermark_us,
        offered_decimal_odds=_fixed(_decimal(bet.offered_decimal_odds), 6),
        stake_amount=_fixed(stake, 12),
        pnl_amount=_fixed(pnl, 12),
        bankroll_after=_fixed(bankroll_after, 12),
        label_value=bet.label_value,
    )


def _summary(
    initial_bankroll: str,
    final_bankroll: Decimal,
    max_drawdown: Decimal,
    ledger: Sequence[BankrollLedgerRowV1],
) -> BankrollSummaryV1:
    """Build a deterministic bankroll summary."""
    initial = _decimal(initial_bankroll)
    roi = (final_bankroll - initial) / initial if initial > _ZERO else _ZERO
    ledger_hash = canonical_sha256(
        [asdict(row) for row in ledger],
    )
    return BankrollSummaryV1(
        initial_bankroll=_fixed(initial, 12),
        final_bankroll=_fixed(final_bankroll, 12),
        roi=_fixed(roi, 12),
        bet_count=len(ledger),
        win_count=sum(1 for row in ledger if row.label_value is True),
        loss_count=sum(1 for row in ledger if row.label_value is False),
        push_count=sum(
            1
            for row in ledger
            if row.label_value is None and _decimal(row.pnl_amount) == _ZERO
        ),
        max_drawdown=_fixed(max_drawdown, 12),
        max_drawdown_fraction=_fixed(
            max_drawdown / initial if initial > _ZERO else _ZERO,
            12,
        ),
        ledger_hash=ledger_hash,
    )


def _bet_sort_key(bet: BankrollBetV1) -> tuple[int, str, str, str]:
    """Return deterministic bankroll settlement order."""
    return (
        bet.prediction_receive_watermark_us,
        bet.market_key,
        bet.side_key,
        bet.row_id,
    )


def _decimal(value: str) -> Decimal:
    """Convert a decimal string to Decimal."""
    return Decimal(value)


def _fixed(value: Decimal, scale: int) -> str:
    """Return a fixed-scale decimal string."""
    with localcontext() as decimal_context:
        decimal_context.prec = max(50, len(value.as_tuple().digits) + scale + 2)
        quantum = Decimal("1").scaleb(-scale)
        quantized = value.quantize(quantum, rounding=ROUND_HALF_EVEN)
    if quantized == 0:
        quantized = abs(quantized)
    return f"{quantized:.{scale}f}"
