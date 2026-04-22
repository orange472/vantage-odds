"""Fixture-only backtest replay path for prediction parity."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from prediction.backtesting.contracts import (
    BacktestBaselinesV1,
    BacktestInputHashesV1,
    BacktestMetricsV1,
    BacktestParityGatesV1,
    BacktestPredictionRowV1,
    BacktestReportV1,
    BacktestRunV1,
    FairOddsKellyBaselineReportV1,
    MarketImpliedBaselineReportV1,
    NoChangeBaselineReportV1,
    backtest_report_without_hash,
    backtest_run_without_hash,
)
from prediction.core.contracts.context import StreamingContextV1
from prediction.core.contracts.features import FeatureFrame, FeatureMatrixV1
from prediction.core.hashing.canonical import canonical_sha256, model_with_hash
from prediction.models.live_spread.artifact import (
    ToyLiveSpreadArtifact,
    ToyScoringInput,
)
from prediction.models.live_spread.feature_builder import (
    build_candidate_frame,
    build_feature_matrix,
    select_feature_frame,
)
from prediction.pipeline.adapters.envelopes import EngineEventEnvelopeV1
from prediction.pipeline.labels.outcome import (
    SpreadOutcomeLabel,
    resolve_home_spread_label,
)
from prediction.pipeline.state.replay import ReplayRequest, build_context_from_envelopes
from prediction.serving.contracts import PredictionResultV1


@dataclass(frozen=True, slots=True)
class _FixtureScore:
    """Intermediate fixture scoring outputs used by row construction."""

    context: StreamingContextV1
    frame: FeatureFrame
    matrix: FeatureMatrixV1
    prediction: PredictionResultV1


def run_live_spread_fixture_backtest(
    envelopes: list[EngineEventEnvelopeV1],
    request: ReplayRequest,
    artifact: ToyLiveSpreadArtifact,
    *,
    expected_hashes: Mapping[str, str] | None = None,
) -> tuple[BacktestRunV1, list[BacktestPredictionRowV1], BacktestReportV1]:
    """Run the deterministic golden live-spread backtest path."""
    run = _build_fixture_run(request, artifact)
    score = _score_fixture(envelopes, request, artifact)
    label = _resolve_fixture_label(envelopes, request, score.context)
    row = _build_prediction_row(run, request, artifact, score, label)
    report = _build_report(run, [row], artifact, expected_hashes)
    return run, [row], report


def _build_fixture_run(
    request: ReplayRequest,
    artifact: ToyLiveSpreadArtifact,
) -> BacktestRunV1:
    """Build deterministic run metadata for the golden fixture."""
    run = backtest_run_without_hash(
        backtest_run_id=f"{request.fixture_id}:backtest",
        subject_type="artifact",
        subject_id=artifact.manifest.artifact_id,
        artifact_id=artifact.manifest.artifact_id,
        baseline_id=None,
        fixture_or_export_identity=request.fixture_id,
        source_type="fixture",
        evidence_grade="golden_parity",
        state_builder_version="prediction_state_builder.fixture.v1",
        prediction_schedule={
            "event_id": request.event_id,
            "market_key": request.market_key,
            "prediction_event_ts_us": request.prediction_event_ts_us,
        },
        prediction_receive_watermarks=[request.prediction_receive_watermark_us],
        deterministic_seed=0,
        started_at="2026-04-17T00:00:00Z",
    )
    return model_with_hash(run, "canonical_hash")


def _score_fixture(
    envelopes: list[EngineEventEnvelopeV1],
    request: ReplayRequest,
    artifact: ToyLiveSpreadArtifact,
) -> _FixtureScore:
    """Build context, features, matrix, and prediction for one fixture row."""
    context = build_context_from_envelopes(envelopes, request)
    candidate = build_candidate_frame(context)
    frame = select_feature_frame(candidate, artifact.feature_schema)
    matrix = build_feature_matrix(frame, artifact.feature_schema)
    prediction = artifact.predict(
        ToyScoringInput(
            matrix=matrix,
            request_id=f"{request.fixture_id}:request",
            prediction_event_ts_us=request.prediction_event_ts_us,
            prediction_receive_watermark_us=request.prediction_receive_watermark_us,
            feature_frame_hash=frame.feature_frame_hash,
            feature_event_ts_max_us=frame.rows[0].feature_event_ts_max_us,
            feature_received_ts_max_us=frame.rows[0].feature_received_ts_max_us,
        )
    )
    return _FixtureScore(context, frame, matrix, prediction)


def _resolve_fixture_label(
    envelopes: list[EngineEventEnvelopeV1],
    request: ReplayRequest,
    context: StreamingContextV1,
) -> SpreadOutcomeLabel:
    """Resolve the terminal label for the fixture row."""
    return resolve_home_spread_label(
        envelopes,
        event_id=request.event_id,
        threshold_points=context.market_state.home_cover_threshold_points,
        ambiguous_market=context.market_state.is_ambiguous,
    )


def _build_prediction_row(
    run: BacktestRunV1,
    request: ReplayRequest,
    artifact: ToyLiveSpreadArtifact,
    score: _FixtureScore,
    label: SpreadOutcomeLabel,
) -> BacktestPredictionRowV1:
    """Build the prediction ledger row for one scored fixture."""
    return BacktestPredictionRowV1(
        backtest_run_id=run.backtest_run_id,
        row_id=f"{request.fixture_id}:row:0",
        event_id=request.event_id,
        market_key=request.market_key,
        side_key=request.side_key,
        prediction_event_ts_us=request.prediction_event_ts_us,
        prediction_receive_watermark_us=request.prediction_receive_watermark_us,
        streaming_context_hash=score.context.streaming_context_hash,
        feature_schema_hash=artifact.feature_schema.canonical_hash,
        feature_frame_hash=score.frame.feature_frame_hash,
        feature_matrix_hash=score.matrix.feature_matrix_hash,
        prediction_result_hash=score.prediction.prediction_result_hash,
        probability_or_value=score.prediction.probability,
        market_baseline_value=None,
        label_value=label.label_value,
        exclusion_reason=label.exclusion_reason,
        feature_received_ts_max_us=score.frame.rows[0].feature_received_ts_max_us,
        label_resolution_received_ts_us=label.label_resolution_received_ts_us,
    )


def _build_report(
    run: BacktestRunV1,
    rows: list[BacktestPredictionRowV1],
    artifact: ToyLiveSpreadArtifact,
    expected_hashes: Mapping[str, str] | None,
) -> BacktestReportV1:
    included, excluded = _split_rows(rows)
    parity = _parity_gates(rows[0], expected_hashes)
    report = backtest_report_without_hash(
        report_id=f"{run.backtest_run_id}:report",
        backtest_run_id=run.backtest_run_id,
        subject_type=run.subject_type,
        subject_id=run.subject_id,
        artifact_id=artifact.manifest.artifact_id,
        baseline_id=None,
        source_type=run.source_type,
        evidence_grade=run.evidence_grade,
        generated_at="2026-04-17T00:00:00Z",
        row_count=len(rows),
        included_count=len(included),
        excluded_count=len(excluded),
        counts_by_event=_count(rows, "event_id"),
        counts_by_market=_count(rows, "market_key"),
        counts_by_side=_count(rows, "side_key"),
        counts_by_label=_count_label(rows),
        counts_by_exclusion_reason=_count_exclusion(rows),
        metrics=_fixture_metrics(included),
        calibration_bins=[],
        baselines=_fixture_baselines(),
        input_hashes=_input_hashes(run, rows, artifact),
        parity_gates=parity,
        status=_report_status(parity),
    )
    return model_with_hash(report, "canonical_hash")


def _split_rows(
    rows: list[BacktestPredictionRowV1],
) -> tuple[list[BacktestPredictionRowV1], list[BacktestPredictionRowV1]]:
    """Partition rows into included and excluded groups."""
    included = [row for row in rows if row.exclusion_reason is None]
    excluded = [row for row in rows if row.exclusion_reason is not None]
    return included, excluded


def _fixture_metrics(included: list[BacktestPredictionRowV1]) -> BacktestMetricsV1:
    """Return placeholder fixture metrics with deterministic coverage."""
    return BacktestMetricsV1(
        log_loss=None,
        brier_score=None,
        expected_calibration_error=None,
        coverage="1.000000000000" if included else "0.000000000000",
    )


def _fixture_baselines() -> BacktestBaselinesV1:
    """Return deterministic placeholder baseline report sections."""
    return BacktestBaselinesV1(
        market_implied=MarketImpliedBaselineReportV1(
            method="not_available_fixture",
            log_loss=None,
            brier_score=None,
            coverage="0.000000000000",
        ),
        no_change=NoChangeBaselineReportV1(
            method="not_applicable_fixture",
            metric=None,
        ),
        fair_odds_kelly=FairOddsKellyBaselineReportV1(
            method="fair_odds_kelly.v1",
            bet_count=0,
            abstain_count=0,
            counts_by_abstention_reason={},
            win_count=0,
            loss_count=0,
            push_count=0,
            flat_stake_roi=None,
            stake_weighted_roi=None,
            clv=None,
            clv_coverage="0.000000000000",
            max_drawdown=None,
        ),
    )


def _input_hashes(
    run: BacktestRunV1,
    rows: list[BacktestPredictionRowV1],
    artifact: ToyLiveSpreadArtifact,
) -> BacktestInputHashesV1:
    """Build report input hash references."""
    ledger_hash = canonical_sha256([row.model_dump(mode="python") for row in rows])
    return BacktestInputHashesV1(
        fixture_or_export_identity=run.fixture_or_export_identity,
        source_evidence_grade=run.evidence_grade,
        prediction_ledger_hash=ledger_hash,
        artifact_manifest_hash=artifact.manifest.canonical_hash,
        baseline_config_hash=None,
        source_config_hash=None,
    )


def _report_status(parity: BacktestParityGatesV1) -> str:
    """Return pass when every parity gate is true."""
    return (
        "pass"
        if all(value is True for value in parity.model_dump(mode="python").values())
        else "fail"
    )


def _count(rows: list[BacktestPredictionRowV1], field: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        key = str(getattr(row, field))
        counts[key] = counts.get(key, 0) + 1
    return counts


def _count_label(rows: list[BacktestPredictionRowV1]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        key = "null" if row.label_value is None else str(row.label_value).lower()
        counts[key] = counts.get(key, 0) + 1
    return counts


def _count_exclusion(rows: list[BacktestPredictionRowV1]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        if row.exclusion_reason is None:
            continue
        counts[row.exclusion_reason] = counts.get(row.exclusion_reason, 0) + 1
    return counts


def _parity_gates(
    row: BacktestPredictionRowV1,
    expected_hashes: Mapping[str, str] | None,
) -> BacktestParityGatesV1:
    if expected_hashes is None:
        return BacktestParityGatesV1(
            context_hash_match=False,
            feature_frame_hash_match=False,
            feature_matrix_hash_match=False,
            prediction_result_hash_match=False,
        )
    return BacktestParityGatesV1(
        context_hash_match=(
            row.streaming_context_hash == expected_hashes.get("streaming_context_hash")
        ),
        feature_frame_hash_match=(
            row.feature_frame_hash == expected_hashes.get("feature_frame_hash")
        ),
        feature_matrix_hash_match=(
            row.feature_matrix_hash == expected_hashes.get("feature_matrix_hash")
        ),
        prediction_result_hash_match=(
            row.prediction_result_hash == expected_hashes.get("prediction_result_hash")
        ),
    )
