"""Tests for Timescale fair-odds Kelly smoke backtesting."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from typing import cast

import pytest
from pydantic import ValidationError

from prediction.backtesting.baselines.fair_odds_smoke import (
    FairOddsKellySmokeEvaluator,
)
from prediction.backtesting.cli import timescale_fair_odds_smoke as smoke_cli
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
    historical_backtest_config_without_hash,
)
from prediction.backtesting.replay.historical import (
    HistoricalSmokeEvaluationResult,
    run_historical_smoke_backtest,
)
from prediction.core.contracts.context import BookQuoteV1, MarketStateV1
from prediction.core.hashing.canonical import canonical_sha256, model_with_hash
from prediction.pipeline.adapters.envelopes import SnapshotAtWatermarkV1
from prediction.pipeline.adapters.timescale import (
    _CURRENT_TICKS_EPOCH_SQL,
    _CURRENT_TICKS_TS_SQL,
    _LEGACY_TICKS_EPOCH_SQL,
    _LEGACY_TICKS_TS_SQL,
    LegacyBookRow,
    LegacyMarketMetaRow,
    LegacyOddsSnapshotBuilder,
    LegacyOddsTickRow,
    ProjectedMarketSnapshot,
    TimescaleAdapterError,
    TimescaleLegacyOddsSnapshotSource,
    TimescaleLegacySchemaV1,
    TimescaleReadOnlyError,
    assert_read_only_sql,
    begin_verified_read_only,
    detect_legacy_schema,
)
from prediction.pipeline.adapters.timescale import (
    _tick as _legacy_tick_from_row,
)
from prediction.pipeline.labels.full_game import (
    FullGameResult,
    StaticFullGameLabelResolver,
)


def test_historical_backtest_config_defaults_to_legacy_smoke() -> None:
    """Historical config defaults to the legacy Timescale smoke contract."""
    config = _historical_config()

    assert config.source_type == "timescale_projection"
    assert config.evidence_grade == "historical_legacy_approx"
    assert config.schema_family == "legacy_bridge"
    assert config.prediction_schedule_policy == "all_distinct_tick_watermarks_per_market"
    assert config.allow_legacy_approx is True
    assert config.db_read_mode == "read_only"
    assert config.canonical_hash == (
        "67bb30807b558739b00011348c74d68294e97107336a195510f1002b2e0b4b75"
    )
    assert _historical_config(market_type="total").canonical_hash == (
        "6ae453acd786381f01ba175834a7feab6916c55aa8fad30b25c74db1b34d0084"
    )


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        pytest.param(
            {"evidence_grade": "historical_exact"},
            "allow_legacy_approx",
            id="legacy_exact",
        ),
        pytest.param(
            {"allow_legacy_approx": False},
            "legacy bridge",
            id="legacy_without_approx",
        ),
        pytest.param(
            {"max_snapshots": 0},
            "max_snapshots",
            id="zero_snapshots",
        ),
        pytest.param(
            {"clv_horizon_seconds": 0},
            "positive clv_horizon",
            id="zero_clv_horizon",
        ),
        pytest.param(
            {"require_terminal_label": True},
            "terminal_label_source",
            id="required_label_without_source",
        ),
    ],
)
def test_historical_backtest_config_rejects_invalid_smoke_claims(
    overrides: dict[str, object],
    expected: str,
) -> None:
    """Historical smoke config fails closed on invalid source claims."""
    with pytest.raises(ValidationError, match=expected):
        historical_backtest_config_without_hash(**overrides)


def test_subject_aware_report_accepts_baseline_without_artifact_hashes() -> None:
    """Baseline reports use baseline hashes and not-applicable parity gates."""
    report = model_with_hash(
        BacktestReportV1(
            report_id="r",
            backtest_run_id="run",
            subject_type="baseline",
            subject_id="fair_odds_kelly.v1",
            artifact_id=None,
            baseline_id="fair_odds_kelly.v1",
            source_type="timescale_projection",
            evidence_grade="historical_legacy_approx",
            generated_at="2026-04-17T00:00:00Z",
            row_count=0,
            included_count=0,
            excluded_count=0,
            counts_by_event={},
            counts_by_market={},
            counts_by_side={},
            counts_by_label={},
            counts_by_exclusion_reason={},
            metrics=BacktestMetricsV1(
                log_loss=None,
                brier_score=None,
                expected_calibration_error=None,
                coverage="0.000000000000",
            ),
            calibration_bins=[],
            baselines=_empty_baselines(),
            input_hashes=BacktestInputHashesV1(
                fixture_or_export_identity="timescale",
                source_evidence_grade="historical_legacy_approx",
                prediction_ledger_hash="a" * 64,
                artifact_manifest_hash=None,
                baseline_config_hash="b" * 64,
                source_config_hash="c" * 64,
            ),
            parity_gates=BacktestParityGatesV1(
                context_hash_match="not_applicable",
                feature_frame_hash_match="not_applicable",
                feature_matrix_hash_match="not_applicable",
                prediction_result_hash_match="not_applicable",
            ),
            status="pass",
            canonical_hash="0" * 64,
        ),
        "canonical_hash",
    )

    assert report.subject_type == "baseline"
    assert report.artifact_id is None
    assert report.input_hashes.artifact_manifest_hash is None
    assert report.parity_gates.context_hash_match == "not_applicable"


def test_subject_aware_report_rejects_ambiguous_baseline_identity() -> None:
    """Baseline subjects cannot carry artifact identity or artifact hashes."""
    payload = _baseline_report_payload()
    payload["artifact_id"] = "artifact"

    with pytest.raises(ValidationError, match="baseline subject"):
        BacktestReportV1.model_validate(payload)

    payload = _baseline_report_payload()
    input_hashes = cast(dict[str, object], payload["input_hashes"])
    input_hashes["artifact_manifest_hash"] = "d" * 64

    with pytest.raises(ValidationError, match="baseline reports"):
        BacktestReportV1.model_validate(payload)


def test_legacy_schema_detection_accepts_supported_shapes() -> None:
    """The adapter accepts only the two documented legacy bridge shapes."""
    current = detect_legacy_schema(
        {
            "odds_ticks": {"ts": "timestamp with time zone", "outcome_id": "smallint"},
            "market_meta": {"outcomes": "jsonb"},
            "book_registry": {
                "id": "integer",
                "is_exchange": "boolean",
                "is_synthetic": "boolean",
            },
        }
    )
    legacy = detect_legacy_schema(
        {
            "odds_ticks": {"ts": "double precision", "side": "integer"},
            "market_meta": {"label_0": "text", "label_1": "text"},
            "book_registry": {"id": "integer"},
        }
    )

    assert current.shape == "current_outcome_json"
    assert current.timestamp_kind == "timestamptz"
    assert current.book_registry_has_flags is True
    assert legacy.shape == "legacy_side_labels"
    assert legacy.timestamp_kind == "epoch_seconds"
    assert legacy.book_registry_has_flags is False


def test_legacy_schema_detection_rejects_hybrid_shape() -> None:
    """Hybrid legacy schemas are rejected instead of guessed."""
    with pytest.raises(TimescaleAdapterError, match="unsupported"):
        detect_legacy_schema(
            {
                "odds_ticks": {
                    "ts": "timestamp with time zone",
                    "outcome_id": "smallint",
                    "side": "smallint",
                },
                "market_meta": {"outcomes": "jsonb", "label_0": "text"},
                "book_registry": {"id": "integer"},
            }
        )


def test_legacy_tick_timestamp_conversion_is_deterministic() -> None:
    """DB tick projection maps epoch and timestamptz values to microseconds."""
    epoch_tick = _legacy_tick_from_row(
        {
            "market_key": "game:spread",
            "book_id": 1,
            "outcome_index": 0,
            "odds": "2.1",
            "ts": "1700000000.123456",
            "meta": None,
        },
        "epoch_seconds",
    )
    timestamp_tick = _legacy_tick_from_row(
        {
            "market_key": "game:spread",
            "book_id": 1,
            "outcome_index": 0,
            "odds": "2.1",
            "ts": datetime(2026, 4, 17, 12, 0, 1, 234567, tzinfo=timezone.utc),
            "meta": None,
        },
        "timestamptz",
    )

    assert epoch_tick.ts_us == 1_700_000_000_123_456
    assert timestamp_tick.ts_us == 1_776_427_201_234_567
    assert epoch_tick.decimal_odds == "2.100000"


def test_tick_sql_limits_distinct_watermarks_before_rows() -> None:
    """Timescale reads cannot split same-timestamp batches with a row limit."""
    for sql in (
        _CURRENT_TICKS_TS_SQL,
        _LEGACY_TICKS_TS_SQL,
        _CURRENT_TICKS_EPOCH_SQL,
        _LEGACY_TICKS_EPOCH_SQL,
    ):
        assert "WITH distinct_watermarks AS" in sql
        assert "SELECT DISTINCT market_key, ts" in sql
        assert "PARTITION BY market_key ORDER BY ts" in sql
        assert "JOIN selected_watermarks" in sql
        assert "watermark_rank <= $4" in sql


@pytest.mark.asyncio
async def test_read_only_guard_verifies_transaction_mode() -> None:
    """The adapter starts and verifies a read-only transaction before reads."""
    conn = _FakeReadOnlyConnection(readonly_value="on")

    await begin_verified_read_only(conn)

    assert conn.executed == ["BEGIN READ ONLY"]
    assert conn.fetchvals == ["SELECT current_setting('transaction_read_only')"]


@pytest.mark.asyncio
async def test_read_only_guard_rejects_non_readonly_transaction() -> None:
    """The adapter fails if the database does not enter read-only mode."""
    conn = _FakeReadOnlyConnection(readonly_value="off")

    with pytest.raises(TimescaleReadOnlyError, match="transaction_read_only"):
        await begin_verified_read_only(conn)


@pytest.mark.asyncio
async def test_timescale_source_uses_read_only_lifecycle(monkeypatch) -> None:
    """The concrete source begins read-only, commits success, and closes."""
    conn = _FakeTimescaleConnection()
    monkeypatch.setattr(
        "prediction.pipeline.adapters.timescale.import_module",
        lambda _: _FakeAsyncpgModule(conn),
    )

    snapshots = await TimescaleLegacyOddsSnapshotSource(
        "postgresql+asyncpg://readonly@example/db"
    ).load_snapshots(_historical_config())

    assert conn.executed == ["BEGIN READ ONLY", "COMMIT"]
    assert conn.closed is True
    assert len(snapshots) == 1


@pytest.mark.asyncio
async def test_timescale_source_rolls_back_and_closes_on_read_error(monkeypatch) -> None:
    """The concrete source rolls back failures inside the read-only transaction."""
    conn = _FakeTimescaleConnection(fail_on_table="market_meta")
    monkeypatch.setattr(
        "prediction.pipeline.adapters.timescale.import_module",
        lambda _: _FakeAsyncpgModule(conn),
    )

    with pytest.raises(RuntimeError, match="forced read failure"):
        await TimescaleLegacyOddsSnapshotSource("postgresql://readonly@example/db").load_snapshots(
            _historical_config()
        )

    assert conn.executed == ["BEGIN READ ONLY", "ROLLBACK"]
    assert conn.closed is True


def test_sql_guard_rejects_write_or_ddl_statements() -> None:
    """Static SQL guard blocks writes even before reaching Timescale."""
    assert_read_only_sql("SELECT * FROM odds_ticks")
    with pytest.raises(TimescaleReadOnlyError, match="write or DDL"):
        assert_read_only_sql("SELECT 1; DROP TABLE odds_ticks")
    with pytest.raises(TimescaleReadOnlyError, match="only read-only"):
        assert_read_only_sql("DELETE FROM odds_ticks")


def test_legacy_builder_emits_legacy_approx_snapshots_and_envelopes() -> None:
    """Legacy ticks map one timestamp to event and receive time."""
    snapshots = _legacy_snapshots()

    assert len(snapshots) == 1
    snapshot = snapshots[-1]
    assert snapshot.evidence_grade == "historical_legacy_approx"
    assert snapshot.ordering_quality == "legacy_approx"
    assert snapshot.snapshot.max_received_ts_us == snapshot.prediction_receive_watermark_us
    assert all(envelope.ordering_quality == "legacy_approx" for envelope in snapshot.envelopes)
    assert all(
        envelope.event_ts_us == envelope.received_ts_us
        for envelope in snapshot.envelopes
    )
    assert snapshot.market_state.n_complete == 3
    assert snapshot.market_state.fair_odds_available is True


def test_builder_excludes_synthetic_and_exchange_books_from_consensus() -> None:
    """Synthetic fair rows and exchanges do not inflate n_complete."""
    snapshots = _legacy_snapshots()

    assert len(snapshots) == 1
    snapshot = snapshots[-1]
    assert snapshot.market_state.n_complete == 3
    assert "fair" in {quote.book_id for quote in snapshot.offered_quotes}
    assert "kalshi" in {quote.book_id for quote in snapshot.offered_quotes}
    assert snapshot.synthetic_book_ids == ("fair",)


def test_builder_computes_all_book_consensus_before_executable_filter() -> None:
    """Fair consensus uses all real books while execution is book-filtered."""
    config = _historical_config()
    run, rows, _ = run_historical_smoke_backtest(
        config=config,
        snapshots=_legacy_snapshots(),
        evaluator=FairOddsKellySmokeEvaluator(),
    )
    home = _row(rows, "home", 1_000_000)
    decision = home.decision
    if decision is None:
        raise AssertionError("expected builder-backed home decision")

    assert run.subject_type == "baseline"
    assert home.selected_book_name == "draftkings"
    assert decision.decision == "bet"
    assert decision.fair_probability == "0.486334064423"
    assert decision.offered_decimal_odds == "2.100000"
    assert decision.ev == "0.021301535288"


def test_builder_returns_no_snapshot_when_fair_odds_unavailable() -> None:
    """At least two real complete sportsbook pairs are required for fair odds."""
    schema = TimescaleLegacySchemaV1(
        shape="legacy_side_labels",
        timestamp_kind="epoch_seconds",
        book_registry_has_flags=True,
    )
    builder = LegacyOddsSnapshotBuilder(schema)
    snapshots = builder.build_snapshots(
        config=_historical_config(),
        books=[
            LegacyBookRow(1, "DraftKings", is_exchange=False, is_synthetic=False),
            LegacyBookRow(0, "fair", is_exchange=False, is_synthetic=True),
        ],
        markets=[_market()],
        ticks=[
            LegacyOddsTickRow("game:spread", 1, 0, "2.100000", 1_000_000),
            LegacyOddsTickRow("game:spread", 1, 1, "1.650000", 1_000_000),
            LegacyOddsTickRow("game:spread", 0, 0, "2.000000", 1_000_000),
            LegacyOddsTickRow("game:spread", 0, 1, "2.000000", 1_000_000),
        ],
    )

    assert snapshots == []


def test_legacy_builder_records_invalid_tick_rejections_without_aborting() -> None:
    """Invalid source odds are rejected without failing the whole smoke run."""
    schema = TimescaleLegacySchemaV1(
        shape="legacy_side_labels",
        timestamp_kind="epoch_seconds",
        book_registry_has_flags=True,
    )
    snapshots = LegacyOddsSnapshotBuilder(schema).build_snapshots(
        config=_historical_config(),
        books=[
            LegacyBookRow(1, "DraftKings", is_exchange=False, is_synthetic=False),
            LegacyBookRow(2, "FanDuel", is_exchange=False, is_synthetic=False),
        ],
        markets=[_market()],
        ticks=[
            LegacyOddsTickRow("game:spread", 1, 0, "1.000000", 900_000),
            LegacyOddsTickRow("game:spread", 1, 0, "NaN", 910_000),
            LegacyOddsTickRow("game:spread", 1, 0, "not-a-number", 920_000),
            LegacyOddsTickRow("game:spread", 1, 0, "2.100000", 1_000_000),
            LegacyOddsTickRow("game:spread", 1, 1, "1.650000", 1_000_000),
            LegacyOddsTickRow("game:spread", 2, 0, "2.080000", 1_000_000),
            LegacyOddsTickRow("game:spread", 2, 1, "1.750000", 1_000_000),
        ],
    )

    assert len(snapshots) == 1
    assert snapshots[-1].rejected_counts == {"invalid_odds": 3}
    assert {quote.decimal_odds for quote in snapshots[-1].offered_quotes} == {
        "1.650000",
        "1.750000",
        "2.080000",
        "2.100000",
    }


def test_fair_odds_smoke_uses_book_filter_and_all_book_consensus() -> None:
    """Executable filter picks DK/FD while fair odds still use all books."""
    run, rows, report = _run_smoke()
    home = _row(rows, "home", 1_000_000)
    decision = home.decision
    if decision is None:
        raise AssertionError("expected home bet decision")

    assert run.subject_type == "baseline"
    assert run.baseline_id == "fair_odds_kelly.v1"
    assert home.selected_book_name == "draftkings"
    assert decision.decision == "bet"
    assert decision.offered_decimal_odds == "2.100000"
    assert decision.fair_probability == "0.550000000000"
    assert decision.ev == "0.155000000000"
    assert decision.clv == "0.076923076923"
    assert decision.closing_decimal_odds == "1.950000"
    assert report.baselines.fair_odds_kelly.selected_book_counts == {
        "draftkings": 2,
        "fanduel": 2,
    }
    assert report.baselines.fair_odds_kelly.clv_coverage == "0.500000000000"
    assert report.evidence_grade == "historical_legacy_approx"
    assert report.status == "pass"


def test_fair_odds_smoke_excludes_synthetic_and_exchange_executable_quotes() -> None:
    """Synthetic and exchange quotes are never executable, even unfiltered."""
    config = _historical_config(executable_book_filter=[])
    snapshot = _manual_snapshot(
        1_000_000,
        quotes=[
            _quote("consensus", "home", "5.000000", 1_000_000),
            _quote("kalshi", "home", "4.000000", 1_000_000, is_exchange=True),
            _quote("draftkings", "home", "2.100000", 1_000_000),
            _quote("draftkings", "away", "1.650000", 1_000_000),
        ],
        synthetic_book_ids=("consensus",),
    )
    _, rows, _ = run_historical_smoke_backtest(
        config=config,
        snapshots=[snapshot],
        evaluator=FairOddsKellySmokeEvaluator(),
    )

    assert _row(rows, "home", 1_000_000).selected_book_name == "draftkings"


def test_fair_odds_smoke_retains_abstentions_as_included_rows() -> None:
    """Evaluator abstentions are included rows and aggregate by reason."""
    _, rows, report = run_historical_smoke_backtest(
        config=_historical_config(),
        snapshots=[_manual_snapshot(1_000_000)],
        evaluator=FairOddsKellySmokeEvaluator(),
    )
    away = _row(rows, "away", 1_000_000)
    decision = away.decision
    if decision is None:
        raise AssertionError("expected away abstention decision")

    assert decision.decision == "abstain"
    assert decision.abstention_reason == "low_ev"
    assert report.included_count == 2
    assert report.excluded_count == 0
    assert report.baselines.fair_odds_kelly.bet_count == 1
    assert report.baselines.fair_odds_kelly.abstain_count == 1
    assert report.baselines.fair_odds_kelly.counts_by_abstention_reason == {
        "low_ev": 1
    }


def test_fair_odds_smoke_attaches_labels_and_settled_roi() -> None:
    """Terminal labels populate decision P&L and baseline ROI metrics."""
    resolver = StaticFullGameLabelResolver(
        {
            "game": FullGameResult(
                event_id="game",
                home_team="Knicks",
                away_team="Nets",
                final_home_score=102,
                final_away_score=96,
            )
        }
    )
    _, rows, report = run_historical_smoke_backtest(
        config=_historical_config(terminal_label_source="manual"),
        snapshots=[_manual_snapshot(1_000_000)],
        evaluator=FairOddsKellySmokeEvaluator(label_resolver=resolver),
    )
    home = _row(rows, "home", 1_000_000)
    decision = home.decision
    if decision is None:
        raise AssertionError("expected settled home bet")

    assert decision.label_value is True
    assert decision.label_source == "manual"
    assert decision.final_score_home == 102
    assert decision.final_score_away == 96
    assert decision.settlement_hash == (
        "1489a84989717defb8b7fd3c0cbca326f3caa0233d0f21cf95459fb065eb773d"
    )
    assert decision.pnl_flat_stake == "1.100000000000"
    assert decision.pnl_stake_weighted == "0.022000000000"
    assert report.counts_by_label == {"true": 1, "false": 1}
    assert report.baselines.fair_odds_kelly.win_count == 1
    assert report.baselines.fair_odds_kelly.loss_count == 0
    assert report.baselines.fair_odds_kelly.push_count == 0
    assert report.baselines.fair_odds_kelly.flat_stake_roi == "1.100000000000"
    assert report.baselines.fair_odds_kelly.stake_weighted_roi == "1.100000000000"
    assert report.baselines.fair_odds_kelly.max_drawdown == "0.000000000000"


def test_fair_odds_smoke_counts_settled_pushes() -> None:
    """Push labels settle with zero P&L and explicit push counts."""
    resolver = StaticFullGameLabelResolver(
        {
            "game": FullGameResult(
                event_id="game",
                home_team="Knicks",
                away_team="Nets",
                final_home_score=102,
                final_away_score=96,
            )
        }
    )
    _, rows, report = run_historical_smoke_backtest(
        config=_historical_config(terminal_label_source="manual"),
        snapshots=[_manual_snapshot(1_000_000, line="-6.000000")],
        evaluator=FairOddsKellySmokeEvaluator(label_resolver=resolver),
    )
    home = _row(rows, "home", 1_000_000)
    decision = home.decision
    if decision is None:
        raise AssertionError("expected settled home push")

    assert decision.label_value is None
    assert decision.pnl_flat_stake == "0.000000000000"
    assert decision.pnl_stake_weighted == "0.000000000000"
    assert report.baselines.fair_odds_kelly.push_count == 1
    assert report.baselines.fair_odds_kelly.flat_stake_roi == "0.000000000000"


def test_fair_odds_smoke_settles_loss_roi_and_drawdown() -> None:
    """Mixed settled bets compute loss P&L, ROI denominators, and drawdown."""
    resolver = StaticFullGameLabelResolver(
        {
            "loss": FullGameResult(
                event_id="loss",
                home_team="Knicks",
                away_team="Nets",
                final_home_score=100,
                final_away_score=96,
            ),
            "win": FullGameResult(
                event_id="win",
                home_team="Knicks",
                away_team="Nets",
                final_home_score=102,
                final_away_score=96,
            ),
        }
    )
    _, rows, report = run_historical_smoke_backtest(
        config=_historical_config(terminal_label_source="manual"),
        snapshots=[
            _manual_snapshot(1_000_000, event_id="loss"),
            _manual_snapshot(2_000_000, event_id="win"),
        ],
        evaluator=FairOddsKellySmokeEvaluator(label_resolver=resolver),
    )
    losing_home = _row(rows, "home", 1_000_000)
    winning_home = _row(rows, "home", 2_000_000)
    if losing_home.decision is None or winning_home.decision is None:
        raise AssertionError("expected settled home bets")

    assert losing_home.decision.label_value is False
    assert losing_home.decision.pnl_flat_stake == "-1.000000000000"
    assert losing_home.decision.pnl_stake_weighted == "-0.020000000000"
    assert winning_home.decision.label_value is True
    assert winning_home.decision.pnl_flat_stake == "1.100000000000"
    assert winning_home.decision.pnl_stake_weighted == "0.022000000000"
    assert report.baselines.fair_odds_kelly.win_count == 1
    assert report.baselines.fair_odds_kelly.loss_count == 1
    assert report.baselines.fair_odds_kelly.flat_stake_roi == "0.050000000000"
    assert report.baselines.fair_odds_kelly.stake_weighted_roi == "0.050000000000"
    assert report.baselines.fair_odds_kelly.max_drawdown == "1.000000000000"


def test_fair_odds_smoke_requires_disclosed_label_source() -> None:
    """A resolver cannot affect hashed rows without source disclosure."""
    resolver = StaticFullGameLabelResolver(
        {
            "game": FullGameResult(
                event_id="game",
                home_team="Knicks",
                away_team="Nets",
                final_home_score=102,
                final_away_score=96,
            )
        }
    )

    with pytest.raises(ValueError, match="terminal labels require"):
        run_historical_smoke_backtest(
            config=_historical_config(),
            snapshots=[_manual_snapshot(1_000_000)],
            evaluator=FairOddsKellySmokeEvaluator(label_resolver=resolver),
        )


def test_fair_odds_smoke_requires_resolver_when_labels_are_required() -> None:
    """A required terminal-label config fails closed without a resolver."""
    with pytest.raises(ValueError, match="requires a label resolver"):
        run_historical_smoke_backtest(
            config=_historical_config(
                require_terminal_label=True,
                terminal_label_source="manual",
            ),
            snapshots=[_manual_snapshot(1_000_000)],
            evaluator=FairOddsKellySmokeEvaluator(),
        )


def test_fair_odds_smoke_excludes_unsettled_rows_when_labels_required() -> None:
    """Required terminal labels turn unresolved rows into explicit exclusions."""
    _, rows, report = run_historical_smoke_backtest(
        config=_historical_config(
            require_terminal_label=True,
            terminal_label_source="manual",
        ),
        snapshots=[_manual_snapshot(1_000_000)],
        evaluator=FairOddsKellySmokeEvaluator(
            label_resolver=StaticFullGameLabelResolver({})
        ),
    )

    assert {row.exclusion_reason for row in rows} == {"missing_terminal_label"}
    assert report.included_count == 0
    assert report.excluded_count == 2


def test_fair_odds_smoke_excludes_when_filtered_books_absent() -> None:
    """Missing executable filtered books produce explicit exclusions."""
    config = _historical_config(executable_book_filter=["BetMGM"])
    snapshots = [_manual_snapshot(1_000_000), _manual_snapshot(61_000_000)]
    run, rows, report = run_historical_smoke_backtest(
        config=config,
        snapshots=snapshots,
        evaluator=FairOddsKellySmokeEvaluator(),
    )

    assert run.subject_type == "baseline"
    assert {row.exclusion_reason for row in rows} == {"no_executable_quote"}
    assert report.excluded_count == len(rows)


def test_fair_odds_smoke_respects_max_prediction_rows() -> None:
    """The documented prediction-row cap bounds baseline smoke rows."""
    config = _historical_config(max_decisions=20, max_prediction_rows=1)
    _, rows, report = run_historical_smoke_backtest(
        config=config,
        snapshots=[_manual_snapshot(1_000_000), _manual_snapshot(61_000_000)],
        evaluator=FairOddsKellySmokeEvaluator(),
    )

    assert len(rows) == 1
    assert report.row_count == 1
    assert rows[0].side_key == "home"


@pytest.mark.asyncio
async def test_timescale_smoke_cli_runs_without_label_source(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path,
) -> None:
    """CLI summary is compact and does not leak the configured DSN."""
    captured_configs: list[HistoricalBacktestConfigV1] = []
    _patch_cli_source(monkeypatch, captured_configs)
    output_path = tmp_path / "smoke.json"
    args = smoke_cli._parser().parse_args(
        [
            "--market-type",
            "spread",
            "--max-decisions",
            "2",
            "--output-json",
            str(output_path),
        ]
    )

    exit_code = await smoke_cli._async_main(args)
    stdout = capsys.readouterr().out.strip()
    summary = json.loads(stdout)

    assert exit_code == 0
    assert captured_configs[-1].terminal_label_source == "none"
    assert "secret" not in stdout
    assert output_path.read_text(encoding="utf-8").strip() == stdout
    assert summary["label_source"] == "none"
    assert summary["label_counts"] == {"null": 2}
    assert summary["fair_odds_kelly"]["flat_stake_roi"] is None
    assert summary["bankroll"]["final_bankroll"] == "100.000000000000"


@pytest.mark.asyncio
async def test_timescale_smoke_cli_runs_with_nba_api_label_source(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CLI propagates nba-api labels into settled baseline metrics."""
    captured_configs: list[HistoricalBacktestConfigV1] = []
    _patch_cli_source(monkeypatch, captured_configs)
    monkeypatch.setattr(smoke_cli, "NbaApiFullGameLabelResolver", _FakeNbaResolver)
    args = smoke_cli._parser().parse_args(
        [
            "--market-type",
            "spread",
            "--max-decisions",
            "2",
            "--executable-books",
            "DraftKings,FanDuel",
            "--label-source",
            "nba-api",
            "--initial-bankroll",
            "200.000000000000",
        ]
    )

    exit_code = await smoke_cli._async_main(args)
    summary = json.loads(capsys.readouterr().out)

    assert exit_code == 0
    assert captured_configs[-1].terminal_label_source == "nba-api"
    assert summary["label_source"] == "nba-api"
    assert summary["label_counts"] == {"false": 1, "true": 1}
    assert summary["fair_odds_kelly"]["win_count"] == 1
    assert summary["fair_odds_kelly"]["flat_stake_roi"] == "1.100000000000"
    assert summary["bankroll"]["initial_bankroll"] == "200.000000000000"
    assert summary["bankroll"]["final_bankroll"] == "204.400000000000"


