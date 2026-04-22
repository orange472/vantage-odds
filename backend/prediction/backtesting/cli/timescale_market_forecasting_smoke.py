"""CLI for read-only Timescale baseline and market-forecasting smoke runs."""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from prediction.backtesting.bankroll import (
    BankrollBetV1,
    BankrollLedgerRowV1,
    fair_odds_rows_to_bankroll_bets,
    simulate_bankroll,
)
from prediction.backtesting.baselines.fair_odds_smoke import (
    FairOddsKellySmokeEvaluator,
)
from prediction.backtesting.contracts import (
    FairOddsKellyConfigV1,
    FairOddsKellySmokeRowV1,
    HistoricalBacktestConfigV1,
    historical_backtest_config_without_hash,
)
from prediction.backtesting.market_forecasting import (
    MarketForecastingDecision,
    MarketForecastingDecisionConfig,
    decisions_to_bankroll_bets,
    train_and_backtest_market_forecasting,
)
from prediction.backtesting.replay.historical import run_historical_smoke_backtest
from prediction.core.hashing.canonical import canonical_sha256, model_with_hash
from prediction.models.market_forecasting.artifact import (
    MarketForecastingArtifact,
    MarketForecastingTrainingConfig,
    artifact_payload,
)
from prediction.models.market_forecasting.dataset import (
    FEATURE_NAMES,
    MarketForecastingDatasetConfig,
    MarketForecastingExample,
    build_examples,
)
from prediction.pipeline.adapters.timescale import (
    ProjectedMarketSnapshot,
    TimescaleLegacyOddsSnapshotSource,
    prediction_timescale_dsn,
)
from prediction.pipeline.labels.full_game import (
    FullGameLabelResolver,
    NbaApiFullGameLabelResolver,
)


@dataclass(frozen=True, slots=True)
class _MarketTypeResult:
    """Baseline and model outputs for one market type."""

    summary: dict[str, object]
    detail: dict[str, object]
    baseline_bets: list[BankrollBetV1]
    model_bets: list[BankrollBetV1]


@dataclass(frozen=True, slots=True)
class _BaselineResult:
    """Fair-odds baseline outputs for one market type."""

    bankroll: dict[str, object]
    bets: list[BankrollBetV1]
    config: FairOddsKellyConfigV1
    ledger: list[BankrollLedgerRowV1]
    report: dict[str, object]
    rows: list[FairOddsKellySmokeRowV1]


@dataclass(frozen=True, slots=True)
class _ModelResult:
    """Market-forecasting model outputs for one market type."""

    artifact: MarketForecastingArtifact
    bets: list[BankrollBetV1]
    dataset_config: MarketForecastingDatasetConfig
    decision_config: MarketForecastingDecisionConfig
    decisions: list[MarketForecastingDecision]
    examples: list[MarketForecastingExample]
    ledger: list[BankrollLedgerRowV1]
    report: dict[str, object]
    settlement_examples: int
    training_config: MarketForecastingTrainingConfig


def main() -> int:
    """Run the Timescale market-forecasting smoke CLI."""
    parser = _parser()
    args = parser.parse_args()
    return asyncio.run(_async_main(args))


