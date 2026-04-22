"""Backtesting run, row, report, and baseline contracts."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, field_validator, model_validator

from prediction.core.contracts.common import (
    CanonicalScalar,
    HashValidatedModel,
    decimal_string_field,
    nullable_decimal_string_field,
    validate_decimal_string,
)

BacktestSourceType = Literal[
    "fixture",
    "engine_export",
    "snapshot_at_watermark",
    "timescale_projection",
]
BacktestEvidenceGrade = Literal[
    "golden_parity",
    "historical_exact",
    "historical_legacy_approx",
]
BacktestSubjectType = Literal["artifact", "baseline"]
BacktestParityGateValue = bool | Literal["not_applicable"]
HistoricalSchemaFamily = Literal["engine_v2", "legacy_bridge"]
HistoricalDbReadMode = Literal["read_only"]
HistoricalFairConsensusPolicy = Literal["all_non_exchange_non_synthetic_books"]
HistoricalClvPolicy = Literal["disabled", "future_fair_by_horizon"]
HistoricalTerminalLabelSource = Literal[
    "none",
    "manual",
    "nba-api",
    "timescale-play-events",
]

_ALLOWED_EVIDENCE_BY_SOURCE: dict[str, frozenset[str]] = {
    "fixture": frozenset({"golden_parity"}),
    "engine_export": frozenset({"historical_exact"}),
    "snapshot_at_watermark": frozenset({"historical_exact"}),
    "timescale_projection": frozenset(
        {"historical_exact", "historical_legacy_approx"}
    ),
}


class BacktestRunV1(HashValidatedModel):
    """Versioned metadata for one deterministic backtest run."""

    schema_version: Literal["backtest_run.v1"] = "backtest_run.v1"
    backtest_run_id: str
    subject_type: BacktestSubjectType = "artifact"
    subject_id: str
    artifact_id: str | None = None
    baseline_id: str | None = None
    fixture_or_export_identity: str
    source_type: BacktestSourceType
    evidence_grade: BacktestEvidenceGrade
    state_builder_version: str
    prediction_schedule: dict[str, CanonicalScalar]
    prediction_receive_watermarks: list[int]
    deterministic_seed: int
    started_at: str
    canonical_hash: str

    @model_validator(mode="after")
    def _validate_source_evidence(self) -> BacktestRunV1:
        """Require source type and evidence grade to make valid claims."""
        _validate_source_evidence_pair(self.source_type, self.evidence_grade)
        _validate_subject_identity(
            self.subject_type,
            self.subject_id,
            self.artifact_id,
            self.baseline_id,
        )
        return self


class HistoricalBacktestConfigV1(HashValidatedModel):
    """Configuration for a deterministic historical smoke or artifact backtest."""

    schema_version: Literal["historical_backtest_config.v1"] = (
        "historical_backtest_config.v1"
    )
    source_identity: str = "timescale_legacy_bridge"
    source_type: BacktestSourceType = "timescale_projection"
    evidence_grade: BacktestEvidenceGrade = "historical_legacy_approx"
    schema_family: HistoricalSchemaFamily = "legacy_bridge"
    sport_key: str = "NBA"
    market_type: str = "spread"
    market_period: str = "full"
    time_window_start: str | None = None
    time_window_end: str | None = None
    max_games: int = 50
    max_markets: int = 50
    max_snapshots: int = 500
    max_prediction_rows: int = 500
    max_decisions: int = 500
    prediction_schedule_policy: str = "all_distinct_tick_watermarks_per_market"
    watermark_policy: str = "legacy_tick_ts_as_receive_watermark"
    executable_book_filter: list[str] = Field(default_factory=list)
    fair_consensus_policy: HistoricalFairConsensusPolicy = (
        "all_non_exchange_non_synthetic_books"
    )
    clv_policy: HistoricalClvPolicy = "future_fair_by_horizon"
    clv_horizon_seconds: int = 3600
    clv_window_seconds: int = 3600
    require_terminal_label: bool = False
    terminal_label_source: HistoricalTerminalLabelSource = "none"
    db_read_mode: HistoricalDbReadMode = "read_only"
    allow_legacy_approx: bool = True
    canonical_hash: str

    @model_validator(mode="after")
    def _validate_historical_config(self) -> HistoricalBacktestConfigV1:
        """Reject historical configs that overstate source quality."""
        _validate_source_evidence_pair(self.source_type, self.evidence_grade)
        _validate_legacy_bridge_claims(self)
        _validate_historical_bounds(self)
        _validate_historical_clv_config(self)
        _validate_historical_label_config(self)
        return self


def _validate_legacy_bridge_claims(config: HistoricalBacktestConfigV1) -> None:
    """Reject legacy configs that claim exact source quality."""
    if config.allow_legacy_approx and config.evidence_grade != "historical_legacy_approx":
        raise ValueError("allow_legacy_approx requires historical_legacy_approx")
    if config.schema_family == "legacy_bridge" and (
        config.evidence_grade != "historical_legacy_approx"
        or not config.allow_legacy_approx
    ):
        raise ValueError("legacy bridge config must use historical_legacy_approx")


def _validate_historical_bounds(config: HistoricalBacktestConfigV1) -> None:
    """Require positive row, market, and game limits."""
    for field_name in (
        "max_games",
        "max_markets",
        "max_snapshots",
        "max_prediction_rows",
        "max_decisions",
    ):
        if getattr(config, field_name) < 1:
            raise ValueError(f"{field_name} must be at least 1")


def _validate_historical_clv_config(config: HistoricalBacktestConfigV1) -> None:
    """Reject impossible CLV horizon/window settings."""
    if config.clv_horizon_seconds < 0:
        raise ValueError("clv_horizon_seconds must be non-negative")
    if config.clv_window_seconds < 0:
        raise ValueError("clv_window_seconds must be non-negative")
    if (
        config.clv_policy == "future_fair_by_horizon"
        and config.clv_horizon_seconds == 0
    ):
        raise ValueError("future_fair_by_horizon requires positive clv_horizon_seconds")


def _validate_historical_label_config(config: HistoricalBacktestConfigV1) -> None:
    """Reject required terminal labels without a disclosed label source."""
    if config.require_terminal_label and config.terminal_label_source == "none":
        raise ValueError("require_terminal_label requires terminal_label_source")


class BacktestPredictionRowV1(HashValidatedModel):
    """One prediction ledger row emitted by a backtest replay."""

    backtest_run_id: str
    row_id: str
    event_id: str
    market_key: str
    side_key: str
    prediction_event_ts_us: int
    prediction_receive_watermark_us: int
    streaming_context_hash: str
    feature_schema_hash: str
    feature_frame_hash: str
    feature_matrix_hash: str
    prediction_result_hash: str
    probability_or_value: str | None = nullable_decimal_string_field(hash_scale=12)
    market_baseline_value: str | None = nullable_decimal_string_field(hash_scale=12)
    label_value: str | bool | None = None
    exclusion_reason: str | None = None
    feature_received_ts_max_us: int
    label_resolution_received_ts_us: int | None = None

    @field_validator("probability_or_value", "market_baseline_value")
    @classmethod
    def _validate_optional_decimal(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_decimal_string(value)

    @field_validator("label_value")
    @classmethod
    def _validate_label_decimal(cls, value: str | bool | None) -> str | bool | None:
        if isinstance(value, str):
            validate_decimal_string(value)
        return value

    @model_validator(mode="after")
    def _validate_receive_watermark(self) -> BacktestPredictionRowV1:
        """Reject feature or label data that violates prediction availability."""
        _validate_feature_receive_watermark(self)
        _validate_label_receive_watermark(self)
        _validate_included_label_resolution(self)
        return self


class CalibrationBinV1(HashValidatedModel):
    """One calibration bin in a backtest report."""

    bin_lower: str = decimal_string_field(hash_scale=12)
    bin_upper: str = decimal_string_field(hash_scale=12)
    count: int
    avg_prediction: str | None = nullable_decimal_string_field(hash_scale=12)
    empirical_rate: str | None = nullable_decimal_string_field(hash_scale=12)

    @field_validator("bin_lower", "bin_upper", "avg_prediction", "empirical_rate")
    @classmethod
    def _validate_decimal(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_decimal_string(value)


class BacktestMetricsV1(HashValidatedModel):
    """Probabilistic metrics included in a backtest report."""

    log_loss: str | None = nullable_decimal_string_field(hash_scale=12)
    brier_score: str | None = nullable_decimal_string_field(hash_scale=12)
    expected_calibration_error: str | None = nullable_decimal_string_field(
        hash_scale=12
    )
    coverage: str = decimal_string_field(hash_scale=12)

    @field_validator("*")
    @classmethod
    def _validate_decimal(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_decimal_string(value)


class MarketImpliedBaselineReportV1(HashValidatedModel):
    """Market-implied baseline metric summary."""

    method: str
    log_loss: str | None = nullable_decimal_string_field(hash_scale=12)
    brier_score: str | None = nullable_decimal_string_field(hash_scale=12)
    coverage: str = decimal_string_field(hash_scale=12)


class NoChangeBaselineReportV1(HashValidatedModel):
    """No-change baseline metric summary."""

    method: str
    metric: str | None = nullable_decimal_string_field(hash_scale=12)


class FairOddsKellyBaselineReportV1(HashValidatedModel):
    """Fair-odds Kelly benchmark summary."""

    method: str
    bet_count: int
    abstain_count: int
    counts_by_abstention_reason: dict[str, int]
    selected_book_counts: dict[str, int] = Field(default_factory=dict)
    win_count: int
    loss_count: int
    push_count: int
    avg_ev: str | None = nullable_decimal_string_field(hash_scale=12)
    avg_stake_fraction: str | None = nullable_decimal_string_field(hash_scale=12)
    flat_stake_roi: str | None = nullable_decimal_string_field(hash_scale=12)
    stake_weighted_roi: str | None = nullable_decimal_string_field(hash_scale=12)
    clv: str | None = nullable_decimal_string_field(hash_scale=12)
    clv_coverage: str = decimal_string_field(hash_scale=12)
    max_drawdown: str | None = nullable_decimal_string_field(hash_scale=12)

    @field_validator(
        "flat_stake_roi",
        "stake_weighted_roi",
        "clv",
        "clv_coverage",
        "max_drawdown",
        "avg_ev",
        "avg_stake_fraction",
    )
    @classmethod
    def _validate_report_decimal(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_decimal_string(value)


class BacktestBaselinesV1(HashValidatedModel):
    """All baseline sections emitted by a backtest report."""

    market_implied: MarketImpliedBaselineReportV1
    no_change: NoChangeBaselineReportV1
    fair_odds_kelly: FairOddsKellyBaselineReportV1


class BacktestInputHashesV1(HashValidatedModel):
    """Input hash references included in a backtest report."""

    fixture_or_export_identity: str
    source_evidence_grade: BacktestEvidenceGrade
    prediction_ledger_hash: str
    artifact_manifest_hash: str | None = None
    baseline_config_hash: str | None = None
    source_config_hash: str | None = None


class BacktestParityGatesV1(HashValidatedModel):
    """Replay/live parity gate booleans for a backtest report."""

    context_hash_match: BacktestParityGateValue
    feature_frame_hash_match: BacktestParityGateValue
    feature_matrix_hash_match: BacktestParityGateValue
    prediction_result_hash_match: BacktestParityGateValue


class BacktestReportV1(HashValidatedModel):
    """Versioned deterministic backtest report."""

    schema_version: Literal["backtest_report.v1"] = "backtest_report.v1"
    report_id: str
    backtest_run_id: str
    subject_type: BacktestSubjectType = "artifact"
    subject_id: str
    artifact_id: str | None = None
    baseline_id: str | None = None
    source_type: BacktestSourceType
    evidence_grade: BacktestEvidenceGrade
    generated_at: str
    row_count: int
    included_count: int
    excluded_count: int
    counts_by_event: dict[str, int]
    counts_by_market: dict[str, int]
    counts_by_side: dict[str, int]
    counts_by_label: dict[str, int]
    counts_by_exclusion_reason: dict[str, int]
    metrics: BacktestMetricsV1
    calibration_bins: list[CalibrationBinV1]
    baselines: BacktestBaselinesV1
    input_hashes: BacktestInputHashesV1
    parity_gates: BacktestParityGatesV1
    status: Literal["pass", "fail"]
    canonical_hash: str

    @model_validator(mode="after")
    def _validate_report_evidence(self) -> BacktestReportV1:
        """Require report evidence fields to agree with input hashes."""
        _validate_source_evidence_pair(self.source_type, self.evidence_grade)
        _validate_subject_identity(
            self.subject_type,
            self.subject_id,
            self.artifact_id,
            self.baseline_id,
        )
        _validate_subject_report_inputs(
            self.subject_type,
            self.input_hashes,
            self.parity_gates,
        )
        if self.input_hashes.source_evidence_grade != self.evidence_grade:
            raise ValueError("source evidence grade does not match report evidence grade")
        return self


class FairOddsKellyConfigV1(HashValidatedModel):
    """Configuration for the deterministic fair-odds Kelly baseline."""

    min_ev: str = decimal_string_field(
        default="0.020000000000",
        hash_scale=12,
    )
    min_n_eff: str = decimal_string_field(
        default="3.000000000000",
        hash_scale=12,
    )
    min_grade_score: str = decimal_string_field(
        default="0.700000000000",
        hash_scale=12,
    )
    min_raw_books: int = 2
    min_freshness_score: str | None = nullable_decimal_string_field(hash_scale=12)
    kelly_fraction: str = decimal_string_field(
        default="0.250000000000",
        hash_scale=12,
    )
    max_stake_fraction: str = decimal_string_field(
        default="0.020000000000",
        hash_scale=12,
    )

    @field_validator(
        "min_ev",
        "min_n_eff",
        "min_grade_score",
        "min_freshness_score",
        "kelly_fraction",
        "max_stake_fraction",
    )
    @classmethod
    def _validate_config_decimal(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_decimal_string(value)

    @model_validator(mode="after")
    def _validate_config_ranges(self) -> FairOddsKellyConfigV1:
        """Constrain Kelly risk config to non-negative bounded rates."""
        if self.min_raw_books < 1:
            raise ValueError("min_raw_books must be at least 1")
        _require_non_negative(self.min_ev, "min_ev")
        _require_non_negative(self.min_n_eff, "min_n_eff")
        _require_unit_interval(self.min_grade_score, "min_grade_score")
        _require_unit_interval(self.kelly_fraction, "kelly_fraction")
        _require_unit_interval(self.max_stake_fraction, "max_stake_fraction")
        if self.min_freshness_score is not None:
            _require_unit_interval(
                self.min_freshness_score,
                "min_freshness_score",
            )
        return self


class FairOddsKellyDecisionV1(HashValidatedModel):
    """Decision emitted by the deterministic fair-odds Kelly baseline."""

    schema_version: Literal["fair_odds_kelly_decision.v1"] = (
        "fair_odds_kelly_decision.v1"
    )
    decision: Literal["bet", "abstain"]
    side: str | None
    offered_decimal_odds: str | None = nullable_decimal_string_field(hash_scale=6)
    fair_probability: str | None = nullable_decimal_string_field(hash_scale=12)
    ev: str | None = nullable_decimal_string_field(hash_scale=12)
    full_kelly_fraction: str | None = nullable_decimal_string_field(hash_scale=12)
    stake_fraction: str = decimal_string_field(hash_scale=12)
    abstention_reason: str | None
    snapshot_hash: str
    prediction_receive_watermark_us: int
    label_value: str | bool | None = None
    label_source: str | None = None
    label_source_event_id: str | None = None
    label_source_game_id: str | None = None
    final_score_home: int | None = None
    final_score_away: int | None = None
    settlement_hash: str | None = None
    pnl_flat_stake: str | None = nullable_decimal_string_field(hash_scale=12)
    pnl_stake_weighted: str | None = nullable_decimal_string_field(hash_scale=12)
    closing_decimal_odds: str | None = nullable_decimal_string_field(hash_scale=6)
    clv: str | None = nullable_decimal_string_field(hash_scale=12)

    @field_validator(
        "offered_decimal_odds",
        "fair_probability",
        "ev",
        "full_kelly_fraction",
        "stake_fraction",
        "pnl_flat_stake",
        "pnl_stake_weighted",
        "closing_decimal_odds",
        "clv",
    )
    @classmethod
    def _validate_decision_decimal(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_decimal_string(value)

    @field_validator("label_value")
    @classmethod
    def _validate_label_decimal(cls, value: str | bool | None) -> str | bool | None:
        if isinstance(value, str):
            validate_decimal_string(value)
        return value


class FairOddsKellySmokeRowV1(HashValidatedModel):
    """One baseline-only fair-odds Kelly smoke ledger row."""

    schema_version: Literal["fair_odds_kelly_smoke_row.v1"] = (
        "fair_odds_kelly_smoke_row.v1"
    )
    backtest_run_id: str
    row_id: str
    event_id: str
    market_key: str
    side_key: str
    selected_book_id: str | None = None
    selected_book_name: str | None = None
    prediction_event_ts_us: int
    prediction_receive_watermark_us: int
    snapshot_hash: str
    market_state_hash: str
    decision_hash: str | None = None
    decision: FairOddsKellyDecisionV1 | None = None
    closing_snapshot_hash: str | None = None
    exclusion_reason: str | None = None
    quality_warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_smoke_row(self) -> FairOddsKellySmokeRowV1:
        """Require baseline decision identity to match its ledger row."""
        if self.decision is None:
            if self.decision_hash is not None:
                raise ValueError("decision_hash requires a decision")
            if self.exclusion_reason is None:
                raise ValueError("excluded smoke rows require exclusion_reason")
            return self
        if self.decision_hash is None:
            raise ValueError("decision rows require decision_hash")
        if self.decision.snapshot_hash != self.snapshot_hash:
            raise ValueError("decision snapshot hash does not match row")
        if (
            self.decision.prediction_receive_watermark_us
            != self.prediction_receive_watermark_us
        ):
            raise ValueError("decision watermark does not match row")
        if self.decision.side != self.side_key:
            raise ValueError("decision side does not match row")
        return self


def backtest_run_without_hash(**kwargs: object) -> BacktestRunV1:
    """Build a backtest run with a placeholder canonical hash."""
    return BacktestRunV1.model_validate({**kwargs, "canonical_hash": "0" * 64})


def historical_backtest_config_without_hash(
    **kwargs: object,
) -> HistoricalBacktestConfigV1:
    """Build a historical config with a placeholder canonical hash."""
    return HistoricalBacktestConfigV1.model_validate(
        {**kwargs, "canonical_hash": "0" * 64}
    )


def backtest_report_without_hash(**kwargs: object) -> BacktestReportV1:
    """Build a backtest report with a placeholder canonical hash."""
    return BacktestReportV1.model_validate({**kwargs, "canonical_hash": "0" * 64})


def _validate_source_evidence_pair(
    source_type: BacktestSourceType,
    evidence_grade: BacktestEvidenceGrade,
) -> None:
    """Reject source/evidence combinations that overstate replay quality."""
    allowed = _ALLOWED_EVIDENCE_BY_SOURCE[source_type]
    if evidence_grade not in allowed:
        raise ValueError(
            f"evidence grade {evidence_grade!r} is invalid for source "
            f"{source_type!r}"
        )


def _validate_subject_identity(
    subject_type: BacktestSubjectType,
    subject_id: str,
    artifact_id: str | None,
    baseline_id: str | None,
) -> None:
    """Require artifact and baseline subjects to name exactly one owner."""
    if subject_type == "artifact":
        if artifact_id is None or baseline_id is not None:
            raise ValueError("artifact subject requires artifact_id only")
        if subject_id != artifact_id:
            raise ValueError("artifact subject_id must equal artifact_id")
        return
    if baseline_id is None or artifact_id is not None:
        raise ValueError("baseline subject requires baseline_id only")
    if subject_id != baseline_id:
        raise ValueError("baseline subject_id must equal baseline_id")


def _validate_subject_report_inputs(
    subject_type: BacktestSubjectType,
    input_hashes: BacktestInputHashesV1,
    parity_gates: BacktestParityGatesV1,
) -> None:
    """Require report hashes and parity gates to match the subject kind."""
    parity_values = parity_gates.model_dump(mode="python").values()
    if subject_type == "artifact":
        if input_hashes.artifact_manifest_hash is None:
            raise ValueError("artifact reports require artifact_manifest_hash")
        if any(value == "not_applicable" for value in parity_values):
            raise ValueError("artifact parity gates cannot be not_applicable")
        return
    if input_hashes.artifact_manifest_hash is not None:
        raise ValueError("baseline reports cannot include artifact_manifest_hash")
    if input_hashes.baseline_config_hash is None:
        raise ValueError("baseline reports require baseline_config_hash")
    if any(value != "not_applicable" for value in parity_values):
        raise ValueError("baseline parity gates must be not_applicable")


def _validate_feature_receive_watermark(row: BacktestPredictionRowV1) -> None:
    """Reject feature data received after the prediction watermark."""
    if row.feature_received_ts_max_us > row.prediction_receive_watermark_us:
        raise ValueError("feature receive timestamp exceeds prediction watermark")


def _validate_label_receive_watermark(row: BacktestPredictionRowV1) -> None:
    """Reject labels resolved at or before prediction time."""
    if row.label_resolution_received_ts_us is None:
        return
    if row.label_resolution_received_ts_us <= row.prediction_receive_watermark_us:
        raise ValueError("label resolution timestamp must follow prediction watermark")


def _validate_included_label_resolution(row: BacktestPredictionRowV1) -> None:
    """Require resolution timestamps for included labeled rows."""
    if row.label_value is None or row.exclusion_reason is not None:
        return
    if row.label_resolution_received_ts_us is None:
        raise ValueError("included labeled row requires label resolution timestamp")


def _require_non_negative(value: str, field_name: str) -> None:
    """Reject negative decimal configuration values."""
    if Decimal(value) < Decimal("0"):
        raise ValueError(f"{field_name} must be non-negative")


def _require_unit_interval(value: str, field_name: str) -> None:
    """Reject decimal configuration rates outside the closed unit interval."""
    decimal_value = Decimal(value)
    if decimal_value < Decimal("0") or decimal_value > Decimal("1"):
        raise ValueError(f"{field_name} must be between 0 and 1")