def test_generic_historical_runner_accepts_fake_evaluator() -> None:
    """The historical runner is not hard-coded to live_spread or Kelly."""
    config = _historical_config()
    evaluator = _FakeEvaluator()

    run, rows, report = run_historical_smoke_backtest(
        config=config,
        snapshots=[],
        evaluator=evaluator,
    )

    assert rows == []
    assert run.subject_id == "fake_baseline.v1"
    assert report.baseline_id == "fake_baseline.v1"
    assert report.baselines.fair_odds_kelly.method == "fake_baseline.v1"
    assert report.parity_gates.context_hash_match == "not_applicable"


def test_historical_runner_rejects_snapshot_evidence_mismatch() -> None:
    """Reports cannot overstate source evidence for supplied snapshots."""
    config = _historical_config()
    mismatched = replace(_manual_snapshot(1_000_000), evidence_grade="historical_exact")

    with pytest.raises(ValueError, match="snapshot evidence_grade"):
        run_historical_smoke_backtest(
            config=config,
            snapshots=[mismatched],
            evaluator=FairOddsKellySmokeEvaluator(),
        )


def _historical_config(**overrides: object) -> HistoricalBacktestConfigV1:
    """Build a hashed historical config for tests."""
    payload: dict[str, object] = {
        "max_snapshots": 20,
        "max_decisions": 20,
        "executable_book_filter": ["DraftKings", "FanDuel"],
        "clv_horizon_seconds": 60,
        "clv_window_seconds": 60,
    }
    payload.update(overrides)
    return model_with_hash(
        historical_backtest_config_without_hash(**payload),
        "canonical_hash",
    )