async def _async_main(args: argparse.Namespace) -> int:
    """Load snapshots, run baseline/model smoke paths, and print JSON."""
    dsn = prediction_timescale_dsn(
        allow_history_fallback=args.allow_history_dsn_fallback
    )
    if dsn is None:
        print(json.dumps(_missing_dsn_payload(), sort_keys=True))
        return 2

    source = TimescaleLegacyOddsSnapshotSource(dsn)
    market_results: dict[str, object] = {}
    market_details: dict[str, object] = {}
    combined_baseline_bets = []
    combined_model_bets = []
    for market_type in _parse_csv(args.market_types):
        result = await _run_market_type(args, source, market_type)
        market_results[market_type] = result.summary
        market_details[market_type] = result.detail
        combined_baseline_bets.extend(result.baseline_bets)
        combined_model_bets.extend(result.model_bets)

    combined_baseline_ledger, combined_baseline = simulate_bankroll(
        combined_baseline_bets,
        initial_bankroll=args.initial_bankroll,
    )
    combined_model_ledger, combined_model = simulate_bankroll(
        combined_model_bets,
        initial_bankroll=args.initial_bankroll,
    )
    payload: dict[str, object] = {
        "evidence_grade": "historical_legacy_approx",
        "initial_bankroll": args.initial_bankroll,
        "market_types": market_results,
        "combined_baseline_bankroll": asdict(combined_baseline),
        "combined_market_forecasting_bankroll": asdict(combined_model),
        "source_warning": (
            "historical_legacy_approx: legacy bridge timestamps do not prove "
            "exact receive-watermark availability"
        ),
    }
    payload["canonical_hash"] = canonical_sha256(payload)
    detail_path = _detail_output_path(
        args.output_json,
        args.output_detail_json,
    )
    if detail_path is not None:
        _write_detail_output(
            _detail_payload(
                args=args,
                summary_hash=str(payload["canonical_hash"]),
                market_details=market_details,
                combined_baseline_ledger=combined_baseline_ledger,
                combined_model_ledger=combined_model_ledger,
            ),
            detail_path,
        )
    output = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    _write_output(output, args.output_json)
    return 0


async def _run_market_type(
    args: argparse.Namespace,
    source: TimescaleLegacyOddsSnapshotSource,
    market_type: str,
) -> _MarketTypeResult:
    """Run baseline and model smoke evaluation for one market type."""
    config = _config_from_args(args, market_type)
    snapshots = await source.load_snapshots(config)
    label_resolver = _label_resolver_from_args(args, snapshots)
    baseline = _run_baseline(args, config, snapshots, label_resolver)
    model = _run_model(args, config, snapshots, label_resolver)
    return _MarketTypeResult(
        baseline_bets=baseline.bets,
        detail=_market_detail(
            config=config,
            baseline=baseline,
            model=model,
            snapshots=snapshots,
        ),
        model_bets=model.bets,
        summary=_market_summary(
            baseline=baseline,
            model=model,
            snapshots=snapshots,
        ),
    )


def _run_baseline(
    args: argparse.Namespace,
    config: HistoricalBacktestConfigV1,
    snapshots: list[ProjectedMarketSnapshot],
    label_resolver: FullGameLabelResolver | None,
) -> _BaselineResult:
    """Run the fair-odds baseline for one market type."""
    kelly_config = FairOddsKellyConfigV1()
    _, rows, report = run_historical_smoke_backtest(
        config=config,
        snapshots=snapshots,
        evaluator=FairOddsKellySmokeEvaluator(
            kelly_config,
            label_resolver=label_resolver,
        ),
    )
    bets = fair_odds_rows_to_bankroll_bets(rows)
    ledger, bankroll = simulate_bankroll(bets, initial_bankroll=args.initial_bankroll)
    return _BaselineResult(
        bankroll=asdict(bankroll),
        bets=bets,
        config=kelly_config,
        ledger=ledger,
        report=report.model_dump(mode="python"),
        rows=rows,
    )


def _run_model(
    args: argparse.Namespace,
    config: HistoricalBacktestConfigV1,
    snapshots: list[ProjectedMarketSnapshot],
    label_resolver: FullGameLabelResolver | None,
) -> _ModelResult:
    """Build examples and run the market-forecasting smoke model."""
    dataset_config = _dataset_config_from_args(args)
    training_config = MarketForecastingTrainingConfig()
    decision_config = MarketForecastingDecisionConfig(min_ev=args.model_min_ev)
    examples = _model_examples(snapshots, dataset_config, label_resolver)
    artifact, decisions, model_report = train_and_backtest_market_forecasting(
        examples,
        decision_config=decision_config,
        initial_bankroll=args.initial_bankroll,
        require_settlement_labels=config.require_terminal_label,
        training_config=training_config,
    )
    bets = decisions_to_bankroll_bets(decisions)
    ledger, _ = simulate_bankroll(bets, initial_bankroll=args.initial_bankroll)
    return _ModelResult(
        artifact=artifact,
        bets=bets,
        dataset_config=dataset_config,
        decision_config=decision_config,
        decisions=decisions,
        examples=examples,
        ledger=ledger,
        report=asdict(model_report),
        settlement_examples=_settlement_example_count(examples),
        training_config=training_config,
    )


