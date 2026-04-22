"""Live-spread golden artifact and backtest tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import cast

import pytest
from pydantic import ValidationError

from prediction.artifacts.contracts import ModelArtifactManifestV1
from prediction.artifacts.validation import (
    ArtifactValidationError,
    validate_artifact_manifest,
)
from prediction.backtesting.contracts import (
    BacktestPredictionRowV1,
    BacktestReportV1,
    BacktestRunV1,
)
from prediction.backtesting.replay.runner import run_live_spread_fixture_backtest
from prediction.core.contracts.features import FeatureFrame, FeatureMatrixV1
from prediction.core.hashing.canonical import model_with_hash
from prediction.models.live_spread.artifact import (
    ToyLiveSpreadArtifact,
    ToyScoringInput,
    create_toy_artifact,
    load_toy_artifact,
)
from prediction.models.live_spread.feature_builder import (
    build_candidate_frame,
    build_feature_matrix,
    select_feature_frame,
)
from prediction.pipeline.state.replay import build_context_from_envelopes
from tests.unit.prediction.helpers import (
    golden_request,
    load_expected_hashes,
    load_golden_envelopes,
)


def test_toy_live_spread_artifact_roundtrips_and_predicts_fixture(tmp_path) -> None:
    """Toy artifact save/load preserves the hand-computed fixture probability."""
    artifact = create_toy_artifact()
    artifact.save(tmp_path)
    loaded = load_toy_artifact(tmp_path)
    context = build_context_from_envelopes(load_golden_envelopes(), golden_request())
    candidate = build_candidate_frame(context)
    frame = select_feature_frame(candidate, loaded.feature_schema)
    matrix = build_feature_matrix(frame, loaded.feature_schema)
    expected_hashes = load_expected_hashes()

    prediction = loaded.predict(
        ToyScoringInput(
            matrix=matrix,
            request_id="nba_live_spread_watermark_v1:request",
            prediction_event_ts_us=golden_request().prediction_event_ts_us,
            prediction_receive_watermark_us=(
                golden_request().prediction_receive_watermark_us
            ),
            feature_frame_hash=frame.feature_frame_hash,
            feature_event_ts_max_us=frame.rows[0].feature_event_ts_max_us,
            feature_received_ts_max_us=frame.rows[0].feature_received_ts_max_us,
        )
    )

    # logit = -1 + .10*2 - .05*4.5 + .002*300 + .50*.5 = -0.175
    assert prediction.probability == "0.456361312763"
    assert matrix.values == [
        [
            "2.000000000000",
            "178.000000000000",
            "300.000000000000",
            "4.000000000000",
            "0.000000000000",
            "4.500000",
            "0.500000000000",
        ]
    ]
    assert candidate.candidate_feature_frame_hash == (
        expected_hashes["candidate_feature_frame_hash"]
    )
    assert loaded.feature_schema.canonical_hash == expected_hashes["feature_schema_hash"]
    assert frame.feature_schema_hash == expected_hashes["feature_schema_hash"]
    assert frame.feature_frame_hash == expected_hashes["feature_frame_hash"]
    assert matrix.feature_matrix_hash == expected_hashes["feature_matrix_hash"]
    assert prediction.prediction_result_hash == expected_hashes["prediction_result_hash"]


def test_toy_artifact_rejects_tampered_matrix_under_stale_hash(tmp_path) -> None:
    """Toy scorer binds prediction output to the canonical feature matrix hash."""
    loaded, frame, matrix = _loaded_fixture_matrix(tmp_path)
    bad_values = [list(matrix.values[0])]
    bad_values[0][0] = "3.000000000000"
    bad_matrix = matrix.model_copy(update={"values": bad_values})

    with pytest.raises(ValueError, match="feature_matrix_hash mismatch"):
        loaded.predict(_scoring_input(bad_matrix, frame))


def test_toy_artifact_rejects_rehashed_matrix_preprocessor_mismatch(tmp_path) -> None:
    """Toy scorer rejects matrices outside the artifact preprocessor contract."""
    loaded, frame, matrix = _loaded_fixture_matrix(tmp_path)
    bad_matrix = model_with_hash(
        matrix.model_copy(
            update={
                "preprocessor_version": "other_preprocessor.v1",
                "preprocessor_params_hash": "f" * 64,
            }
        ),
        "feature_matrix_hash",
    )

    with pytest.raises(ValueError, match="preprocessor version"):
        loaded.predict(_scoring_input(bad_matrix, frame))


def test_toy_artifact_rejects_rehashed_matrix_preprocessor_params_mismatch(
    tmp_path,
) -> None:
    """Toy scorer rejects matrices with wrong preprocessor params."""
    loaded, frame, matrix = _loaded_fixture_matrix(tmp_path)
    bad_matrix = model_with_hash(
        matrix.model_copy(update={"preprocessor_params_hash": "f" * 64}),
        "feature_matrix_hash",
    )

    with pytest.raises(ValueError, match="preprocessor params"):
        loaded.predict(_scoring_input(bad_matrix, frame))


def test_toy_artifact_rejects_rehashed_matrix_schema_mismatch(tmp_path) -> None:
    """Toy scorer rejects matrices with a wrong feature schema hash."""
    loaded, frame, matrix = _loaded_fixture_matrix(tmp_path)
    bad_matrix = model_with_hash(
        matrix.model_copy(update={"feature_schema_hash": "f" * 64}),
        "feature_matrix_hash",
    )

    with pytest.raises(ValueError, match="schema hash"):
        loaded.predict(_scoring_input(bad_matrix, frame))


@pytest.mark.parametrize("mode", ["reduced", "reordered"])
def test_toy_artifact_rejects_rehashed_matrix_layout_mismatch(
    tmp_path,
    mode: str,
) -> None:
    """Toy scorer rejects transformed feature layouts outside the artifact."""
    loaded, frame, matrix = _loaded_fixture_matrix(tmp_path)
    if mode == "reduced":
        bad_names = matrix.transformed_feature_names[:-1]
        bad_values = [matrix.values[0][:-1]]
    else:
        bad_names = list(reversed(matrix.transformed_feature_names))
        bad_values = [list(reversed(matrix.values[0]))]
    bad_matrix = model_with_hash(
        matrix.model_copy(
            update={
                "transformed_feature_names": bad_names,
                "values": bad_values,
                "shape": (1, len(bad_names)),
            }
        ),
        "feature_matrix_hash",
    )

    with pytest.raises(ValueError, match="transformed feature layout"):
        loaded.predict(_scoring_input(bad_matrix, frame))


def test_toy_artifact_rejects_rehashed_multirow_matrix(tmp_path) -> None:
    """Toy scorer accepts only the single-row fixture matrix."""
    loaded, frame, matrix = _loaded_fixture_matrix(tmp_path)
    bad_matrix = model_with_hash(
        matrix.model_copy(
            update={
                "row_ids": [matrix.row_ids[0], f"{matrix.row_ids[0]}:copy"],
                "values": [matrix.values[0], list(matrix.values[0])],
                "shape": (2, len(matrix.transformed_feature_names)),
            }
        ),
        "feature_matrix_hash",
    )

    with pytest.raises(ValueError, match="exactly one row"):
        loaded.predict(_scoring_input(bad_matrix, frame))


def test_loaded_toy_artifact_coefficients_are_immutable(tmp_path) -> None:
    """Loaded coefficients cannot drift under the same manifest hash."""
    artifact = create_toy_artifact()
    artifact.save(tmp_path)
    loaded = load_toy_artifact(tmp_path)
    coefficients = cast(dict[str, str], loaded.coefficients)

    with pytest.raises(TypeError):
        coefficients["intercept"] = "0.000000000000"


def test_toy_artifact_rejects_tampered_coefficients(tmp_path) -> None:
    """Toy scorer payload is bound to the validated artifact manifest."""
    artifact = create_toy_artifact()
    artifact.save(tmp_path)
    (tmp_path / "toy_model.json").write_text(
        '{"coefficients":{"intercept":"0.000000000000"}}'
    )

    with pytest.raises(ValueError, match="coefficients"):
        load_toy_artifact(tmp_path)


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param([], "payload must be an object", id="non_object"),
        pytest.param({}, "coefficients are missing", id="missing_coefficients"),
    ],
)
def test_toy_artifact_rejects_malformed_model_payloads(
    tmp_path,
    payload: object,
    expected: str,
) -> None:
    """Toy artifact loader fails closed on malformed model payload files."""
    artifact = create_toy_artifact()
    artifact.save(tmp_path)
    (tmp_path / "toy_model.json").write_text(json.dumps(payload))

    with pytest.raises(ValueError, match=expected):
        load_toy_artifact(tmp_path)


@pytest.mark.parametrize(
    ("coefficient_update", "expected"),
    [
        pytest.param({"drop_to_intercept_only": True}, "unexpected keys", id="keys"),
        pytest.param({"intercept": 1}, "decimal strings", id="non_string"),
        pytest.param({"intercept": "not-decimal"}, "expected decimal", id="invalid"),
    ],
)
def test_toy_artifact_rejects_malformed_coefficients_after_manifest_match(
    tmp_path,
    coefficient_update: dict[str, object],
    expected: str,
) -> None:
    """Coefficient value validation runs after manifest/model identity matching."""
    artifact = create_toy_artifact()
    artifact.save(tmp_path)
    coefficients: dict[str, object] = dict(artifact.coefficients)
    if coefficient_update.get("drop_to_intercept_only") is True:
        coefficients = {"intercept": coefficients["intercept"]}
    coefficients.update(
        {
            key: value
            for key, value in coefficient_update.items()
            if key != "drop_to_intercept_only"
        }
    )
    bad_manifest = _manifest_with_nested_update(
        artifact.manifest,
        {
            "estimator": {
                "hyperparameters": {"coefficients": coefficients},
            }
        },
    )
    _write_manifest(tmp_path, bad_manifest)
    (tmp_path / "toy_model.json").write_text(
        json.dumps({"coefficients": coefficients})
    )

    with pytest.raises(ValueError, match=expected):
        load_toy_artifact(tmp_path)


def test_artifact_manifest_validation_fails_on_schema_drift() -> None:
    """Artifact compatibility checks fail closed on selected schema drift."""
    artifact = create_toy_artifact()
    bad_manifest = artifact.manifest.model_copy(
        update={
            "feature_schema": artifact.manifest.feature_schema.model_copy(
                update={"selected_columns": ["wrong_column"]}
            )
        }
    )
    bad_manifest = model_with_hash(bad_manifest, "canonical_hash")

    with pytest.raises(ArtifactValidationError, match="selected feature columns"):
        validate_artifact_manifest(bad_manifest, artifact.feature_schema)


@pytest.mark.parametrize(
    ("manifest_update", "expected"),
    [
        pytest.param(
            {
                "feature_schema": {
                    "schema_version": "other_feature_schema.v1",
                },
            },
            "feature schema version",
            id="schema_version",
        ),
        pytest.param(
            {"feature_schema": {"schema_hash": "0" * 64}},
            "feature schema hash",
            id="schema_hash",
        ),
        pytest.param(
            {"feature_selection": {"selected_columns_hash": "0" * 64}},
            "selected columns hash",
            id="selected_columns_hash",
        ),
        pytest.param(
            {"feature_builder": {"version": "other_builder.v1"}},
            "feature builder version",
            id="builder_version",
        ),
        pytest.param(
            {"feature_builder": {"config_hash": "0" * 64}},
            "feature builder config",
            id="builder_config",
        ),
    ],
)
def test_artifact_manifest_validation_fails_on_manifest_drift(
    manifest_update: dict[str, dict[str, object]],
    expected: str,
) -> None:
    """Artifact compatibility checks fail closed on each manifest drift branch."""
    artifact = create_toy_artifact()
    bad_manifest = _manifest_with_nested_update(artifact.manifest, manifest_update)

    with pytest.raises(ArtifactValidationError, match=expected):
        validate_artifact_manifest(bad_manifest, artifact.feature_schema)


def test_artifact_manifest_rejects_non_string_dependency_versions() -> None:
    """Dependency versions are opaque strings, not arbitrary JSON payloads."""
    manifest_payload = create_toy_artifact().manifest.model_dump(mode="python")
    manifest_payload["dependency_versions"] = {"python": 3}

    with pytest.raises(ValidationError, match="dependency_versions"):
        ModelArtifactManifestV1.model_validate(manifest_payload)


def test_live_spread_selected_features_exclude_live_odds_features() -> None:
    """Outcome model selected columns do not include market microstructure."""
    schema = create_toy_artifact().feature_schema

    assert schema.selected_columns == [
        "score_margin_home",
        "total_points",
        "clock_seconds_remaining",
        "period",
        "is_overtime",
        "home_cover_threshold_points",
        "pregame_home_cover_prior",
    ]
    forbidden = {"stale_book_count", "consensus_dispersion", "live_fair_probability"}
    assert forbidden.isdisjoint(schema.selected_columns)


def test_live_spread_feature_builder_fails_closed_on_missing_clock() -> None:
    """The non-nullable clock feature cannot be silently imputed to zero."""
    context = build_context_from_envelopes(load_golden_envelopes(), golden_request())
    bad_context = context.model_copy(
        update={
            "game_state": context.game_state.model_copy(
                update={"clock_seconds_remaining": None}
            )
        }
    )

    with pytest.raises(ValueError, match="clock_seconds_remaining"):
        build_candidate_frame(bad_context)


def test_fixture_backtest_records_row_hashes_and_label() -> None:
    """Backtest replay records context, feature, matrix, prediction, and label."""
    _, rows, _ = _run_fixture_backtest()
    expected_hashes = load_expected_hashes()

    assert len(rows) == 1
    assert rows[0].streaming_context_hash == expected_hashes["streaming_context_hash"]
    assert rows[0].feature_frame_hash == expected_hashes["feature_frame_hash"]
    assert rows[0].feature_matrix_hash == expected_hashes["feature_matrix_hash"]
    assert rows[0].prediction_result_hash == expected_hashes["prediction_result_hash"]
    assert rows[0].probability_or_value == "0.456361312763"
    assert rows[0].label_value is True
    assert rows[0].exclusion_reason is None
    assert rows[0].label_resolution_received_ts_us == 20_100_000


def test_fixture_backtest_records_report_counts_and_evidence() -> None:
    """Backtest report records counts, input hashes, and evidence grade."""
    artifact = create_toy_artifact()
    run, _, report = _run_fixture_backtest(artifact)

    assert report.row_count == 1
    assert report.included_count == 1
    assert report.excluded_count == 0
    assert report.counts_by_label == {"true": 1}
    assert report.counts_by_exclusion_reason == {}
    assert report.input_hashes.fixture_or_export_identity == (
        "nba_live_spread_watermark_v1"
    )
    assert report.input_hashes.artifact_manifest_hash == artifact.manifest.canonical_hash
    assert report.input_hashes.source_evidence_grade == "golden_parity"
    assert run.source_type == "fixture"
    assert run.evidence_grade == "golden_parity"
    assert report.source_type == "fixture"
    assert report.evidence_grade == "golden_parity"


def test_fixture_backtest_records_baseline_slots() -> None:
    """Fixture report includes deterministic placeholder baseline fields."""
    _, _, report = _run_fixture_backtest()

    assert report.baselines.fair_odds_kelly.method == "fair_odds_kelly.v1"
    assert report.baselines.fair_odds_kelly.bet_count == 0
    assert report.baselines.fair_odds_kelly.abstain_count == 0
    assert report.baselines.fair_odds_kelly.counts_by_abstention_reason == {}
    assert report.baselines.fair_odds_kelly.win_count == 0
    assert report.baselines.fair_odds_kelly.loss_count == 0
    assert report.baselines.fair_odds_kelly.push_count == 0
    assert report.baselines.fair_odds_kelly.flat_stake_roi is None
    assert report.baselines.fair_odds_kelly.stake_weighted_roi is None
    assert report.baselines.fair_odds_kelly.clv_coverage == "0.000000000000"


def test_fixture_backtest_records_parity_and_deterministic_hashes() -> None:
    """Fixture report parity gates and hashes are stable across runs."""
    artifact = create_toy_artifact()
    expected_hashes = load_expected_hashes()
    run, _, report = _run_fixture_backtest(artifact)

    assert report.parity_gates.context_hash_match is True
    assert report.parity_gates.feature_frame_hash_match is True
    assert report.parity_gates.feature_matrix_hash_match is True
    assert report.parity_gates.prediction_result_hash_match is True
    assert report.status == "pass"
    assert run.canonical_hash == expected_hashes["backtest_run_hash"]
    assert report.canonical_hash == expected_hashes["backtest_report_hash"]
    second_run, _, second_report = run_live_spread_fixture_backtest(
        load_golden_envelopes(),
        golden_request(),
        artifact,
        expected_hashes=expected_hashes,
    )
    assert run.canonical_hash == second_run.canonical_hash
    assert report.canonical_hash == second_report.canonical_hash


def _run_fixture_backtest(
    artifact: ToyLiveSpreadArtifact | None = None,
) -> tuple[BacktestRunV1, list[BacktestPredictionRowV1], BacktestReportV1]:
    """Run the live-spread fixture backtest with expected hashes."""
    selected_artifact = artifact or create_toy_artifact()
    return run_live_spread_fixture_backtest(
        load_golden_envelopes(),
        golden_request(),
        selected_artifact,
        expected_hashes=load_expected_hashes(),
    )


def _loaded_fixture_matrix(
    tmp_path: Path,
) -> tuple[ToyLiveSpreadArtifact, FeatureFrame, FeatureMatrixV1]:
    """Load a toy artifact and build the golden fixture matrix."""
    artifact = create_toy_artifact()
    artifact.save(tmp_path)
    loaded = load_toy_artifact(tmp_path)
    context = build_context_from_envelopes(load_golden_envelopes(), golden_request())
    candidate = build_candidate_frame(context)
    frame = select_feature_frame(candidate, loaded.feature_schema)
    matrix = build_feature_matrix(frame, loaded.feature_schema)
    return loaded, frame, matrix


def _scoring_input(matrix: FeatureMatrixV1, frame: FeatureFrame) -> ToyScoringInput:
    """Build scoring input for a fixture matrix and frame."""
    return ToyScoringInput(
        matrix=matrix,
        request_id="nba_live_spread_watermark_v1:request",
        prediction_event_ts_us=golden_request().prediction_event_ts_us,
        prediction_receive_watermark_us=golden_request().prediction_receive_watermark_us,
        feature_frame_hash=frame.feature_frame_hash,
        feature_event_ts_max_us=frame.rows[0].feature_event_ts_max_us,
        feature_received_ts_max_us=frame.rows[0].feature_received_ts_max_us,
    )


def _manifest_with_nested_update(
    manifest: ModelArtifactManifestV1,
    updates: dict[str, dict[str, object]],
) -> ModelArtifactManifestV1:
    """Apply nested manifest updates and refresh the manifest hash."""
    nested_updates = {
        field_name: getattr(manifest, field_name).model_copy(update=field_update)
        for field_name, field_update in updates.items()
    }
    return model_with_hash(
        manifest.model_copy(update=nested_updates),
        "canonical_hash",
    )


def _write_manifest(tmp_path: Path, manifest: ModelArtifactManifestV1) -> None:
    """Write a mutated manifest JSON file for load-path tests."""
    (tmp_path / "manifest.json").write_text(manifest.model_dump_json())


def test_fixture_backtest_reports_failed_parity_for_expected_hash_mismatch() -> None:
    """A single mismatched expected hash fails only its parity gate."""
    artifact = create_toy_artifact()
    expected_hashes = load_expected_hashes()
    expected_hashes["feature_matrix_hash"] = "f" * 64

    _, _, report = run_live_spread_fixture_backtest(
        load_golden_envelopes(),
        golden_request(),
        artifact,
        expected_hashes=expected_hashes,
    )

    assert report.parity_gates.context_hash_match is True
    assert report.parity_gates.feature_frame_hash_match is True
    assert report.parity_gates.feature_matrix_hash_match is False
    assert report.parity_gates.prediction_result_hash_match is True
    assert report.status == "fail"


def test_backtest_evidence_contracts_reject_invalid_claims() -> None:
    """Backtest source and evidence grades cannot overstate replay quality."""
    artifact = create_toy_artifact()
    run, _, report = run_live_spread_fixture_backtest(
        load_golden_envelopes(),
        golden_request(),
        artifact,
        expected_hashes=load_expected_hashes(),
    )
    invalid_run = run.model_dump(mode="python")
    invalid_run["evidence_grade"] = "historical_exact"

    with pytest.raises(ValidationError, match="invalid for source"):
        BacktestRunV1.model_validate(invalid_run)

    invalid_report = report.model_dump(mode="python")
    invalid_report["input_hashes"]["source_evidence_grade"] = "historical_exact"

    with pytest.raises(ValidationError, match="source evidence grade"):
        BacktestReportV1.model_validate(invalid_report)