def _legacy_snapshots() -> list[ProjectedMarketSnapshot]:
    """Build deterministic legacy projected snapshots."""
    schema = TimescaleLegacySchemaV1(
        shape="legacy_side_labels",
        timestamp_kind="epoch_seconds",
        book_registry_has_flags=True,
    )
    return LegacyOddsSnapshotBuilder(schema).build_snapshots(
        config=_historical_config(),
        books=[
            LegacyBookRow(0, "fair", is_exchange=False, is_synthetic=True),
            LegacyBookRow(1, "DraftKings", is_exchange=False, is_synthetic=False),
            LegacyBookRow(2, "FanDuel", is_exchange=False, is_synthetic=False),
            LegacyBookRow(3, "Circa", is_exchange=False, is_synthetic=False),
            LegacyBookRow(4, "Kalshi", is_exchange=True, is_synthetic=False),
        ],
        markets=[_market()],
        ticks=[
            LegacyOddsTickRow("game:spread", 1, 0, "2.100000", 1_000_000),
            LegacyOddsTickRow("game:spread", 1, 1, "1.650000", 1_000_000),
            LegacyOddsTickRow("game:spread", 2, 0, "2.080000", 1_000_000),
            LegacyOddsTickRow("game:spread", 2, 1, "1.750000", 1_000_000),
            LegacyOddsTickRow("game:spread", 3, 0, "1.700000", 1_000_000),
            LegacyOddsTickRow("game:spread", 3, 1, "2.200000", 1_000_000),
            LegacyOddsTickRow("game:spread", 0, 0, "1.950000", 1_000_000),
            LegacyOddsTickRow("game:spread", 0, 1, "2.050000", 1_000_000),
            LegacyOddsTickRow("game:spread", 4, 0, "2.500000", 1_000_000),
            LegacyOddsTickRow("game:spread", 4, 1, "1.500000", 1_000_000),
        ],
    )