def _model_examples(
    snapshots: list[ProjectedMarketSnapshot],
    config: MarketForecastingDatasetConfig,
    label_resolver: FullGameLabelResolver | None,
) -> list[MarketForecastingExample]:
    """Build market-forecasting examples from point-in-time snapshots."""
    return build_examples(
        snapshots,
        config=config,
        label_resolver=label_resolver,
    )


def _dataset_config_from_args(
    args: argparse.Namespace,
) -> MarketForecastingDatasetConfig:
    """Build the market-forecasting dataset config from CLI args."""
    return MarketForecastingDatasetConfig(
        executable_books=tuple(_parse_csv(args.executable_books)),
        horizon_seconds=args.model_horizon_seconds,
        window_seconds=args.model_window_seconds,
    )


def _market_summary(
    *,
    baseline: _BaselineResult,
    model: _ModelResult,
    snapshots: list[ProjectedMarketSnapshot],
) -> dict[str, object]:
    """Build the compact market-type summary."""
    report = baseline.report
    baselines = report["baselines"]
    if not isinstance(baselines, dict):
        raise TypeError("baseline report baselines must be a dict")
    return {
        "baseline_bankroll": baseline.bankroll,
        "baseline_report_hash": report["canonical_hash"],
        "baseline_rows": len(baseline.rows),
        "evidence_grade": report["evidence_grade"],
        "excluded_count": report["excluded_count"],
        "fair_odds_kelly": baselines["fair_odds_kelly"],
        "included_count": report["included_count"],
        "label_counts": report["counts_by_label"],
        "market_forecasting": model.report,
        "market_forecasting_examples": len(model.examples),
        "market_forecasting_settlement_examples": model.settlement_examples,
        "source_rejection_counts": _source_rejection_counts(snapshots),
        "snapshot_count": len(snapshots),
    }


def _market_detail(
    *,
    config: HistoricalBacktestConfigV1,
    baseline: _BaselineResult,
    model: _ModelResult,
    snapshots: list[ProjectedMarketSnapshot],
) -> dict[str, object]:
    """Build the detailed audit payload for one market type."""
    return {
        "baseline": {
            "bankroll": baseline.bankroll,
            "bankroll_ledger": [asdict(row) for row in baseline.ledger],
            "bet_count": len(_baseline_bet_details(baseline.rows)),
            "bets": _baseline_bet_details(baseline.rows),
            "config": baseline.config.model_dump(mode="python"),
            "report": baseline.report,
            "subject_id": "fair_odds_kelly.v1",
            "subject_type": "baseline",
        },
        "historical_config": config.model_dump(mode="python"),
        "market_forecasting": {
            "artifact": _model_artifact_detail(model.artifact),
            "bankroll_ledger": [asdict(row) for row in model.ledger],
            "bet_count": len(_model_bet_details(model.decisions, model.examples)),
            "bets": _model_bet_details(model.decisions, model.examples),
            "dataset_config": _dataset_config_detail(model.dataset_config),
            "decision_config": _decision_config_detail(model.decision_config),
            "report": model.report,
            "settlement_examples": model.settlement_examples,
            "subject_id": "market_forecasting.logit_delta_linear_v1",
            "subject_type": "artifact",
            "training_config": _training_config_detail(model.training_config),
        },
        "snapshot_count": len(snapshots),
        "source_rejection_counts": _source_rejection_counts(snapshots),
    }


def _detail_payload(
    *,
    args: argparse.Namespace,
    summary_hash: str,
    market_details: dict[str, object],
    combined_baseline_ledger: list[BankrollLedgerRowV1],
    combined_model_ledger: list[BankrollLedgerRowV1],
) -> dict[str, object]:
    """Build the portfolio audit payload written beside the compact summary."""
    payload: dict[str, object] = {
        "cli_config": _cli_config_detail(args),
        "combined_baseline_ledger": [
            asdict(row) for row in combined_baseline_ledger
        ],
        "combined_market_forecasting_ledger": [
            asdict(row) for row in combined_model_ledger
        ],
        "evidence_grade": "historical_legacy_approx",
        "market_types": market_details,
        "schema_version": "timescale_market_forecasting_smoke_audit.v1",
        "source_warning": (
            "historical_legacy_approx: legacy bridge timestamps do not prove "
            "exact receive-watermark availability"
        ),
        "summary_hash": summary_hash,
    }
    payload["canonical_hash"] = canonical_sha256(payload)
    return payload


