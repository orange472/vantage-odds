"""Fail-closed feature schema validation."""

from __future__ import annotations

from prediction.core.contracts.common import CanonicalScalar, validate_decimal_string
from prediction.core.contracts.features import (
    FeatureFrame,
    FeatureFrameRowV1,
    FeatureSchemaColumnV1,
    FeatureSchemaV1,
)


class FeatureSchemaValidationError(ValueError):
    """Raised when a feature frame drifts from its frozen schema."""


_COLUMN_DRIFT_FIELDS: tuple[tuple[str, str], ...] = (
    ("logical_type", "logical type"),
    ("physical_dtype", "dtype"),
    ("nullable", "nullability"),
    ("hash_scale", "hash scale"),
    ("missing_policy", "missing policy"),
    ("categorical_policy", "categorical policy"),
    ("allowed_categories_hash", "allowed categories"),
)


def validate_feature_frame(schema: FeatureSchemaV1, frame: FeatureFrame) -> None:
    """Validate a selected feature frame against an artifact schema."""
    _validate_schema_hash(schema, frame)
    _validate_column_order(schema, frame)
    _validate_frame_columns(schema, frame)
    _validate_frame_rows(schema, frame)


def _validate_schema_hash(schema: FeatureSchemaV1, frame: FeatureFrame) -> None:
    """Validate a frame's feature schema hash."""
    if frame.feature_schema_hash != schema.canonical_hash:
        raise FeatureSchemaValidationError("feature schema hash mismatch")


def _validate_column_order(schema: FeatureSchemaV1, frame: FeatureFrame) -> None:
    """Validate selected frame column order and identity."""
    schema_names = schema.selected_columns
    frame_names = [column.name for column in frame.columns]
    _require_unique(schema_names, "schema feature columns")
    _require_unique(frame_names, "frame feature columns")
    if frame_names != schema_names:
        if set(frame_names) != set(schema_names):
            missing = sorted(set(schema_names) - set(frame_names))
            extra = sorted(set(frame_names) - set(schema_names))
            raise FeatureSchemaValidationError(
                f"feature columns differ: missing={missing}, extra={extra}"
            )
        raise FeatureSchemaValidationError("feature columns are reordered")


def _validate_frame_columns(schema: FeatureSchemaV1, frame: FeatureFrame) -> None:
    """Validate selected frame column metadata."""
    for expected, actual in zip(schema.columns, frame.columns, strict=True):
        _validate_column(expected, actual)


def _validate_frame_rows(schema: FeatureSchemaV1, frame: FeatureFrame) -> None:
    """Validate selected frame row values."""
    for row in frame.rows:
        _validate_row(schema.columns, row)


def _validate_column(
    expected: FeatureSchemaColumnV1,
    actual: FeatureSchemaColumnV1,
) -> None:
    """Validate one frame column against the frozen schema column."""
    if actual.name != expected.name:
        raise FeatureSchemaValidationError("feature column name mismatch")
    for field_name, label in _COLUMN_DRIFT_FIELDS:
        if getattr(actual, field_name) != getattr(expected, field_name):
            raise FeatureSchemaValidationError(f"{actual.name}: {label} mismatch")


def _validate_row(
    columns: list[FeatureSchemaColumnV1],
    row: FeatureFrameRowV1,
) -> None:
    expected_names = [column.name for column in columns]
    actual_names = list(row.values)
    _require_unique(expected_names, "schema row columns")
    _require_unique(actual_names, "feature row values")
    if actual_names != expected_names:
        if set(actual_names) != set(expected_names):
            missing = sorted(set(expected_names) - set(actual_names))
            extra = sorted(set(actual_names) - set(expected_names))
            raise FeatureSchemaValidationError(
                f"row values differ: missing={missing}, extra={extra}"
            )
        raise FeatureSchemaValidationError("row values are reordered")

    for column in columns:
        _validate_value(column, row.values[column.name])


def _validate_value(column: FeatureSchemaColumnV1, value: CanonicalScalar) -> None:
    """Validate one scalar feature value against its logical type."""
    if value is None:
        _validate_null_value(column)
        return

    _validate_non_null_value(column, value)


def _validate_null_value(column: FeatureSchemaColumnV1) -> None:
    """Validate a null feature value."""
    if not column.nullable:
        raise FeatureSchemaValidationError(f"{column.name}: null value forbidden")


def _validate_non_null_value(
    column: FeatureSchemaColumnV1,
    value: CanonicalScalar,
) -> None:
    """Dispatch non-null value validation by feature logical type."""
    if column.logical_type == "bool":
        _validate_bool_value(column, value)
        return
    if column.logical_type in {"int", "timestamp_us"}:
        _validate_int_value(column, value)
        return
    if column.logical_type == "float":
        _validate_float_value(column, value)
        return
    if column.logical_type == "category":
        _validate_category_value(column, value)
        return
    raise FeatureSchemaValidationError(f"{column.name}: unsupported logical type")


def _validate_bool_value(
    column: FeatureSchemaColumnV1,
    value: CanonicalScalar,
) -> None:
    """Validate a bool feature value."""
    if not isinstance(value, bool):
        raise FeatureSchemaValidationError(f"{column.name}: expected bool")


def _validate_int_value(
    column: FeatureSchemaColumnV1,
    value: CanonicalScalar,
) -> None:
    """Validate an integer-like feature value."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise FeatureSchemaValidationError(f"{column.name}: expected int")


def _validate_float_value(
    column: FeatureSchemaColumnV1,
    value: CanonicalScalar,
) -> None:
    """Validate a decimal-string feature value."""
    if not isinstance(value, str):
        raise FeatureSchemaValidationError(f"{column.name}: expected decimal string")
    try:
        validate_decimal_string(value)
    except ValueError as exc:
        raise FeatureSchemaValidationError(
            f"{column.name}: expected decimal string"
        ) from exc


def _validate_category_value(
    column: FeatureSchemaColumnV1,
    value: CanonicalScalar,
) -> None:
    """Validate a category feature value."""
    if not isinstance(value, str):
        raise FeatureSchemaValidationError(f"{column.name}: expected category")


def _require_unique(values: list[str], label: str) -> None:
    """Reject duplicate feature names in validation inputs."""
    if len(values) != len(set(values)):
        raise FeatureSchemaValidationError(f"{label} must be unique")