def _market() -> LegacyMarketMetaRow:
    """Build binary home/away spread metadata."""
    return LegacyMarketMetaRow(
        market_key="game:spread",
        event_id="game",
        sport="NBA",
        market_type="spread",
        period="full",
        labels=("Knicks", "Nets"),
        home_team="Knicks",
        away_team="Nets",
        line="-4.500000",
    )


def _run_smoke() -> tuple[
    BacktestRunV1,
    list[FairOddsKellySmokeRowV1],
    BacktestReportV1,
]:
    """Run a two-snapshot smoke backtest with hand-computed CLV."""
    config = _historical_config()
    return run_historical_smoke_backtest(
        config=config,
        snapshots=[_manual_snapshot(1_000_000), _manual_snapshot(61_000_000)],
        evaluator=FairOddsKellySmokeEvaluator(),
    )


def _manual_snapshot(
    watermark_us: int,
    *,
    quotes: list[BookQuoteV1] | None = None,
    synthetic_book_ids: tuple[str, ...] = (),
    line: str = "-4.500000",
    event_id: str = "game",
) -> ProjectedMarketSnapshot:
    """Build a direct projected snapshot for evaluator-specific tests."""
    snapshot_quotes = quotes or _manual_quotes(watermark_us)
    market_state = _manual_market_state(watermark_us, snapshot_quotes, line)
    snapshot = _manual_snapshot_contract(event_id, watermark_us, market_state)
    return ProjectedMarketSnapshot(
        snapshot=snapshot,
        market_state=market_state,
        offered_quotes=tuple(snapshot_quotes),
        envelopes=(),
        event_id=event_id,
        market_key=f"{event_id}:spread",
        prediction_event_ts_us=watermark_us,
        prediction_receive_watermark_us=watermark_us,
        side_keys=("home", "away"),
        market_type="spread",
        market_period="full",
        line=line,
        home_team="Knicks",
        away_team="Nets",
        synthetic_book_ids=synthetic_book_ids,
    )


