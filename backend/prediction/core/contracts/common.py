"""Shared validation primitives for prediction v1 contracts."""

from __future__ import annotations

import math
import re
from typing import Any, Literal, TypeAlias

from pydantic import BaseModel, ConfigDict, Field, field_validator

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
DECIMAL_STRING_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$")

HashScale: TypeAlias = int | None
CanonicalScalar: TypeAlias = str | int | bool | None
CanonicalValue: TypeAlias = CanonicalScalar | dict[str, Any] | list[Any]
SideRole = Literal["home", "away", "over", "under", "yes", "no"]
Grade = Literal["A", "B", "C", "D", "F"]
FeatureLogicalType = Literal["float", "int", "bool", "category", "timestamp_us"]
MissingPolicy = Literal[
    "error",
    "impute_constant",
    "impute_median",
    "category_unknown",
]
CategoricalPolicy = Literal[
    "closed",
    "allow_unknown_bucket",
    "not_categorical",
]


class PredictionBaseModel(BaseModel):
    """Base class for strict, closed prediction contract validation."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


def decimal_string_field(hash_scale: int | None = None, **kwargs: Any) -> Any:
    """Create a string field carrying canonical hash scale metadata."""
    return Field(json_schema_extra={"hash_scale": hash_scale}, **kwargs)


def nullable_decimal_string_field(hash_scale: int | None = None, **kwargs: Any) -> Any:
    """Create a nullable decimal-string field carrying hash scale metadata."""
    return Field(default=None, json_schema_extra={"hash_scale": hash_scale}, **kwargs)


def validate_sha256(value: str) -> str:
    """Validate a lowercase SHA-256 hex digest."""
    if not SHA256_RE.fullmatch(value):
        raise ValueError("expected lowercase 64-character SHA-256 hex digest")
    return value


def validate_decimal_string(value: str) -> str:
    """Validate decimal strings before Decimal canonicalization."""
    if not DECIMAL_STRING_RE.fullmatch(value):
        raise ValueError("expected decimal string")
    return value


def reject_float_values(value: Any, *, path: str = "value") -> Any:
    """Reject binary floats and non-finite values in hashable contracts."""
    _reject_float_scalar(value, path)
    if isinstance(value, dict):
        _reject_float_mapping(value, path)
    if isinstance(value, list):
        _reject_float_list(value, path)
    return value


def _reject_float_scalar(value: Any, path: str) -> None:
    """Reject one scalar float value."""
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} must not contain NaN or Infinity")
        raise ValueError(f"{path} must not contain binary floats")


def _reject_float_mapping(value: dict[Any, Any], path: str) -> None:
    """Reject float values nested under mapping keys."""
    for key, nested in value.items():
        reject_float_values(nested, path=f"{path}.{key}")


def _reject_float_list(value: list[Any], path: str) -> None:
    """Reject float values nested under list indexes."""
    for index, nested in enumerate(value):
        reject_float_values(nested, path=f"{path}[{index}]")


class HashValidatedModel(PredictionBaseModel):
    """Base class that validates common SHA-256 fields by name."""

    @field_validator(
        "payload_hash",
        "snapshot_hash",
        "feature_context_config_hash",
        "streaming_context_hash",
        "feature_builder_config_hash",
        "context_hash",
        "candidate_feature_frame_hash",
        "canonical_hash",
        "feature_schema_hash",
        "feature_frame_hash",
        "preprocessor_params_hash",
        "feature_matrix_hash",
        "prediction_result_hash",
        "selected_columns_hash",
        "fitted_params_hash",
        "artifact_manifest_hash",
        "prediction_ledger_hash",
        "baseline_config_hash",
        "source_config_hash",
        "decision_hash",
        "market_state_hash",
        "closing_snapshot_hash",
        "allowed_categories_hash",
        mode="before",
        check_fields=False,
    )
    @classmethod
    def _validate_hash(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_sha256(value)

    @field_validator("*", mode="before")
    @classmethod
    def _reject_floats(cls, value: Any) -> Any:
        return reject_float_values(value)