def _baseline_bet_details(
    rows: list[FairOddsKellySmokeRowV1],
) -> list[dict[str, object]]:
    """Return executed fair-odds baseline bets with settlement fields."""
    details: list[dict[str, object]] = []
    for row in rows:
        decision = row.decision
        if decision is None or decision.decision != "bet":
            continue
        details.append(
            {
                "closing_decimal_odds": decision.closing_decimal_odds,
                "closing_snapshot_hash": row.closing_snapshot_hash,
                "clv": decision.clv,
                "decision": decision.decision,
                "decision_hash": row.decision_hash,
                "event_id": row.event_id,
                "ev": decision.ev,
                "fair_probability": decision.fair_probability,
                "final_score_away": decision.final_score_away,
                "final_score_home": decision.final_score_home,
                "full_kelly_fraction": decision.full_kelly_fraction,
                "label_source": decision.label_source,
                "label_source_event_id": decision.label_source_event_id,
                "label_source_game_id": decision.label_source_game_id,
                "label_value": decision.label_value,
                "market_key": row.market_key,
                "market_state_hash": row.market_state_hash,
                "offered_decimal_odds": decision.offered_decimal_odds,
                "pnl_flat_stake": decision.pnl_flat_stake,
                "pnl_stake_weighted": decision.pnl_stake_weighted,
                "prediction_event_ts_us": row.prediction_event_ts_us,
                "prediction_receive_watermark_us": row.prediction_receive_watermark_us,
                "row_id": row.row_id,
                "selected_book_id": row.selected_book_id,
                "selected_book_name": row.selected_book_name,
                "settlement_hash": decision.settlement_hash,
                "side_key": row.side_key,
                "snapshot_hash": row.snapshot_hash,
                "stake_fraction": decision.stake_fraction,
            }
        )
    return details


def _model_bet_details(
    decisions: list[MarketForecastingDecision],
    examples: list[MarketForecastingExample],
) -> list[dict[str, object]]:
    """Return executed model bets with prediction inputs and settlement fields."""
    examples_by_row_id = {example.row_id: example for example in examples}
    details: list[dict[str, object]] = []
    for decision in decisions:
        if decision.decision != "bet":
            continue
        example = examples_by_row_id.get(decision.row_id)
        detail = _model_decision_detail(decision, example)
        detail["decision_hash"] = canonical_sha256(detail)
        details.append(detail)
    return details


def _model_decision_detail(
    decision: MarketForecastingDecision,
    example: MarketForecastingExample | None,
) -> dict[str, object]:
    """Return one model bet detail row before its row hash is attached."""
    detail: dict[str, object] = {
        "current_fair_probability": decision.current_fair_probability,
        "decision": decision.decision,
        "event_id": decision.event_id,
        "ev": decision.ev,
        "market_key": decision.market_key,
        "market_type": decision.market_type,
        "offered_decimal_odds": decision.offered_decimal_odds,
        "pnl_flat_stake": decision.pnl_flat_stake,
        "predicted_future_fair_probability": (
            decision.predicted_future_fair_probability
        ),
        "prediction_receive_watermark_us": decision.prediction_receive_watermark_us,
        "row_id": decision.row_id,
        "settlement_is_push": decision.settlement_is_push,
        "settlement_label_value": decision.settlement_label_value,
        "side_key": decision.side_key,
        "stake_fraction": decision.stake_fraction,
    }
    if example is not None:
        detail.update(
            {
                "features": _feature_map(example),
                "future_fair_probability": example.future_fair_probability,
                "future_receive_watermark_us": example.future_receive_watermark_us,
                "market_period": example.market_period,
                "selected_book_id": example.selected_book_id,
                "target_logit_delta": example.target_logit_delta,
            }
        )
    return detail