def _manual_market_state(
    watermark_us: int,
    snapshot_quotes: list[BookQuoteV1],
    line: str,
) -> MarketStateV1:
    """Build market state for direct projected snapshot tests."""
    closing = watermark_us == 61_000_000
    return MarketStateV1(
        current_home_spread_points=line,
        home_cover_threshold_points=f"{-Decimal(line):.6f}",
        latest_quotes=snapshot_quotes,
        fair_odds_available=True,
        fair_decimal_odds={
            "home": "1.950000" if closing else "1.818182",
            "away": "2.052632" if closing else "2.222222",
        },
        fair_probabilities={
            "home": "0.512820512821" if closing else "0.550000000000",
            "away": "0.487179487179" if closing else "0.450000000000",
        },
        fair_probability_ci_lo={},
        fair_probability_ci_hi={},
        book_count=5,
        n_complete=3,
        n_eff="3.000000000000",
        grade="B",
        grade_score="0.900000000000",
        mean_decay="1.000000000000",
        stale_book_count=0,
        consensus_dispersion=None,
        market_exclusion_flags=[],
        is_suspended=False,
        is_ambiguous=False,
        max_event_ts_us=watermark_us,
        max_received_ts_us=watermark_us,
    )


def _manual_snapshot_contract(
    event_id: str,
    watermark_us: int,
    market_state: MarketStateV1,
) -> SnapshotAtWatermarkV1:
    """Build a hashed snapshot wrapper for direct projected snapshot tests."""
    snapshot = SnapshotAtWatermarkV1(
        event_id=event_id,
        market_key=f"{event_id}:spread",
        prediction_event_ts_us=watermark_us,
        prediction_receive_watermark_us=watermark_us,
        max_event_ts_us=watermark_us,
        max_provider_ts_us=None,
        max_received_ts_us=watermark_us,
        engine_contract_version="manual",
        normalizer_version="manual",
        source_payload_hashes=[],
        snapshot_hash="0" * 64,
        market_snapshot={"state": market_state.model_dump(mode="python")},
        game_state_snapshot=None,
    )
    return model_with_hash(snapshot, "snapshot_hash")


