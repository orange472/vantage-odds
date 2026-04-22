"""CLI for read-only Timescale fair-odds Kelly smoke backtests."""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import asdict
from pathlib import Path

from prediction.backtesting.bankroll import (
    fair_odds_rows_to_bankroll_bets,
    simulate_bankroll,
)
from prediction.backtesting.baselines.fair_odds_smoke import (
    FairOddsKellySmokeEvaluator,
)
from prediction.backtesting.contracts import (
    BacktestReportV1,
    FairOddsKellyConfigV1,
    FairOddsKellySmokeRowV1,
    HistoricalBacktestConfigV1,
    historical_backtest_config_without_hash,
)
from prediction.backtesting.replay.historical import run_historical_smoke_backtest
from prediction.core.hashing.canonical import model_with_hash
from prediction.pipeline.adapters.timescale import (
    ProjectedMarketSnapshot,
    TimescaleLegacyOddsSnapshotSource,
    prediction_timescale_dsn,
)
from prediction.pipeline.labels.full_game import (
    FullGameLabelResolver,
    NbaApiFullGameLabelResolver,
)


def main() -> int:
    """Run the Timescale fair-odds smoke CLI."""
    parser = _parser()
    args = parser.parse_args()
    return asyncio.run(_async_main(args))


async def _async_main(args: argparse.Namespace) -> int:
    """Load Timescale snapshots, run the evaluator, and print JSON summary."""
    dsn = prediction_timescale_dsn(
        allow_history_fallback=args.allow_history_dsn_fallback
    )
    if dsn is None:
        print(json.dumps(_missing_dsn_payload(), sort_keys=True))
        return 2

    config = _config_from_args(args)
    source = TimescaleLegacyOddsSnapshotSource(dsn)
    snapshots = await source.load_snapshots(config)
    label_resolver = _label_resolver_from_args(args, snapshots)
    _, rows, report = run_historical_smoke_backtest(
        config=config,
        snapshots=snapshots,
        evaluator=FairOddsKellySmokeEvaluator(
            FairOddsKellyConfigV1(),
            label_resolver=label_resolver,
        ),
    )
    summary = _summary(
        report,
        rows,
        snapshots,
        args.label_source,
        args.initial_bankroll,
    )
    output = json.dumps(summary, sort_keys=True, separators=(",", ":"))
    _write_output(output, args.output_json)
    return 0


def _missing_dsn_payload() -> dict[str, str]:
    """Return the compact JSON error payload for missing DSNs."""
    return {
        "error": "Timescale DSN not configured",
        "required_env": "PREDICTION_TIMESCALE_READONLY_DSN",
        "fallback_env": "HISTORY_DATABASE_URL",
        "fallback_requires_flag": "--allow-history-dsn-fallback",
    }


def _config_from_args(args: argparse.Namespace) -> HistoricalBacktestConfigV1:
    """Build a hashed historical backtest config from CLI arguments."""
    return model_with_hash(
        historical_backtest_config_without_hash(
            source_identity=args.source_identity,
            sport_key=args.sport,
            market_type=args.market_type,
            market_period=args.market_period,
            time_window_start=args.start,
            time_window_end=args.end,
            max_games=args.max_games,
            max_markets=args.max_markets,
            max_snapshots=args.max_snapshots,
            max_prediction_rows=args.max_decisions,
            max_decisions=args.max_decisions,
            executable_book_filter=_parse_books(args.executable_books),
            clv_horizon_seconds=args.clv_horizon_seconds,
            clv_window_seconds=args.clv_window_seconds,
            clv_policy=args.clv_policy,
            terminal_label_source=args.label_source,
            require_terminal_label=args.require_terminal_label,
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


def _write_output(output: str, output_json: str | None) -> None:
    """Write compact JSON to stdout and optionally to a file."""
    if output_json is not None:
        Path(output_json).write_text(output + "\n")
    print(output)


def _parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        description="Run historical_legacy_approx fair-odds Kelly smoke backtest"
    )
    parser.add_argument("--source-identity", default="timescale_legacy_bridge")
    parser.add_argument("--sport", default="NBA")
    parser.add_argument("--market-type", default="spread")
    parser.add_argument("--market-period", default="full")
    parser.add_argument("--start", default=None)
    parser.add_argument("--end", default=None)
    parser.add_argument("--max-games", type=int, default=50)
    parser.add_argument("--max-markets", type=int, default=50)
    parser.add_argument("--max-snapshots", type=int, default=500)
    parser.add_argument("--max-decisions", type=int, default=500)
    parser.add_argument("--executable-books", default="")
    parser.add_argument(
        "--clv-policy",
        choices=("disabled", "future_fair_by_horizon"),
        default="future_fair_by_horizon",
    )
    parser.add_argument("--clv-horizon-seconds", type=int, default=3600)
    parser.add_argument("--clv-window-seconds", type=int, default=3600)
    parser.add_argument(
        "--label-source",
        choices=("none", "nba-api"),
        default="none",
    )
    parser.add_argument("--require-terminal-label", action="store_true")
    parser.add_argument("--initial-bankroll", default="100.000000000000")
    parser.add_argument("--output-json", default=None)
    parser.add_argument("--allow-history-dsn-fallback", action="store_true")
    return parser


def _parse_books(value: str) -> list[str]:
    """Parse a comma-separated executable book filter."""
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def _summary(
    report: BacktestReportV1,
    rows: list[FairOddsKellySmokeRowV1],
    snapshots: list[ProjectedMarketSnapshot],
    label_source: str,
    initial_bankroll: str,
) -> dict[str, object]:
    """Return compact smoke output without leaking connection details."""
    report_dict = report.model_dump(mode="python")
    fair = report_dict["baselines"]["fair_odds_kelly"]
    _, bankroll = simulate_bankroll(
        fair_odds_rows_to_bankroll_bets(rows),
        initial_bankroll=initial_bankroll,
    )
    return {
        "artifact_id": None,
        "baseline_id": report_dict["baseline_id"],
        "bankroll": asdict(bankroll),
        "canonical_hash": report_dict["canonical_hash"],
        "evidence_grade": report_dict["evidence_grade"],
        "fair_odds_kelly": fair,
        "exclusion_counts": report_dict["counts_by_exclusion_reason"],
        "label_counts": report_dict["counts_by_label"],
        "label_source": label_source,
        "report_id": report_dict["report_id"],
        "row_count": report_dict["row_count"],
        "included_count": report_dict["included_count"],
        "excluded_count": report_dict["excluded_count"],
        "source_rejection_counts": _source_rejection_counts(snapshots),
        "source_type": report_dict["source_type"],
        "source_warning": (
            "historical_legacy_approx: legacy bridge timestamps do not prove "
            "exact receive-watermark availability"
        ),
        "status": report_dict["status"],
        "smoke_rows": len(rows),
    }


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