def _model_artifact_detail(
    artifact: MarketForecastingArtifact,
) -> dict[str, object]:
    """Return saved model parameters plus their deterministic hash."""
    payload = artifact_payload(artifact)
    payload["model_hash"] = artifact.model_hash()
    return payload


def _feature_map(example: MarketForecastingExample) -> dict[str, str]:
    """Return named feature values for one model input row."""
    return dict(zip(FEATURE_NAMES, example.features, strict=True))


def _dataset_config_detail(config: MarketForecastingDatasetConfig) -> dict[str, object]:
    """Return dataset config without tuple or float leakage."""
    return {
        "executable_books": list(config.executable_books),
        "horizon_seconds": config.horizon_seconds,
        "window_seconds": config.window_seconds,
    }


def _decision_config_detail(config: MarketForecastingDecisionConfig) -> dict[str, str]:
    """Return decision config as canonical decimal strings."""
    return {
        "kelly_fraction": _fixed_rate(config.kelly_fraction),
        "max_stake_fraction": _fixed_rate(config.max_stake_fraction),
        "min_ev": _fixed_rate(config.min_ev),
    }


def _training_config_detail(
    config: MarketForecastingTrainingConfig,
) -> dict[str, object]:
    """Return training config as canonical decimal strings."""
    return {
        "embargo_seconds": config.embargo_seconds,
        "epochs": config.epochs,
        "l2": _fixed_rate(config.l2),
        "learning_rate": _fixed_rate(config.learning_rate),
        "train_fraction": _fixed_rate(config.train_fraction),
    }


def _cli_config_detail(args: argparse.Namespace) -> dict[str, object]:
    """Return the CLI parameters that materially define the smoke run."""
    return {
        "allow_history_dsn_fallback": args.allow_history_dsn_fallback,
        "allow_unlabeled": args.allow_unlabeled,
        "clv_horizon_seconds": args.clv_horizon_seconds,
        "clv_policy": args.clv_policy,
        "clv_window_seconds": args.clv_window_seconds,
        "end": args.end,
        "executable_books": _parse_csv(args.executable_books),
        "initial_bankroll": args.initial_bankroll,
        "label_source": args.label_source,
        "market_period": args.market_period,
        "market_types": _parse_csv(args.market_types),
        "max_decisions": args.max_decisions,
        "max_games": args.max_games,
        "max_markets": args.max_markets,
        "max_snapshots": args.max_snapshots,
        "model_horizon_seconds": args.model_horizon_seconds,
        "model_min_ev": _fixed_rate(args.model_min_ev),
        "model_window_seconds": args.model_window_seconds,
        "source_identity": args.source_identity,
        "sport": args.sport,
        "start": args.start,
    }


def _fixed_rate(value: float) -> str:
    """Return a deterministic string for CLI/training float config values."""
    return f"{value:.12f}"


def _config_from_args(
    args: argparse.Namespace,
    market_type: str,
) -> HistoricalBacktestConfigV1:
    """Build a hashed historical backtest config from CLI arguments."""
    label_source = args.label_source
    require_label = label_source != "none" and not args.allow_unlabeled
    return model_with_hash(
        historical_backtest_config_without_hash(
            source_identity=args.source_identity,
            sport_key=args.sport,
            market_type=market_type,
            market_period=args.market_period,
            time_window_start=args.start,
            time_window_end=args.end,
            max_games=args.max_games,
            max_markets=args.max_markets,
            max_snapshots=args.max_snapshots,
            max_prediction_rows=args.max_decisions,
            max_decisions=args.max_decisions,
            executable_book_filter=_parse_csv(args.executable_books),
            clv_horizon_seconds=args.clv_horizon_seconds,
            clv_window_seconds=args.clv_window_seconds,
            clv_policy=args.clv_policy,
            terminal_label_source=label_source,
            require_terminal_label=require_label,
        ),
        "canonical_hash",
    )


def _label_resolver_from_args(
    args: argparse.Namespace,
    snapshots: list[ProjectedMarketSnapshot],
) -> FullGameLabelResolver | None:
    """Build the optional terminal-label resolver requested by CLI args."""
    if args.label_source != "nba-api":
        return None
    return NbaApiFullGameLabelResolver.from_snapshots(snapshots)