def _manual_quotes(watermark_us: int) -> list[BookQuoteV1]:
    """Build quotes containing filtered books plus excluded consensus books."""
    return [
        _quote("draftkings", "home", "2.100000", watermark_us),
        _quote("fanduel", "home", "2.050000", watermark_us),
        _quote("circa", "home", "2.200000", watermark_us),
        _quote("fair", "home", "1.818182", watermark_us),
        _quote("kalshi", "home", "2.500000", watermark_us, is_exchange=True),
        _quote("draftkings", "away", "1.650000", watermark_us),
        _quote("fanduel", "away", "1.700000", watermark_us),
    ]


def _quote(
    book_id: str,
    side_key: str,
    decimal_odds: str,
    watermark_us: int,
    *,
    is_exchange: bool = False,
) -> BookQuoteV1:
    """Build one quote with a stable payload hash."""
    payload_hash = canonical_sha256(
        {
            "book_id": book_id,
            "side_key": side_key,
            "decimal_odds": decimal_odds,
            "watermark_us": watermark_us,
        }
    )
    return BookQuoteV1(
        book_id=book_id,
        outcome_id=side_key,
        side_key=side_key,
        american_odds=None,
        decimal_odds=decimal_odds,
        fair_probability=None,
        quote_event_ts_us=watermark_us,
        quote_provider_ts_us=None,
        quote_received_ts_us=watermark_us,
        payload_hash=payload_hash,
        is_stale=False,
        is_exchange=is_exchange,
    )


