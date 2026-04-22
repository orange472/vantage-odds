"""Batch fair-odds Kelly smoke evaluator for historical snapshots."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, localcontext

from prediction.backtesting.baselines.fair_odds_kelly import decide_fair_odds_kelly
from prediction.backtesting.contracts import (
    BacktestRunV1,
    BacktestSubjectType,
    FairOddsKellyBaselineReportV1,
    FairOddsKellyConfigV1,
    FairOddsKellyDecisionV1,
    FairOddsKellySmokeRowV1,
    HistoricalBacktestConfigV1,
)
from prediction.backtesting.replay.historical import HistoricalSmokeEvaluationResult
from prediction.core.contracts.context import BookQuoteV1
from prediction.core.hashing.canonical import canonical_sha256
from prediction.pipeline.adapters.timescale import (
    ProjectedMarketSnapshot,
    normalize_book_name,
)
from prediction.pipeline.labels.full_game import FullGameLabel, FullGameLabelResolver

BASELINE_ID = "fair_odds_kelly.v1"
_ZERO = Decimal("0")
_ONE = Decimal("1")
_SYNTHETIC_BOOK_IDS = frozenset({"fair", "__fair__"})


@dataclass(frozen=True, slots=True)
class _SelectedQuote:
    """Executable quote selected for one side."""

    quote: BookQuoteV1
    ev: Decimal


@dataclass(frozen=True, slots=True)
class _EvaluationContext:
    """Shared immutable inputs for building smoke ledger rows."""

    run: BacktestRunV1
    config: HistoricalBacktestConfigV1
    kelly_config: FairOddsKellyConfigV1
    executable_filters: set[str]
    snapshot_index: dict[str, list[ProjectedMarketSnapshot]]
    label_resolver: FullGameLabelResolver | None


@dataclass(frozen=True, slots=True)
class _RowContext:
    """Per-row identity and precomputed hashes."""

    run: BacktestRunV1
    snapshot: ProjectedMarketSnapshot
    side_key: str
    row_index: int
    market_state_hash: str


@dataclass(frozen=True, slots=True)
class _ReportInputs:
    """Precomputed decision groups for fair-odds report aggregation."""

    decisions: list[FairOddsKellyDecisionV1]
    bet_decisions: list[FairOddsKellyDecisionV1]
    clv_values: list[Decimal]
    ev_values: list[Decimal]
    stake_values: list[Decimal]
    flat_pnl_values: list[Decimal]
    stake_pnl_values: list[Decimal]
    settled_stakes: list[Decimal]


class FairOddsKellySmokeEvaluator:
    """Evaluate fair_odds_kelly over projected historical market snapshots."""

    subject_type: BacktestSubjectType = "baseline"
    subject_id: str = BASELINE_ID
    artifact_id: str | None = None
    baseline_id: str | None = BASELINE_ID

    def __init__(
        self,
        config: FairOddsKellyConfigV1 | None = None,
        label_resolver: FullGameLabelResolver | None = None,
    ) -> None:
        """Store deterministic Kelly config and optional label resolver."""
        self.config = config or FairOddsKellyConfigV1()
        self.label_resolver = label_resolver

    def evaluate(
        self,
        *,
        run: BacktestRunV1,
        config: HistoricalBacktestConfigV1,
        snapshots: Sequence[ProjectedMarketSnapshot],
    ) -> HistoricalSmokeEvaluationResult:
        """Evaluate all configured snapshots and aggregate baseline metrics."""
        _validate_label_source(config, self.label_resolver)
        rows = _decision_rows(
            run,
            config,
            self.config,
            snapshots,
            self.label_resolver,
        )
        return HistoricalSmokeEvaluationResult(
            rows=rows,
            fair_odds_kelly=_baseline_report(rows),
            baseline_config_hash=canonical_sha256(self.config),
        )


def _validate_label_source(
    config: HistoricalBacktestConfigV1,
    label_resolver: FullGameLabelResolver | None,
) -> None:
    """Require historical config to disclose any terminal-label source."""
    if label_resolver is not None and config.terminal_label_source == "none":
        raise ValueError("terminal labels require terminal_label_source")
    if label_resolver is None and config.require_terminal_label:
        raise ValueError("require_terminal_label requires a label resolver")


def _decision_rows(
    run: BacktestRunV1,
    config: HistoricalBacktestConfigV1,
    kelly_config: FairOddsKellyConfigV1,
    snapshots: Sequence[ProjectedMarketSnapshot],
    label_resolver: FullGameLabelResolver | None,
) -> list[FairOddsKellySmokeRowV1]:
    """Build baseline decision ledger rows for all snapshots and sides."""
    context = _EvaluationContext(
        run=run,
        config=config,
        kelly_config=kelly_config,
        executable_filters={
            normalize_book_name(book) for book in config.executable_book_filter
        },
        snapshot_index=_snapshots_by_market(snapshots),
        label_resolver=label_resolver,
    )
    row_limit = min(config.max_decisions, config.max_prediction_rows)
    rows: list[FairOddsKellySmokeRowV1] = []
    for row_index, item in enumerate(_scheduled_sides(snapshots, row_limit)):
        rows.append(_decision_row(context, item[0], item[1], row_index))
    return rows


def _scheduled_sides(
    snapshots: Sequence[ProjectedMarketSnapshot],
    row_limit: int,
) -> list[tuple[ProjectedMarketSnapshot, str]]:
    """Return bounded snapshot/side pairs in deterministic schedule order."""
    scheduled: list[tuple[ProjectedMarketSnapshot, str]] = []
    for snapshot in snapshots:
        scheduled.extend((snapshot, side_key) for side_key in snapshot.side_keys)
        if len(scheduled) >= row_limit:
            return scheduled[:row_limit]
    return scheduled[:row_limit]


def _decision_row(
    context: _EvaluationContext,
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
    row_index: int,
) -> FairOddsKellySmokeRowV1:
    """Build one fair-odds Kelly decision or explicit exclusion row."""
    row = _RowContext(
        run=context.run,
        snapshot=snapshot,
        side_key=side_key,
        row_index=row_index,
        market_state_hash=canonical_sha256(snapshot.market_state),
    )
    label = _resolve_label(context.label_resolver, snapshot, side_key)
    if context.config.require_terminal_label and not _has_settled_label(label):
        return _excluded_row(row, "missing_terminal_label")
    selected = _best_executable_quote(snapshot, side_key, context.executable_filters)
    if selected is None:
        return _excluded_row(row, "no_executable_quote")
    decision = decide_fair_odds_kelly(
        snapshot.market_state,
        selected.quote,
        context.kelly_config,
        snapshot.snapshot.snapshot_hash,
        snapshot.prediction_receive_watermark_us,
        snapshot.snapshot.max_received_ts_us,
    )
    decision, closing_hash = _with_clv(
        decision,
        context.config,
        snapshot,
        side_key,
        context.snapshot_index,
    )
    decision = _with_settlement(
        decision,
        label,
    )
    return _decision_row_contract(row, selected.quote, decision, closing_hash)


def _resolve_label(
    label_resolver: FullGameLabelResolver | None,
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
) -> FullGameLabel | None:
    """Resolve a terminal label when a label resolver is configured."""
    if label_resolver is None:
        return None
    return label_resolver.resolve(snapshot, side_key)


def _has_settled_label(label: FullGameLabel | None) -> bool:
    """Return true for win/loss/push labels that can settle accounting."""
    return label is not None and (label.label_value is not None or label.is_push)


def _snapshots_by_market(
    snapshots: Sequence[ProjectedMarketSnapshot],
) -> dict[str, list[ProjectedMarketSnapshot]]:
    """Index snapshots by market for CLV lookup."""
    grouped: dict[str, list[ProjectedMarketSnapshot]] = {}
    for snapshot in sorted(
        snapshots,
        key=lambda item: (item.market_key, item.prediction_receive_watermark_us),
    ):
        grouped.setdefault(snapshot.market_key, []).append(snapshot)
    return grouped


def _best_executable_quote(
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
    executable_filters: set[str],
) -> _SelectedQuote | None:
    """Choose the best filtered executable quote for one side."""
    fair_probability = _decimal_or_none(snapshot.market_state.fair_probabilities.get(side_key))
    if fair_probability is None:
        return None
    candidates = _executable_candidates(
        snapshot,
        side_key,
        executable_filters,
        fair_probability,
    )
    return _select_best_candidate(candidates)


def _executable_candidates(
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
    executable_filters: set[str],
    fair_probability: Decimal,
) -> list[_SelectedQuote]:
    """Build EV-scored executable candidates for one snapshot side."""
    candidates: list[_SelectedQuote] = []
    synthetic_book_ids = _synthetic_ids(snapshot)
    for quote in snapshot.offered_quotes:
        if not _is_executable_quote(
            quote,
            side_key,
            executable_filters,
            synthetic_book_ids,
        ):
            continue
        offered_odds = _decimal_or_none(quote.decimal_odds)
        if offered_odds is None or offered_odds <= _ONE:
            continue
        candidates.append(
            _SelectedQuote(
                quote=quote,
                ev=_ev(fair_probability, offered_odds),
            )
        )
    return candidates


def _select_best_candidate(
    candidates: list[_SelectedQuote],
) -> _SelectedQuote | None:
    """Select the highest-EV quote with stable deterministic tie-breaks."""
    if not candidates:
        return None
    return sorted(
        candidates,
        key=lambda item: (-item.ev, item.quote.book_id, item.quote.payload_hash),
    )[0]


def _synthetic_ids(snapshot: ProjectedMarketSnapshot) -> set[str]:
    """Return all synthetic book ids known to the snapshot."""
    return {
        normalize_book_name(book_id) for book_id in snapshot.synthetic_book_ids
    } | _SYNTHETIC_BOOK_IDS


def _is_executable_quote(
    quote: BookQuoteV1,
    side_key: str,
    executable_filters: set[str],
    synthetic_book_ids: set[str],
) -> bool:
    """Return true when a quote can be selected as an offered price."""
    book_id = normalize_book_name(quote.book_id)
    if quote.side_key != side_key:
        return False
    if quote.is_exchange or book_id in synthetic_book_ids:
        return False
    return not executable_filters or book_id in executable_filters


def _with_clv(
    decision: FairOddsKellyDecisionV1,
    config: HistoricalBacktestConfigV1,
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
    snapshot_index: dict[str, list[ProjectedMarketSnapshot]],
) -> tuple[FairOddsKellyDecisionV1, str | None]:
    """Attach CLV fields when future fair odds are available."""
    if config.clv_policy == "disabled" or decision.decision != "bet":
        return decision, None
    closing = _closing_snapshot(config, snapshot, side_key, snapshot_index)
    if closing is None or decision.offered_decimal_odds is None:
        return decision, None
    closing_odds = closing.market_state.fair_decimal_odds.get(side_key)
    if closing_odds is None:
        return decision, None
    clv = _clv(decision.offered_decimal_odds, closing_odds)
    return (
        FairOddsKellyDecisionV1.model_validate(
            {
                **decision.model_dump(mode="python"),
                "closing_decimal_odds": closing_odds,
                "clv": clv,
            }
        ),
        closing.snapshot.snapshot_hash,
    )


def _with_settlement(
    decision: FairOddsKellyDecisionV1,
    label: FullGameLabel | None,
) -> FairOddsKellyDecisionV1:
    """Attach terminal label and P&L fields when a resolver is configured."""
    if label is None:
        return decision
    payload = {
        **decision.model_dump(mode="python"),
        "label_value": label.label_value,
        "label_source": label.label_source,
        "label_source_event_id": label.label_source_event_id,
        "label_source_game_id": label.label_source_game_id,
        "final_score_home": label.final_score_home,
        "final_score_away": label.final_score_away,
        "settlement_hash": label.settlement_hash,
    }
    pnl = _settled_pnl(decision, label)
    if pnl is not None:
        payload["pnl_flat_stake"] = pnl[0]
        payload["pnl_stake_weighted"] = pnl[1]
    return FairOddsKellyDecisionV1.model_validate(payload)


def _settled_pnl(
    decision: FairOddsKellyDecisionV1,
    label: FullGameLabel,
) -> tuple[str, str] | None:
    """Return flat and stake-weighted P&L for settled bet decisions."""
    if decision.decision != "bet":
        return None
    if label.label_value is None and not label.is_push:
        return None
    odds = _decimal_or_none(decision.offered_decimal_odds)
    if odds is None:
        return None
    stake = _decimal(decision.stake_fraction)
    if label.is_push:
        return (_fixed_decimal(_ZERO, 12), _fixed_decimal(_ZERO, 12))
    if label.label_value is True:
        flat = odds - _ONE
        weighted = stake * flat
        return (_fixed_decimal(flat, 12), _fixed_decimal(weighted, 12))
    flat = -_ONE
    weighted = -stake
    return (_fixed_decimal(flat, 12), _fixed_decimal(weighted, 12))


def _closing_snapshot(
    config: HistoricalBacktestConfigV1,
    snapshot: ProjectedMarketSnapshot,
    side_key: str,
    snapshot_index: dict[str, list[ProjectedMarketSnapshot]],
) -> ProjectedMarketSnapshot | None:
    """Return the first future fair-odds snapshot inside the CLV window."""
    target = snapshot.prediction_receive_watermark_us + config.clv_horizon_seconds * 1_000_000
    upper = target + config.clv_window_seconds * 1_000_000
    for candidate in snapshot_index.get(snapshot.market_key, []):
        candidate_ts = candidate.prediction_receive_watermark_us
        if candidate_ts <= snapshot.prediction_receive_watermark_us:
            continue
        if candidate_ts < target or candidate_ts > upper:
            continue
        if side_key in candidate.market_state.fair_decimal_odds:
            return candidate
    return None


def _excluded_row(row: _RowContext, reason: str) -> FairOddsKellySmokeRowV1:
    """Build an explicit baseline exclusion ledger row."""
    return FairOddsKellySmokeRowV1(
        backtest_run_id=row.run.backtest_run_id,
        row_id=f"{row.run.backtest_run_id}:row:{row.row_index}",
        event_id=row.snapshot.event_id,
        market_key=row.snapshot.market_key,
        side_key=row.side_key,
        selected_book_id=None,
        selected_book_name=None,
        prediction_event_ts_us=row.snapshot.prediction_event_ts_us,
        prediction_receive_watermark_us=row.snapshot.prediction_receive_watermark_us,
        snapshot_hash=row.snapshot.snapshot.snapshot_hash,
        market_state_hash=row.market_state_hash,
        decision_hash=None,
        decision=None,
        closing_snapshot_hash=None,
        exclusion_reason=reason,
        quality_warnings=list(row.snapshot.quality_warnings),
    )


def _decision_row_contract(
    row: _RowContext,
    selected_quote: BookQuoteV1,
    decision: FairOddsKellyDecisionV1,
    closing_snapshot_hash: str | None,
) -> FairOddsKellySmokeRowV1:
    """Build the validated smoke decision ledger row."""
    decision_hash = canonical_sha256(decision)
    return FairOddsKellySmokeRowV1(
        backtest_run_id=row.run.backtest_run_id,
        row_id=f"{row.run.backtest_run_id}:row:{row.row_index}",
        event_id=row.snapshot.event_id,
        market_key=row.snapshot.market_key,
        side_key=row.side_key,
        selected_book_id=selected_quote.book_id,
        selected_book_name=selected_quote.book_id,
        prediction_event_ts_us=row.snapshot.prediction_event_ts_us,
        prediction_receive_watermark_us=row.snapshot.prediction_receive_watermark_us,
        snapshot_hash=row.snapshot.snapshot.snapshot_hash,
        market_state_hash=row.market_state_hash,
        decision_hash=decision_hash,
        decision=decision,
        closing_snapshot_hash=closing_snapshot_hash,
        exclusion_reason=None,
        quality_warnings=list(row.snapshot.quality_warnings),
    )


def _baseline_report(
    rows: Sequence[FairOddsKellySmokeRowV1],
) -> FairOddsKellyBaselineReportV1:
    """Aggregate the fair-odds Kelly report section."""
    inputs = _report_inputs(rows)
    return FairOddsKellyBaselineReportV1(
        method=BASELINE_ID,
        bet_count=len(inputs.bet_decisions),
        abstain_count=_abstain_count(inputs.decisions),
        counts_by_abstention_reason=_abstention_counts(inputs.decisions),
        selected_book_counts=_selected_book_counts(rows),
        win_count=_win_count(inputs.bet_decisions),
        loss_count=_loss_count(inputs.bet_decisions),
        push_count=_push_count(inputs.bet_decisions),
        avg_ev=_mean_or_none(inputs.ev_values),
        avg_stake_fraction=_mean_or_none(inputs.stake_values),
        flat_stake_roi=_flat_stake_roi(inputs.flat_pnl_values),
        stake_weighted_roi=_stake_weighted_roi(
            inputs.stake_pnl_values,
            inputs.settled_stakes,
        ),
        clv=_mean_or_none(inputs.clv_values),
        clv_coverage=_coverage(len(inputs.clv_values), len(inputs.bet_decisions)),
        max_drawdown=_max_drawdown(inputs.flat_pnl_values),
    )


def _report_inputs(rows: Sequence[FairOddsKellySmokeRowV1]) -> _ReportInputs:
    """Precompute decision lists used by fair-odds report aggregation."""
    decisions = [row.decision for row in rows if row.decision is not None]
    bet_decisions = [decision for decision in decisions if decision.decision == "bet"]
    return _ReportInputs(
        decisions=decisions,
        bet_decisions=bet_decisions,
        clv_values=[_decimal(decision.clv) for decision in bet_decisions if decision.clv],
        ev_values=[_decimal(decision.ev) for decision in decisions if decision.ev],
        stake_values=[_decimal(decision.stake_fraction) for decision in bet_decisions],
        flat_pnl_values=[
            _decimal(decision.pnl_flat_stake)
            for decision in bet_decisions
            if decision.pnl_flat_stake is not None
        ],
        stake_pnl_values=[
            _decimal(decision.pnl_stake_weighted)
            for decision in bet_decisions
            if decision.pnl_stake_weighted is not None
        ],
        settled_stakes=[
            _decimal(decision.stake_fraction)
            for decision in bet_decisions
            if decision.pnl_stake_weighted is not None
        ],
    )


def _abstain_count(decisions: Sequence[FairOddsKellyDecisionV1]) -> int:
    """Count abstention decisions."""
    return sum(1 for decision in decisions if decision.decision == "abstain")


def _abstention_counts(
    decisions: Sequence[FairOddsKellyDecisionV1],
) -> dict[str, int]:
    """Count abstention reasons from decision rows."""
    counts: dict[str, int] = {}
    for decision in decisions:
        if decision.abstention_reason is None:
            continue
        counts[decision.abstention_reason] = counts.get(decision.abstention_reason, 0) + 1
    return counts


def _selected_book_counts(rows: Sequence[FairOddsKellySmokeRowV1]) -> dict[str, int]:
    """Count how often each executable book was selected."""
    counts: dict[str, int] = {}
    for row in rows:
        if row.selected_book_name is None:
            continue
        counts[row.selected_book_name] = counts.get(row.selected_book_name, 0) + 1
    return counts


def _win_count(decisions: Sequence[FairOddsKellyDecisionV1]) -> int:
    """Count settled winning bet decisions."""
    return sum(1 for decision in decisions if decision.label_value is True)


def _loss_count(decisions: Sequence[FairOddsKellyDecisionV1]) -> int:
    """Count settled losing bet decisions."""
    return sum(1 for decision in decisions if decision.label_value is False)


def _push_count(decisions: Sequence[FairOddsKellyDecisionV1]) -> int:
    """Count settled push bet decisions."""
    return sum(
        1
        for decision in decisions
        if decision.label_value is None
        and decision.pnl_flat_stake == "0.000000000000"
    )


def _flat_stake_roi(values: Sequence[Decimal]) -> str | None:
    """Return flat-stake ROI over all settled bet decisions."""
    return _mean_or_none(values)


def _stake_weighted_roi(
    pnl_values: Sequence[Decimal],
    stake_values: Sequence[Decimal],
) -> str | None:
    """Return stake-weighted ROI over all settled bet decisions."""
    total_stake = sum(stake_values, _ZERO)
    if not pnl_values or total_stake <= _ZERO:
        return None
    with localcontext() as decimal_context:
        decimal_context.prec = 50
        roi = sum(pnl_values, _ZERO) / total_stake
    return _fixed_decimal(roi, 12)


def _max_drawdown(values: Sequence[Decimal]) -> str | None:
    """Return positive max drawdown from flat-stake settled P&L order."""
    if not values:
        return None
    equity = _ZERO
    peak = _ZERO
    max_drawdown = _ZERO
    for value in values:
        equity += value
        peak = max(peak, equity)
        max_drawdown = max(max_drawdown, peak - equity)
    return _fixed_decimal(max_drawdown, 12)


def _ev(fair_probability: Decimal, offered_odds: Decimal) -> Decimal:
    """Return expected value for one fair probability and offered odds."""
    b = offered_odds - _ONE
    return fair_probability * b - (_ONE - fair_probability)


def _clv(offered_decimal_odds: str, closing_fair_decimal_odds: str) -> str:
    """Return odds-only CLV: offered odds divided by closing fair odds minus one."""
    with localcontext() as decimal_context:
        decimal_context.prec = 50
        value = _decimal(offered_decimal_odds) / _decimal(closing_fair_decimal_odds) - _ONE
    return _fixed_decimal(value, 12)


def _mean_or_none(values: Sequence[Decimal]) -> str | None:
    """Return a fixed-scale mean for non-empty decimal values."""
    if not values:
        return None
    with localcontext() as decimal_context:
        decimal_context.prec = 50
        mean = sum(values, _ZERO) / Decimal(len(values))
    return _fixed_decimal(mean, 12)


def _coverage(numerator: int, denominator: int) -> str:
    """Return fixed-scale coverage for a count ratio."""
    if denominator == 0:
        return "0.000000000000"
    with localcontext() as decimal_context:
        decimal_context.prec = 50
        value = Decimal(numerator) / Decimal(denominator)
    return _fixed_decimal(value, 12)


def _decimal_or_none(value: str | None) -> Decimal | None:
    """Convert an optional decimal string to Decimal."""
    if value is None:
        return None
    return _decimal(value)


def _decimal(value: str | None) -> Decimal:
    """Convert a required decimal string to Decimal."""
    if value is None:
        raise ValueError("missing decimal value")
    return Decimal(value)


def _fixed_decimal(value: Decimal, scale: int) -> str:
    """Quantize a Decimal using round-half-even and fixed scale."""
    with localcontext() as decimal_context:
        decimal_context.prec = max(50, len(value.as_tuple().digits) + scale + 2)
        quantum = Decimal("1").scaleb(-scale)
        quantized = value.quantize(quantum, rounding=ROUND_HALF_EVEN)
    if quantized == 0:
        quantized = abs(quantized)
    return f"{quantized:.{scale}f}"
