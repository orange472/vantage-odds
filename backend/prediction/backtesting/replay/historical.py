"""Generic historical smoke backtest runner infrastructure."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from prediction.backtesting.contracts import (
    BacktestBaselinesV1,
    BacktestInputHashesV1,
    BacktestMetricsV1,
    BacktestParityGatesV1,
    BacktestReportV1,
    BacktestRunV1,
    BacktestSubjectType,
    FairOddsKellyBaselineReportV1,
    FairOddsKellySmokeRowV1,
    HistoricalBacktestConfigV1,
    MarketImpliedBaselineReportV1,
    NoChangeBaselineReportV1,
    backtest_report_without_hash,
    backtest_run_without_hash,
)
from prediction.core.hashing.canonical import canonical_sha256, model_with_hash
from prediction.pipeline.adapters.timescale import ProjectedMarketSnapshot


@dataclass(frozen=True, slots=True)
class HistoricalSmokeEvaluationResult:
    """Evaluator output consumed by the generic historical smoke runner."""

    rows: list[FairOddsKellySmokeRowV1]
    fair_odds_kelly: FairOddsKellyBaselineReportV1
    baseline_config_hash: str


class HistoricalSmokeEvaluator(Protocol):
    """Protocol implemented by baseline and future artifact smoke evaluators."""

    subject_type: BacktestSubjectType
    subject_id: str
    artifact_id: str | None
    baseline_id: str | None

    def evaluate(
        self,
        *,
        run: BacktestRunV1,
        config: HistoricalBacktestConfigV1,
        snapshots: Sequence[ProjectedMarketSnapshot],
    ) -> HistoricalSmokeEvaluationResult:
        """Evaluate snapshots and return ledger rows plus baseline metrics."""
        ...


def run_historical_smoke_backtest(
    *,
    config: HistoricalBacktestConfigV1,
    snapshots: Sequence[ProjectedMarketSnapshot],
    evaluator: HistoricalSmokeEvaluator,
    started_at: str = "2026-04-17T00:00:00Z",
    generated_at: str = "2026-04-17T00:00:00Z",
) -> tuple[BacktestRunV1, list[FairOddsKellySmokeRowV1], BacktestReportV1]:
    """Run a generic deterministic historical smoke backtest."""
    _validate_snapshot_claims(config, snapshots)
    run = _build_run(config, snapshots, evaluator, started_at)
    result = evaluator.evaluate(run=run, config=config, snapshots=snapshots)
    report = _build_report(
        config=config,
        run=run,
        rows=result.rows,
        baselines=_baselines(result.fair_odds_kelly),
        baseline_config_hash=result.baseline_config_hash,
        generated_at=generated_at,
    )
    return run, result.rows, report


def _validate_snapshot_claims(
    config: HistoricalBacktestConfigV1,
    snapshots: Sequence[ProjectedMarketSnapshot],
) -> None:
    """Require projected snapshots to match the report's source claims."""
    for snapshot in snapshots:
        if snapshot.source_type != config.source_type:
            raise ValueError("snapshot source_type does not match historical config")
        if snapshot.evidence_grade != config.evidence_grade:
            raise ValueError("snapshot evidence_grade does not match historical config")
        if (
            config.evidence_grade == "historical_legacy_approx"
            and snapshot.ordering_quality != "legacy_approx"
        ):
            raise ValueError("legacy approximate reports require legacy_approx ordering")


def _build_run(
    config: HistoricalBacktestConfigV1,
    snapshots: Sequence[ProjectedMarketSnapshot],
    evaluator: HistoricalSmokeEvaluator,
    started_at: str,
) -> BacktestRunV1:
    """Build deterministic run metadata for a historical smoke run."""
    run = backtest_run_without_hash(
        backtest_run_id=f"{config.source_identity}:{evaluator.subject_id}:smoke",
        subject_type=evaluator.subject_type,
        subject_id=evaluator.subject_id,
        artifact_id=evaluator.artifact_id,
        baseline_id=evaluator.baseline_id,
        fixture_or_export_identity=config.source_identity,
        source_type=config.source_type,
        evidence_grade=config.evidence_grade,
        state_builder_version="timescale_legacy_snapshot_builder.v1",
        prediction_schedule={
            "policy": config.prediction_schedule_policy,
            "watermark_policy": config.watermark_policy,
            "market_type": config.market_type,
            "market_period": config.market_period,
            "terminal_label_source": config.terminal_label_source,
        },
        prediction_receive_watermarks=[
            snapshot.prediction_receive_watermark_us for snapshot in snapshots
        ],
        deterministic_seed=0,
        started_at=started_at,
    )
    return model_with_hash(run, "canonical_hash")