def _missing_dsn_payload() -> dict[str, str]:
    """Return the compact JSON error payload for missing DSNs."""
    return {
        "error": "Timescale DSN not configured",
        "required_env": "PREDICTION_TIMESCALE_READONLY_DSN",
        "fallback_env": "HISTORY_DATABASE_URL",
        "fallback_requires_flag": "--allow-history-dsn-fallback",
    }


def _write_output(output: str, output_json: str | None) -> None:
    """Write compact JSON to stdout and optionally to a file."""
    if output_json is not None:
        Path(output_json).write_text(output + "\n", encoding="utf-8")
    print(output)


def _write_detail_output(payload: dict[str, object], output_json: Path) -> None:
    """Write detailed audit JSON to a sidecar file."""
    output_json.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _detail_output_path(
    output_json: str | None,
    output_detail_json: str | None,
) -> Path | None:
    """Return the explicit or automatic audit JSON path for a run."""
    if output_detail_json is not None:
        return Path(output_detail_json)
    if output_json is None:
        return None
    path = Path(output_json)
    suffix = path.suffix or ".json"
    return path.with_name(f"{path.stem}.detail{suffix}")


def _parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Run historical_legacy_approx market-forecasting smoke tests"
    )
    parser.add_argument("--source-identity", default="timescale_legacy_bridge")
    parser.add_argument("--sport", default="NBA")
    parser.add_argument("--market-types", default="moneyline,spread,total")
    parser.add_argument("--market-period", default="full")
    parser.add_argument("--start", default=None)
    parser.add_argument("--end", default=None)
    parser.add_argument("--max-games", type=int, default=50)
    parser.add_argument("--max-markets", type=int, default=150)
    parser.add_argument("--max-snapshots", type=int, default=3000)
    parser.add_argument("--max-decisions", type=int, default=3000)
    parser.add_argument("--executable-books", default="DraftKings,FanDuel")
    parser.add_argument(
        "--clv-policy",
        choices=("disabled", "future_fair_by_horizon"),
        default="future_fair_by_horizon",
    )
    parser.add_argument("--clv-horizon-seconds", type=int, default=3600)
    parser.add_argument("--clv-window-seconds", type=int, default=3600)
    parser.add_argument("--model-horizon-seconds", type=int, default=300)
    parser.add_argument("--model-window-seconds", type=int, default=300)
    parser.add_argument("--model-min-ev", type=float, default=0.02)
    parser.add_argument(
        "--label-source",
        choices=("none", "nba-api"),
        default="nba-api",
    )
    parser.add_argument("--allow-unlabeled", action="store_true")
    parser.add_argument("--initial-bankroll", default="100.000000000000")
    parser.add_argument("--output-json", default=None)
    parser.add_argument("--output-detail-json", default=None)
    parser.add_argument("--allow-history-dsn-fallback", action="store_true")
    return parser


def _parse_csv(value: str) -> list[str]:
    """Parse a comma-separated argument into non-empty tokens."""
    return [item.strip() for item in value.split(",") if item.strip()]


def _settlement_example_count(examples: object) -> int:
    """Count examples with a terminal win/loss/push settlement label."""
    if not isinstance(examples, list):
        raise TypeError("model examples payload must be a list")
    return sum(
        1
        for example in examples
        if example.settlement_label_value is not None or example.settlement_is_push
    )


def _source_rejection_counts(
    snapshots: list[ProjectedMarketSnapshot],
) -> dict[str, int]:
    """Aggregate source-row rejections reported by projected snapshots."""
    counts: dict[str, int] = {}
    seen: set[tuple[str, tuple[tuple[str, int], ...]]] = set()
    for snapshot in snapshots:
        items = tuple(sorted(snapshot.rejected_counts.items()))
        key = (snapshot.market_key, items)
        if key in seen:
            continue
        seen.add(key)
        for reason, count in items:
            counts[reason] = counts.get(reason, 0) + count
    return dict(sorted(counts.items()))


if __name__ == "__main__":
    raise SystemExit(main())
