"""Feature frame, schema, and matrix contracts."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator, model_validator

from prediction.core.contracts.common import (
    CanonicalScalar,
    CategoricalPolicy,
    FeatureLogicalType,
    HashValidatedModel,
    MissingPolicy,
    validate_decimal_string,
)


class CandidateFeatureColumnV1(HashValidatedModel):
    """Metadata for one model-family candidate feature column."""

    name: str
    logical_type: FeatureLogicalType
    physical_dtype: str
    nullable: bool
    hash_scale: int | None = None
    provenance_tags: list[str]


class CandidateFeatureRowV1(HashValidatedModel):
    """One point-in-time candidate feature row."""

    row_id: str
    event_id: str
    market_key: str
    side_key: str
    prediction_event_ts_us: int
    prediction_receive_watermark_us: int
    feature_event_ts_max_us: int
    feature_provider_ts_max_us: int | None = None
    feature_received_ts_max_us: int
    values: dict[str, CanonicalScalar]

    @model_validator(mode="after")
    def _validate_leakage_guards(self) -> CandidateFeatureRowV1:
        if self.feature_event_ts_max_us > self.prediction_event_ts_us:
            raise ValueError("feature event timestamp exceeds prediction event time")
        if self.feature_received_ts_max_us > self.prediction_receive_watermark_us:
            raise ValueError("feature receive timestamp exceeds prediction watermark")
        return self


class CandidateFeatureFrameV1(HashValidatedModel):
    """Pre-selection feature table emitted by a model-family feature builder."""

    schema_version: Literal["candidate_feature_frame.v1"] = (
        "candidate_feature_frame.v1"
    )
    frame_id: str
    model_family: str
    feature_builder_version: str
    feature_builder_config_hash: str
    context_hash: str
    columns: list[CandidateFeatureColumnV1]
    rows: list[CandidateFeatureRowV1]
    candidate_feature_frame_hash: str

    @model_validator(mode="after")
    def _validate_row_keys(self) -> CandidateFeatureFrameV1:
        names = [column.name for column in self.columns]
        _ensure_unique(names, "candidate columns")
        _ensure_unique([row.row_id for row in self.rows], "candidate row ids")
        for row in self.rows:
            if list(row.values) != names:
                raise ValueError(
                    "candidate row values must match declared columns in order"
                )
        return self


class FeatureSchemaColumnV1(HashValidatedModel):
    """Frozen selected feature schema metadata for one column."""

    name: str
    logical_type: FeatureLogicalType
    physical_dtype: str
    nullable: bool
    hash_scale: int | None = None
    missing_policy: MissingPolicy
    categorical_policy: CategoricalPolicy
    allowed_categories_hash: str | None = None
    provenance_tags: list[str]


class FeatureSchemaV1(HashValidatedModel):
    """Artifact-persisted selected feature schema."""

    schema_version: Literal["feature_schema.v1"] = "feature_schema.v1"
    feature_builder_version: str
    feature_builder_config_hash: str
    feature_selection_method: str
    selected_columns: list[str]
    columns: list[FeatureSchemaColumnV1]
    canonical_hash: str

    @model_validator(mode="after")
    def _validate_selected_columns(self) -> FeatureSchemaV1:
        names = [column.name for column in self.columns]
        _ensure_unique(self.selected_columns, "selected_columns")
        _ensure_unique(names, "feature schema columns")
        if names != self.selected_columns:
            raise ValueError("selected_columns must match columns in order")
        return self


class FeatureFrameRowV1(HashValidatedModel):
    """One selected feature row before preprocessing."""

    row_id: str
    event_id: str
    market_key: str
    side_key: str
    prediction_event_ts_us: int
    prediction_receive_watermark_us: int
    feature_event_ts_max_us: int
    feature_provider_ts_max_us: int | None = None
    feature_received_ts_max_us: int
    values: dict[str, CanonicalScalar]

    @model_validator(mode="after")
    def _validate_leakage_guards(self) -> FeatureFrameRowV1:
        if self.feature_event_ts_max_us > self.prediction_event_ts_us:
            raise ValueError("feature event timestamp exceeds prediction event time")
        if self.feature_received_ts_max_us > self.prediction_receive_watermark_us:
            raise ValueError("feature receive timestamp exceeds prediction watermark")
        return self


class FeatureFrame(HashValidatedModel):
    """Selected, schema-frozen feature frame consumed by artifacts."""

    schema_version: Literal["feature_frame.v1"] = "feature_frame.v1"
    frame_id: str
    model_family: str
    feature_schema_hash: str
    columns: list[FeatureSchemaColumnV1]
    rows: list[FeatureFrameRowV1]
    feature_frame_hash: str

    @model_validator(mode="after")
    def _validate_row_keys(self) -> FeatureFrame:
        names = [column.name for column in self.columns]
        _ensure_unique(names, "feature frame columns")
        _ensure_unique([row.row_id for row in self.rows], "feature frame row ids")
        for row in self.rows:
            if list(row.values) != names:
                raise ValueError(
                    "feature row values must match declared columns in order"
                )
        return self


class FeatureMatrixV1(HashValidatedModel):
    """Numeric post-transform matrix consumed by a scorer."""

    schema_version: Literal["feature_matrix.v1"] = "feature_matrix.v1"
    matrix_id: str
    feature_schema_hash: str
    preprocessor_version: str
    preprocessor_params_hash: str
    row_ids: list[str]
    transformed_feature_names: list[str]
    matrix_dtype: Literal["float64"] = "float64"
    shape: tuple[int, int]
    values: list[list[str]]
    hash_scale: int = Field(default=12)
    feature_matrix_hash: str

    @field_validator("shape", mode="before")
    @classmethod
    def _coerce_json_shape(cls, value: object) -> object:
        """Accept JSON array shape values while keeping tuple internals."""
        if isinstance(value, list) and len(value) == 2:
            if all(isinstance(item, int) and not isinstance(item, bool) for item in value):
                return tuple(value)
        return value

    @field_validator("values")
    @classmethod
    def _validate_matrix_values(cls, values: list[list[str]]) -> list[list[str]]:
        for row in values:
            for value in row:
                validate_decimal_string(value)
        return values

    @model_validator(mode="after")
    def _validate_shape(self) -> FeatureMatrixV1:
        _ensure_unique(self.row_ids, "matrix row ids")
        _ensure_unique(
            self.transformed_feature_names,
            "transformed feature names",
        )
        if self.shape != (len(self.values), len(self.transformed_feature_names)):
            raise ValueError("feature matrix shape does not match values")
        if len(self.row_ids) != self.shape[0]:
            raise ValueError("row_ids length does not match matrix rows")
        for row in self.values:
            if len(row) != self.shape[1]:
                raise ValueError("matrix row width does not match shape")
        return self


def feature_schema_without_hash(**kwargs: object) -> FeatureSchemaV1:
    """Build a feature schema with a placeholder canonical hash."""
    return FeatureSchemaV1.model_validate({**kwargs, "canonical_hash": "0" * 64})


def candidate_frame_without_hash(**kwargs: object) -> CandidateFeatureFrameV1:
    """Build a candidate frame with a placeholder self-hash."""
    return CandidateFeatureFrameV1.model_validate(
        {**kwargs, "candidate_feature_frame_hash": "0" * 64}
    )


def feature_frame_without_hash(**kwargs: object) -> FeatureFrame:
    """Build a feature frame with a placeholder self-hash."""
    return FeatureFrame.model_validate({**kwargs, "feature_frame_hash": "0" * 64})


def feature_matrix_without_hash(**kwargs: object) -> FeatureMatrixV1:
    """Build a feature matrix with a placeholder self-hash."""
    return FeatureMatrixV1.model_validate({**kwargs, "feature_matrix_hash": "0" * 64})


def decimal_feature(value: str) -> str:
    """Validate and return a decimal-string feature value."""
    return validate_decimal_string(value)


def _ensure_unique(values: list[str], label: str) -> None:
    """Reject duplicate ordered identifiers in schema-bearing contracts."""
    if len(values) != len(set(values)):
        raise ValueError(f"{label} must be unique")
