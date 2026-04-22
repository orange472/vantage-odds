"""Toy live-spread artifact for golden parity tests."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path
from types import MappingProxyType

from prediction.artifacts.contracts import (
    ModelArtifactManifestV1,
    manifest_without_hash,
)
from prediction.artifacts.validation import validate_artifact_manifest
from prediction.core.contracts.common import validate_decimal_string
from prediction.core.contracts.features import FeatureMatrixV1, FeatureSchemaV1
from prediction.core.hashing.canonical import (
    assert_model_hash,
    canonical_sha256,
    model_with_hash,
)
from prediction.models.live_spread.feature_builder import (
    FEATURE_BUILDER_CONFIG_HASH,
    FEATURE_BUILDER_VERSION,
    MODEL_FAMILY,
    build_feature_schema,
)
from prediction.serving.contracts import (
    PredictionResultV1,
    prediction_result_without_hash,
)

TOY_ARTIFACT_ID = "live_spread_toy_golden_v1"
TOY_MODEL_VERSION = "toy_fixture_v1"
TOY_LABEL_DEFINITION = "home_spread_cover.final_margin_gt_threshold.v1"
TOY_PREPROCESSOR_VERSION = "identity_float64.fixture.v1"

COEFFICIENTS: dict[str, str] = {
    "intercept": "-1.000000000000",
    "score_margin_home": "0.100000000000",
    "home_cover_threshold_points": "-0.050000000000",
    "clock_seconds_remaining": "0.002000000000",
    "pregame_home_cover_prior": "0.500000000000",
}


@dataclass(frozen=True, slots=True)
class ToyScoringInput:
    """Validated metadata needed to score one toy fixture row."""

    matrix: FeatureMatrixV1
    request_id: str
    prediction_event_ts_us: int
    prediction_receive_watermark_us: int
    feature_frame_hash: str
    feature_event_ts_max_us: int
    feature_received_ts_max_us: int


@dataclass(frozen=True, slots=True)
class ToyLiveSpreadArtifact:
    """Serializable toy scorer used only for golden parity."""

    manifest: ModelArtifactManifestV1
    feature_schema: FeatureSchemaV1
    coefficients: Mapping[str, str]

    def predict(self, scoring_input: ToyScoringInput) -> PredictionResultV1:
        """Score one feature matrix row and return a hashed prediction result."""
        validate_artifact_manifest(self.manifest, self.feature_schema)
        matrix = scoring_input.matrix
        assert_model_hash(matrix, "feature_matrix_hash")
        _validate_coefficients_against_manifest(self.coefficients, self.manifest)
        _validate_matrix_contract(matrix, self.manifest, self.feature_schema)
        logit = self._score_logit(matrix)
        probability = 1.0 / (1.0 + math.exp(-float(logit)))
        probability_str = f"{probability:.12f}"
        result = prediction_result_without_hash(
            request_id=scoring_input.request_id,
            artifact_id=self.manifest.artifact_id,
            model_family=self.manifest.model_family,
            label_definition=self.manifest.label.label_definition,
            horizon_seconds=self.manifest.label.horizon_seconds,
            prediction_event_ts_us=scoring_input.prediction_event_ts_us,
            prediction_receive_watermark_us=(
                scoring_input.prediction_receive_watermark_us
            ),
            probability=probability_str,
            predicted_value=None,
            calibration_type=self.manifest.calibrator.type,
            feature_schema_hash=self.feature_schema.canonical_hash,
            feature_frame_hash=scoring_input.feature_frame_hash,
            feature_matrix_hash=matrix.feature_matrix_hash,
            feature_event_ts_max_us=scoring_input.feature_event_ts_max_us,
            feature_received_ts_max_us=scoring_input.feature_received_ts_max_us,
            warnings=[],
            abstention_reason=None,
        )
        return model_with_hash(result, "prediction_result_hash")

    def save(self, directory: Path) -> None:
        """Persist the toy artifact JSON files to a directory."""
        directory.mkdir(parents=True, exist_ok=True)
        _write_json(directory / "manifest.json", self.manifest.model_dump(mode="python"))
        _write_json(
            directory / "feature_schema.schema.json",
            self.feature_schema.model_dump(mode="python"),
        )
        _write_json(
            directory / "toy_model.json",
            {"coefficients": dict(self.coefficients)},
        )

    def _score_logit(self, matrix: FeatureMatrixV1) -> Decimal:
        if matrix.shape[0] != 1:
            raise ValueError("toy artifact scores exactly one row")
        values = dict(zip(matrix.transformed_feature_names, matrix.values[0], strict=True))
        logit = Decimal(self.coefficients["intercept"])
        for name, coefficient in self.coefficients.items():
            if name == "intercept":
                continue
            logit += Decimal(coefficient) * Decimal(values[name])
        return logit.quantize(Decimal("0.000000000001"), rounding=ROUND_HALF_EVEN)


def create_toy_artifact() -> ToyLiveSpreadArtifact:
    """Create the deterministic toy artifact for the golden fixture."""
    feature_schema = build_feature_schema()
    manifest = manifest_without_hash(**_toy_manifest_payload(feature_schema))
    manifest = model_with_hash(manifest, "canonical_hash")
    return ToyLiveSpreadArtifact(
        manifest=manifest,
        feature_schema=feature_schema,
        coefficients=_immutable_coefficients(COEFFICIENTS),
    )


def load_toy_artifact(directory: Path) -> ToyLiveSpreadArtifact:
    """Load and validate a saved toy live-spread artifact."""
    manifest = ModelArtifactManifestV1.model_validate_json(
        (directory / "manifest.json").read_text()
    )
    feature_schema = FeatureSchemaV1.model_validate_json(
        (directory / "feature_schema.schema.json").read_text()
    )
    model_payload = json.loads((directory / "toy_model.json").read_text())
    validate_artifact_manifest(manifest, feature_schema)
    coefficients = _validated_coefficients(manifest, model_payload)
    return ToyLiveSpreadArtifact(
        manifest=manifest,
        feature_schema=feature_schema,
        coefficients=_immutable_coefficients(coefficients),
    )


def expected_fixture_logit() -> str:
    """Return the hand-computed toy logit from architecture.md."""
    return "-0.175000000000"


def expected_fixture_probability() -> str:
    """Return the hand-computed toy probability from architecture.md."""
    return "0.456361312763"


def _write_json(path: Path, payload: object) -> None:
    """Write a stable pretty JSON file."""
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    )


def _toy_manifest_payload(feature_schema: FeatureSchemaV1) -> dict[str, object]:
    """Build the unhashed manifest payload for the toy artifact."""
    return {
        "artifact_id": TOY_ARTIFACT_ID,
        "created_at": "2026-04-17T00:00:00Z",
        "model_family": MODEL_FAMILY,
        "model_version": TOY_MODEL_VERSION,
        "estimator": _estimator_payload(),
        "feature_builder": _feature_builder_payload(),
        "feature_schema": _feature_schema_payload(feature_schema),
        "feature_selection": _feature_selection_payload(feature_schema),
        "preprocessor": _preprocessor_payload(),
        "calibrator": {"type": "identity", "fitted_params_hash": None},
        "label": _label_payload(),
        "data": _data_payload(),
        "training_window": _empty_window(),
        "validation_window": _empty_window(),
        "test_window": _empty_window(),
        "metrics_summary": {"fixture_only": True},
        "warnings": ["toy artifact; not a production model"],
        "code_version": "fixture",
        "dependency_versions": {"python": "3.10", "pydantic": "2"},
    }


def _estimator_payload() -> dict[str, object]:
    """Return toy estimator manifest metadata."""
    return {
        "type": "toy_linear_logit",
        "hyperparameters": {"coefficients": COEFFICIENTS},
    }


def _feature_builder_payload() -> dict[str, str]:
    """Return live-spread fixture feature-builder metadata."""
    return {
        "name": "live_spread_fixture_builder",
        "version": FEATURE_BUILDER_VERSION,
        "config_hash": FEATURE_BUILDER_CONFIG_HASH,
    }


def _feature_schema_payload(feature_schema: FeatureSchemaV1) -> dict[str, object]:
    """Return selected feature schema manifest metadata."""
    return {
        "schema_version": "feature_schema.v1",
        "schema_hash": feature_schema.canonical_hash,
        "selected_columns": feature_schema.selected_columns,
    }


def _feature_selection_payload(feature_schema: FeatureSchemaV1) -> dict[str, object]:
    """Return frozen feature-selection metadata."""
    return {
        "method": "manual_fixture_v1",
        "fit_split_ids": ["fixture_training_slice"],
        "selected_columns_hash": canonical_sha256(feature_schema.selected_columns),
    }


def _preprocessor_payload() -> dict[str, str]:
    """Return identity preprocessor metadata."""
    return {
        "type": "identity_float64",
        "fitted_params_hash": canonical_sha256({"type": "identity_float64"}),
    }


def _label_payload() -> dict[str, object]:
    """Return fixture label metadata."""
    return {
        "label_definition": TOY_LABEL_DEFINITION,
        "horizon_seconds": None,
    }


def _data_payload() -> dict[str, str]:
    """Return fixture data provenance metadata."""
    return {
        "engine_contract_version": "engine_event_envelope.fixture.v1",
        "normalizer_version": "fixture.normalizer.v1",
        "export_identity": "nba_live_spread_watermark_v1",
        "fixture_identity": "nba_live_spread_watermark_v1",
    }


def _empty_window() -> dict[str, None]:
    """Return an unset train/validation/test time window."""
    return {"start_ts_us": None, "end_ts_us": None}


def _validated_coefficients(
    manifest: ModelArtifactManifestV1,
    model_payload: object,
) -> dict[str, str]:
    """Validate saved toy coefficients against manifest metadata."""
    payload = _toy_model_payload(model_payload)
    coefficients = _coefficient_mapping(payload.get("coefficients"))
    manifest_coefficients = _coefficient_mapping(
        manifest.estimator.hyperparameters.get("coefficients")
    )
    _validate_coefficient_identity(coefficients, manifest_coefficients)
    return _decimal_coefficients(coefficients)


def _immutable_coefficients(coefficients: Mapping[str, str]) -> Mapping[str, str]:
    """Return an immutable copy of validated coefficient strings."""
    return MappingProxyType(dict(coefficients))


def _validate_coefficients_against_manifest(
    coefficients: Mapping[str, str],
    manifest: ModelArtifactManifestV1,
) -> None:
    """Reject scorer coefficients that drift from manifest hyperparameters."""
    manifest_coefficients = _coefficient_mapping(
        manifest.estimator.hyperparameters.get("coefficients")
    )
    _validate_coefficient_identity(coefficients, manifest_coefficients)


def _validate_matrix_contract(
    matrix: FeatureMatrixV1,
    manifest: ModelArtifactManifestV1,
    feature_schema: FeatureSchemaV1,
) -> None:
    """Validate matrix schema, preprocessing, and transformed layout."""
    if matrix.feature_schema_hash != feature_schema.canonical_hash:
        raise ValueError("feature matrix schema hash mismatch")
    if matrix.preprocessor_version != TOY_PREPROCESSOR_VERSION:
        raise ValueError("feature matrix preprocessor version mismatch")
    if matrix.preprocessor_params_hash != manifest.preprocessor.fitted_params_hash:
        raise ValueError("feature matrix preprocessor params mismatch")
    if matrix.transformed_feature_names != feature_schema.selected_columns:
        raise ValueError("feature matrix transformed feature layout mismatch")


def _toy_model_payload(model_payload: object) -> Mapping[str, object]:
    """Return a model payload mapping or fail closed."""
    if not isinstance(model_payload, dict):
        raise ValueError("toy model payload must be an object")
    return model_payload


def _coefficient_mapping(value: object) -> Mapping[str, object]:
    """Return a coefficient mapping or fail closed."""
    if not isinstance(value, dict):
        raise ValueError("toy model coefficients are missing")
    return value


def _validate_coefficient_identity(
    coefficients: Mapping[str, object],
    manifest_coefficients: Mapping[str, object],
) -> None:
    """Require saved coefficients to match manifest identity and keys."""
    if coefficients != manifest_coefficients:
        raise ValueError("toy model coefficients do not match manifest")
    if set(coefficients) != set(COEFFICIENTS):
        raise ValueError("toy model coefficients have unexpected keys")


def _decimal_coefficients(coefficients: Mapping[str, object]) -> dict[str, str]:
    """Validate coefficient names and decimal-string values."""
    validated: dict[str, str] = {}
    for name, value in coefficients.items():
        validated[name] = _coefficient_value(value)
    return validated


def _coefficient_value(value: object) -> str:
    """Validate one coefficient decimal string."""
    if not isinstance(value, str):
        raise ValueError("toy model coefficients must be decimal strings")
    validate_decimal_string(value)
    return value