def _row(
    rows: list[FairOddsKellySmokeRowV1],
    side_key: str,
    watermark_us: int,
) -> FairOddsKellySmokeRowV1:
    """Find one smoke row by side and watermark."""
    for row in rows:
        if (
            row.side_key == side_key
            and row.prediction_receive_watermark_us == watermark_us
        ):
            return row
    raise AssertionError("missing row")


def _empty_baselines() -> BacktestBaselinesV1:
    """Build empty baseline sections for contract tests."""
    return BacktestBaselinesV1(
        market_implied=MarketImpliedBaselineReportV1(
            method="not_applicable",
            log_loss=None,
            brier_score=None,
            coverage="0.000000000000",
        ),
        no_change=NoChangeBaselineReportV1(
            method="not_applicable",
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


def _baseline_report_payload() -> dict[str, object]:
    """Return a valid baseline report payload before mutation."""
    return {
        "report_id": "r",
        "backtest_run_id": "run",
        "subject_type": "baseline",
        "subject_id": "fair_odds_kelly.v1",
        "artifact_id": None,
        "baseline_id": "fair_odds_kelly.v1",
        "source_type": "timescale_projection",
        "evidence_grade": "historical_legacy_approx",
        "generated_at": "2026-04-17T00:00:00Z",
        "row_count": 0,
        "included_count": 0,
        "excluded_count": 0,
        "counts_by_event": {},
        "counts_by_market": {},
        "counts_by_side": {},
        "counts_by_label": {},
        "counts_by_exclusion_reason": {},
        "metrics": {
            "log_loss": None,
            "brier_score": None,
            "expected_calibration_error": None,
            "coverage": "0.000000000000",
        },
        "calibration_bins": [],
        "baselines": _empty_baselines().model_dump(mode="python"),
        "input_hashes": {
            "fixture_or_export_identity": "timescale",
            "source_evidence_grade": "historical_legacy_approx",
            "prediction_ledger_hash": "a" * 64,
            "artifact_manifest_hash": None,
            "baseline_config_hash": "b" * 64,
            "source_config_hash": "c" * 64,
        },
        "parity_gates": {
            "context_hash_match": "not_applicable",
            "feature_frame_hash_match": "not_applicable",
            "feature_matrix_hash_match": "not_applicable",
            "prediction_result_hash_match": "not_applicable",
        },
        "status": "pass",
        "canonical_hash": "0" * 64,
    }


class _FakeReadOnlyConnection:
    """Tiny async connection fake for read-only transaction tests."""

    def __init__(self, readonly_value: str) -> None:
        self.readonly_value = readonly_value
        self.executed: list[str] = []
        self.fetchvals: list[str] = []

    async def execute(self, query: str, *args: object) -> object:
        self.executed.append(query)
        return "OK"

    async def fetch(self, query: str, *args: object) -> list[dict[str, object]]:
        return []

    async def fetchval(self, query: str, *args: object) -> object:
        self.fetchvals.append(query)
        return self.readonly_value


class _FakeAsyncpgModule:
    """Small asyncpg module replacement for source lifecycle tests."""

    def __init__(self, conn: _FakeTimescaleConnection) -> None:
        self.conn = conn

    async def connect(self, **kwargs: object) -> _FakeTimescaleConnection:
        self.conn.connect_kwargs = kwargs
        return self.conn


class _FakeTimescaleConnection:
    """Async connection fake with enough Timescale bridge rows for one snapshot."""

    def __init__(self, fail_on_table: str | None = None) -> None:
        self.fail_on_table = fail_on_table
        self.executed: list[str] = []
        self.fetches: list[str] = []
        self.fetchvals: list[str] = []
        self.closed = False
        self.connect_kwargs: dict[str, object] = {}

    async def execute(self, query: str, *args: object) -> object:
        self.executed.append(query)
        return "OK"

    async def fetch(self, query: str, *args: object) -> list[dict[str, object]]:
        self.fetches.append(query)
        table = _query_table(query)
        if table == self.fail_on_table:
            raise RuntimeError("forced read failure")
        if table == "information_schema.columns":
            return _fake_schema_rows()
        if table == "book_registry":
            return [
                {"id": 1, "name": "DraftKings"},
                {"id": 2, "name": "FanDuel"},
            ]
        if table == "market_meta":
            return [_fake_market_row()]
        if table == "odds_ticks":
            return _fake_tick_rows()
        raise AssertionError(f"unexpected query: {query}")

    async def fetchval(self, query: str, *args: object) -> object:
        self.fetchvals.append(query)
        return "on"

    async def close(self) -> None:
        self.closed = True


def _query_table(query: str) -> str:
    """Classify the static SQL query used by the source fake."""
    if "information_schema.columns" in query:
        return "information_schema.columns"
    for table in ("book_registry", "market_meta", "odds_ticks"):
        if f"FROM {table}" in query:
            return table
    return "unknown"


def _fake_schema_rows() -> list[dict[str, object]]:
    """Return legacy side/label schema rows."""
    return [
        {"table_name": "odds_ticks", "column_name": "ts", "data_type": "double precision"},
        {"table_name": "odds_ticks", "column_name": "side", "data_type": "integer"},
        {"table_name": "market_meta", "column_name": "label_0", "data_type": "text"},
        {"table_name": "market_meta", "column_name": "label_1", "data_type": "text"},
        {"table_name": "book_registry", "column_name": "id", "data_type": "integer"},
    ]


def _fake_market_row() -> dict[str, object]:
    """Return one legacy market row for source lifecycle tests."""
    return {
        "market_key": "game:spread",
        "event_id": "game",
        "sport": "NBA",
        "market_type": "spread",
        "label_0": "Knicks",
        "label_1": "Nets",
        "line": "-4.5",
        "period": "full",
        "home_team": "Knicks",
        "away_team": "Nets",
    }


def _fake_tick_rows() -> list[dict[str, object]]:
    """Return complete two-book binary ticks for source lifecycle tests."""
    return [
        _fake_tick_row(1, 0, "2.100000"),
        _fake_tick_row(1, 1, "1.650000"),
        _fake_tick_row(2, 0, "2.080000"),
        _fake_tick_row(2, 1, "1.750000"),
    ]


def _fake_tick_row(book_id: int, side: int, odds: str) -> dict[str, object]:
    """Return one legacy tick row."""
    return {
        "market_key": "game:spread",
        "book_id": book_id,
        "outcome_index": side,
        "odds": odds,
        "ts": "1700000000.000001",
        "meta": None,
    }


def _patch_cli_source(
    monkeypatch: pytest.MonkeyPatch,
    captured_configs: list[HistoricalBacktestConfigV1],
) -> None:
    """Patch the smoke CLI to use an in-memory source and non-secret output."""
    monkeypatch.setattr(
        smoke_cli,
        "prediction_timescale_dsn",
        lambda *, allow_history_fallback=False: "postgres://secret@example/db",
    )

    class _CliSource:
        """In-memory Timescale source replacement for CLI tests."""

        def __init__(self, dsn: str) -> None:
            self.dsn = dsn

        async def load_snapshots(
            self,
            config: HistoricalBacktestConfigV1,
        ) -> list[ProjectedMarketSnapshot]:
            captured_configs.append(config)
            return [_manual_snapshot(1_000_000)]

    monkeypatch.setattr(smoke_cli, "TimescaleLegacyOddsSnapshotSource", _CliSource)


class _FakeNbaResolver:
    """NbaApiFullGameLabelResolver replacement for CLI tests."""

    @classmethod
    def from_snapshots(
        cls,
        snapshots: Sequence[ProjectedMarketSnapshot],
    ) -> StaticFullGameLabelResolver:
        """Return a deterministic label resolver without network access."""
        return StaticFullGameLabelResolver(
            {
                "game": FullGameResult(
                    event_id="game",
                    home_team="Knicks",
                    away_team="Nets",
                    final_home_score=102,
                    final_away_score=96,
                )
            }
        )


class _FakeEvaluator:
    """Baseline evaluator proving the historical runner is injectable."""

    subject_type: BacktestSubjectType = "baseline"
    subject_id: str = "fake_baseline.v1"
    artifact_id: str | None = None
    baseline_id: str | None = "fake_baseline.v1"

    def evaluate(
        self,
        *,
        run: BacktestRunV1,
        config: HistoricalBacktestConfigV1,
        snapshots: Sequence[ProjectedMarketSnapshot],
    ) -> HistoricalSmokeEvaluationResult:
        return HistoricalSmokeEvaluationResult(
            rows=[],
            fair_odds_kelly=FairOddsKellyBaselineReportV1(
                method="fake_baseline.v1",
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
            baseline_config_hash="d" * 64,
        )