def _build_report(
    *,
    config: HistoricalBacktestConfigV1,
    run: BacktestRunV1,
    rows: list[FairOddsKellySmokeRowV1],
    baselines: BacktestBaselinesV1,
    baseline_config_hash: str,
    generated_at: str,
) -> BacktestReportV1:
    """Build a deterministic baseline-only report."""
    included, excluded = _split_rows(rows)
    report = backtest_report_without_hash(
        report_id=f"{run.backtest_run_id}:report",
        backtest_run_id=run.backtest_run_id,
        subject_type=run.subject_type,
        subject_id=run.subject_id,
        artifact_id=run.artifact_id,
        baseline_id=run.baseline_id,
        source_type=run.source_type,
        evidence_grade=run.evidence_grade,
        generated_at=generated_at,
        row_count=len(rows),
        included_count=len(included),
        excluded_count=len(excluded),
        counts_by_event=_count(rows, "event_id"),
        counts_by_market=_count(rows, "market_key"),
        counts_by_side=_count(rows, "side_key"),
        counts_by_label=_count_label(rows),
        counts_by_exclusion_reason=_count_exclusion(rows),
        metrics=_metrics(len(included), len(rows)),
        calibration_bins=[],
        baselines=baselines,
        input_hashes=_input_hashes(config, run, rows, baseline_config_hash),
        parity_gates=_baseline_parity_gates(),
        status="pass",
    )
    return model_with_hash(report, "canonical_hash")


def _metrics(included_count: int, row_count: int) -> BacktestMetricsV1:
    """Build placeholder model metrics for a baseline-only smoke report."""
    return BacktestMetricsV1(
        log_loss=None,
        brier_score=None,
        expected_calibration_error=None,
        coverage=_coverage(included_count, row_count),
    )


def _input_hashes(
    config: HistoricalBacktestConfigV1,
    run: BacktestRunV1,
    rows: list[FairOddsKellySmokeRowV1],
    baseline_config_hash: str,
) -> BacktestInputHashesV1:
    """Build report input hashes without artifact-only fields."""
    return BacktestInputHashesV1(
        fixture_or_export_identity=run.fixture_or_export_identity,
        source_evidence_grade=run.evidence_grade,
        prediction_ledger_hash=canonical_sha256(
            [row.model_dump(mode="python") for row in rows]
        ),
        artifact_manifest_hash=None,
        baseline_config_hash=baseline_config_hash,
        source_config_hash=config.canonical_hash,
    )


def _baseline_parity_gates() -> BacktestParityGatesV1:
    """Return model parity gates that do not apply to baseline subjects."""
    return BacktestParityGatesV1(
        context_hash_match="not_applicable",
        feature_frame_hash_match="not_applicable",
        feature_matrix_hash_match="not_applicable",
        prediction_result_hash_match="not_applicable",
    )


def _baselines(fair_odds_kelly: FairOddsKellyBaselineReportV1) -> BacktestBaselinesV1:
    """Build baseline report sections around the fair-odds report."""
    return BacktestBaselinesV1(
        market_implied=MarketImpliedBaselineReportV1(
            method="not_applicable_baseline_smoke",
            log_loss=None,
            brier_score=None,
            coverage="0.000000000000",
        ),
        no_change=NoChangeBaselineReportV1(
            method="not_applicable_baseline_smoke",
            metric=None,
        ),
        fair_odds_kelly=fair_odds_kelly,
    )


def _split_rows(
    rows: list[FairOddsKellySmokeRowV1],
) -> tuple[list[FairOddsKellySmokeRowV1], list[FairOddsKellySmokeRowV1]]:
    """Partition rows into included decisions and excluded rows."""
    included = [row for row in rows if row.exclusion_reason is None]
    excluded = [row for row in rows if row.exclusion_reason is not None]
    return included, excluded


def _count(rows: list[FairOddsKellySmokeRowV1], field: str) -> dict[str, int]:
    """Count rows by a named ledger field."""
    counts: dict[str, int] = {}
    for row in rows:
        key = str(getattr(row, field))
        counts[key] = counts.get(key, 0) + 1
    return counts


def _count_label(rows: list[FairOddsKellySmokeRowV1]) -> dict[str, int]:
    """Count baseline rows by attached label value."""
    counts: dict[str, int] = {}
    for row in rows:
        label = None if row.decision is None else row.decision.label_value
        key = "null" if label is None else str(label).lower()
        counts[key] = counts.get(key, 0) + 1
    return counts


def _count_exclusion(rows: list[FairOddsKellySmokeRowV1]) -> dict[str, int]:
    """Count excluded rows by explicit exclusion reason."""
    counts: dict[str, int] = {}
    for row in rows:
        if row.exclusion_reason is None:
            continue
        counts[row.exclusion_reason] = counts.get(row.exclusion_reason, 0) + 1
    return counts


def _coverage(included_count: int, row_count: int) -> str:
    """Return deterministic report coverage for included smoke rows."""
    if row_count == 0:
        return "0.000000000000"
    return f"{included_count / row_count:.12f}"
