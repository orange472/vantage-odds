"""Artifact manifest contracts."""

from __future__ import annotations

from typing import Any, Literal

from prediction.core.contracts.common import HashValidatedModel, reject_float_values


class EstimatorManifestV1(HashValidatedModel):
    """Estimator identity and hyperparameters stored in an artifact manifest."""

    type: str
    hyperparameters: dict[str, Any]


class FeatureBuilderManifestV1(HashValidatedModel):
    """Feature builder identity stored in an artifact manifest."""

    name: str
    version: str
    config_hash: str


class FeatureSchemaManifestV1(HashValidatedModel):
    """Feature schema summary stored in an artifact manifest."""

    schema_version: Literal["feature_schema.v1"]
    schema_hash: str
    selected_columns: list[str]


class FeatureSelectionManifestV1(HashValidatedModel):
    """Feature selection metadata frozen into an artifact."""

    method: str
    fit_split_ids: list[str]
    selected_columns_hash: str


class PreprocessorManifestV1(HashValidatedModel):
    """Preprocessor metadata frozen into an artifact."""

    type: str
    fitted_params_hash: str


class CalibratorManifestV1(HashValidatedModel):
    """Calibrator metadata frozen into an artifact."""

    type: Literal["identity", "sigmoid_platt", "isotonic"]
    fitted_params_hash: str | None = None


class LabelManifestV1(HashValidatedModel):
    """Label definition metadata stored in an artifact manifest."""

    label_definition: str
    horizon_seconds: int | None = None


class ArtifactDataManifestV1(HashValidatedModel):
    """Training/export data provenance stored in an artifact manifest."""

    engine_contract_version: str
    normalizer_version: str
    export_identity: str
    fixture_identity: str | None = None


class TimeRangeManifestV1(HashValidatedModel):
    """Inclusive-exclusive time range metadata for an artifact split."""

    start_ts_us: int | None = None
    end_ts_us: int | None = None


class ModelArtifactManifestV1(HashValidatedModel):
    """Complete v1 deployable artifact manifest."""

    schema_version: Literal["model_artifact_manifest.v1"] = (
        "model_artifact_manifest.v1"
    )
    artifact_id: str
    created_at: str
    model_family: str
    model_version: str
    estimator: EstimatorManifestV1
    feature_builder: FeatureBuilderManifestV1
    feature_schema: FeatureSchemaManifestV1
    feature_selection: FeatureSelectionManifestV1
    preprocessor: PreprocessorManifestV1
    calibrator: CalibratorManifestV1
    label: LabelManifestV1
    data: ArtifactDataManifestV1
    training_window: TimeRangeManifestV1
    validation_window: TimeRangeManifestV1
    test_window: TimeRangeManifestV1
    metrics_summary: dict[str, Any]
    warnings: list[str]
    code_version: str
    dependency_versions: dict[str, str]
    canonical_hash: str

    def model_post_init(self, __context: Any) -> None:
        """Reject binary floats in free-form canonical-object fields."""
        reject_float_values(self.estimator.hyperparameters, path="hyperparameters")
        reject_float_values(self.metrics_summary, path="metrics_summary")


def manifest_without_hash(**kwargs: object) -> ModelArtifactManifestV1:
    """Build an artifact manifest with a placeholder canonical hash."""
    return ModelArtifactManifestV1.model_validate(
        {**kwargs, "canonical_hash": "0" * 64}
    )
