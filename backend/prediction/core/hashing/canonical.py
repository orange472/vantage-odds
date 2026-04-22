"""Canonical JSON serialization and SHA-256 hashing."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel

from prediction.core.contracts.common import DECIMAL_STRING_RE

FIELD_HASH_SCALES: dict[str, int] = {
    "line": 6,
    "current_home_spread_points": 6,
    "home_cover_threshold_points": 6,
    "decimal_odds": 6,
    "offered_decimal_odds": 6,
    "fair_odds": 6,
    "odds": 6,
    "fair_probability": 12,
    "probability": 12,
    "predicted_value": 12,
    "probability_or_value": 12,
    "market_baseline_value": 12,
    "label_value": 12,
    "n_eff": 12,
    "grade_score": 12,
    "mean_decay": 12,
    "consensus_dispersion": 12,
    "min_ev": 12,
    "min_n_eff": 12,
    "min_grade_score": 12,
    "min_freshness_score": 12,
    "kelly_fraction": 12,
    "max_stake_fraction": 12,
    "ev": 12,
    "full_kelly_fraction": 12,
    "stake_fraction": 12,
    "log_loss": 12,
    "brier_score": 12,
    "expected_calibration_error": 12,
    "coverage": 12,
    "metric": 12,
    "roi": 12,
    "flat_stake_roi": 12,
    "stake_weighted_roi": 12,
    "avg_ev": 12,
    "avg_stake_fraction": 12,
    "clv": 12,
    "clv_coverage": 12,
    "max_drawdown": 12,
    "pnl_flat_stake": 12,
    "pnl_stake_weighted": 12,
    "closing_decimal_odds": 6,
    "bin_lower": 12,
    "bin_upper": 12,
    "avg_prediction": 12,
    "empirical_rate": 12,
}

MAP_VALUE_HASH_SCALES: dict[str, int] = {
    "fair_decimal_odds": 6,
    "fair_probabilities": 12,
    "fair_probability_ci_lo": 12,
    "fair_probability_ci_hi": 12,
    "prediction_schedule": 12,
    "metrics_summary": 12,
}


class CanonicalHashError(ValueError):
    """Raised when a value cannot be canonically serialized."""


_UNHANDLED = object()


def quantize_decimal_string(value: str, scale: int) -> str:
    """Quantize a decimal string using round-half-even and fixed scale."""
    try:
        decimal = Decimal(value)
    except InvalidOperation as exc:
        raise CanonicalHashError(f"invalid decimal string: {value}") from exc
    if not decimal.is_finite():
        raise CanonicalHashError("decimal value must be finite")

    quantum = Decimal("1").scaleb(-scale)
    quantized = decimal.quantize(quantum, rounding=ROUND_HALF_EVEN)
    if quantized == 0:
        quantized = abs(quantized)
    if scale == 0:
        return format(quantized, "f").split(".")[0]
    return f"{quantized:.{scale}f}"


def canonical_json(
    value: Any,
    *,
    self_hash_field: str | None = None,
    default_decimal_scale: int | None = None,
    scale_by_path: Mapping[tuple[str, ...], int] | None = None,
) -> str:
    """Return deterministic compact JSON for a contract value."""
    plain = _to_plain(
        value,
        path=(),
        self_hash_field=self_hash_field,
        default_decimal_scale=default_decimal_scale,
        scale_by_path=scale_by_path or {},
    )
    return json.dumps(
        plain,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
        sort_keys=True,
    )


def canonical_bytes(
    value: Any,
    *,
    self_hash_field: str | None = None,
    default_decimal_scale: int | None = None,
    scale_by_path: Mapping[tuple[str, ...], int] | None = None,
) -> bytes:
    """Return UTF-8 canonical JSON bytes."""
    return canonical_json(
        value,
        self_hash_field=self_hash_field,
        default_decimal_scale=default_decimal_scale,
        scale_by_path=scale_by_path,
    ).encode("utf-8")


def canonical_sha256(
    value: Any,
    *,
    self_hash_field: str | None = None,
    default_decimal_scale: int | None = None,
    scale_by_path: Mapping[tuple[str, ...], int] | None = None,
) -> str:
    """Return SHA-256 over canonical JSON bytes."""
    return hashlib.sha256(
        canonical_bytes(
            value,
            self_hash_field=self_hash_field,
            default_decimal_scale=default_decimal_scale,
            scale_by_path=scale_by_path,
        )
    ).hexdigest()


def model_with_hash(model: BaseModel, self_hash_field: str) -> Any:
    """Return a model copy whose declared self-hash matches canonical JSON."""
    digest = canonical_sha256(model, self_hash_field=self_hash_field)
    return model.model_copy(update={self_hash_field: digest})


def assert_model_hash(model: BaseModel, self_hash_field: str) -> None:
    """Validate a model's declared self-hash against canonical JSON."""
    actual = getattr(model, self_hash_field)
    expected = canonical_sha256(model, self_hash_field=self_hash_field)
    if actual != expected:
        raise CanonicalHashError(
            f"{self_hash_field} mismatch: expected {expected}, got {actual}"
        )


def _to_plain(
    value: Any,
    *,
    path: tuple[str, ...],
    self_hash_field: str | None,
    default_decimal_scale: int | None,
    scale_by_path: Mapping[tuple[str, ...], int],
) -> Any:
    composite = _composite_to_plain(
        value,
        path=path,
        self_hash_field=self_hash_field,
        default_decimal_scale=default_decimal_scale,
        scale_by_path=scale_by_path,
    )
    if composite is not _UNHANDLED:
        return composite

    scalar = _scalar_to_plain(
        value,
        path=path,
        default_decimal_scale=default_decimal_scale,
        scale_by_path=scale_by_path,
    )
    if scalar is not _UNHANDLED:
        return scalar
    raise CanonicalHashError(f"unsupported canonical value type: {type(value)!r}")


def _composite_to_plain(
    value: Any,
    *,
    path: tuple[str, ...],
    self_hash_field: str | None,
    default_decimal_scale: int | None,
    scale_by_path: Mapping[tuple[str, ...], int],
) -> Any:
    """Serialize composite values or return the unhandled sentinel."""
    if isinstance(value, BaseModel):
        return _model_to_plain(
            value,
            path=path,
            self_hash_field=self_hash_field,
            default_decimal_scale=default_decimal_scale,
            scale_by_path=scale_by_path,
        )
    if isinstance(value, Mapping):
        return _mapping_to_plain(
            value,
            path=path,
            default_decimal_scale=default_decimal_scale,
            scale_by_path=scale_by_path,
        )
    sequence = _canonical_sequence(value)
    if sequence is not None:
        return _sequence_to_plain(
            sequence,
            path=path,
            default_decimal_scale=default_decimal_scale,
            scale_by_path=scale_by_path,
        )
    return _UNHANDLED


def _scalar_to_plain(
    value: Any,
    *,
    path: tuple[str, ...],
    default_decimal_scale: int | None,
    scale_by_path: Mapping[tuple[str, ...], int],
) -> Any:
    """Serialize scalar values or return the unhandled sentinel."""
    if isinstance(value, str):
        return _string_to_plain(
            value,
            path=path,
            default_decimal_scale=default_decimal_scale,
            scale_by_path=scale_by_path,
        )
    if _is_plain_scalar(value):
        return value
    if isinstance(value, Decimal):
        return _decimal_to_plain(
            value,
            path=path,
            default_decimal_scale=default_decimal_scale,
            scale_by_path=scale_by_path,
        )
    if isinstance(value, float):
        raise CanonicalHashError("binary floats are not canonical hash inputs")
    return _UNHANDLED


def _canonical_sequence(value: Any) -> Sequence[Any] | None:
    """Return a canonical sequence view for supported sequence inputs."""
    if isinstance(value, tuple):
        return list(value)
    if isinstance(value, list):
        return value
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        return value
    return None


def _is_plain_scalar(value: Any) -> bool:
    """Return true for scalar JSON values that need no conversion."""
    return value is None or isinstance(value, bool) or isinstance(value, int)


def _model_to_plain(
    value: BaseModel,
    *,
    path: tuple[str, ...],
    self_hash_field: str | None,
    default_decimal_scale: int | None,
    scale_by_path: Mapping[tuple[str, ...], int],
) -> Any:
    """Dump a Pydantic model and remove the active self-hash field."""
    data = value.model_dump(mode="python")
    scales = _model_scale_overrides(data, path, scale_by_path)
    if self_hash_field is not None:
        data.pop(self_hash_field, None)
    return _to_plain(
        data,
        path=path,
        self_hash_field=None,
        default_decimal_scale=default_decimal_scale,
        scale_by_path=scales,
    )


def _mapping_to_plain(
    value: Mapping[Any, Any],
    *,
    path: tuple[str, ...],
    default_decimal_scale: int | None,
    scale_by_path: Mapping[tuple[str, ...], int],
) -> dict[str, Any]:
    """Serialize mappings with sorted string keys."""
    result: dict[str, Any] = {}
    for key in sorted(value):
        if not isinstance(key, str):
            raise CanonicalHashError("object keys must be strings")
        result[key] = _to_plain(
            value[key],
            path=(*path, key),
            self_hash_field=None,
            default_decimal_scale=default_decimal_scale,
            scale_by_path=scale_by_path,
        )
    return result


def _sequence_to_plain(
    value: Sequence[Any],
    *,
    path: tuple[str, ...],
    default_decimal_scale: int | None,
    scale_by_path: Mapping[tuple[str, ...], int],
) -> list[Any]:
    """Serialize ordered sequence values without reordering rows."""
    return [
        _to_plain(
            item,
            path=(*path, str(index)),
            self_hash_field=None,
            default_decimal_scale=default_decimal_scale,
            scale_by_path=scale_by_path,
        )
        for index, item in enumerate(value)
    ]


def _string_to_plain(
    value: str,
    *,
    path: tuple[str, ...],
    default_decimal_scale: int | None,
    scale_by_path: Mapping[tuple[str, ...], int],
) -> str:
    """Quantize decimal-looking strings when a hash scale is declared."""
    scale = _hash_scale_for_path(path, default_decimal_scale, scale_by_path)
    if scale is not None and DECIMAL_STRING_RE.fullmatch(value):
        return quantize_decimal_string(value, scale)
    return value


def _decimal_to_plain(
    value: Decimal,
    *,
    path: tuple[str, ...],
    default_decimal_scale: int | None,
    scale_by_path: Mapping[tuple[str, ...], int],
) -> str:
    """Quantize Decimal inputs only when the path declares a scale."""
    scale = _hash_scale_for_path(path, default_decimal_scale, scale_by_path)
    if scale is None:
        raise CanonicalHashError("Decimal values require a declared hash scale")
    return quantize_decimal_string(format(value, "f"), scale)


def _hash_scale_for_path(
    path: tuple[str, ...],
    default_decimal_scale: int | None,
    scale_by_path: Mapping[tuple[str, ...], int],
) -> int | None:
    prefix_scale = _scale_for_prefix(path, scale_by_path)
    if prefix_scale is not None:
        return prefix_scale
    if not path:
        return default_decimal_scale
    field_scale = FIELD_HASH_SCALES.get(path[-1])
    if field_scale is not None:
        return field_scale
    map_scale = _map_value_scale(path)
    return default_decimal_scale if map_scale is None else map_scale


def _scale_for_prefix(
    path: tuple[str, ...],
    scale_by_path: Mapping[tuple[str, ...], int],
) -> int | None:
    """Return an explicit scale override for the first matching prefix."""
    for prefix, scale in scale_by_path.items():
        if path[: len(prefix)] == prefix:
            return scale
    return None


def _map_value_scale(path: tuple[str, ...]) -> int | None:
    """Return a map-value scale inherited from a decimal map ancestor."""
    for ancestor in reversed(path[:-1]):
        if ancestor in MAP_VALUE_HASH_SCALES:
            return MAP_VALUE_HASH_SCALES[ancestor]
    return None


def _model_scale_overrides(
    data: dict[str, Any],
    path: tuple[str, ...],
    scale_by_path: Mapping[tuple[str, ...], int],
) -> dict[tuple[str, ...], int]:
    """Collect schema-declared hash scales for nested model values."""
    overrides = dict(scale_by_path)
    _add_matrix_scale_override(overrides, data, path)
    _add_row_value_scale_overrides(overrides, data, path)
    return overrides


def _add_matrix_scale_override(
    overrides: dict[tuple[str, ...], int],
    data: dict[str, Any],
    path: tuple[str, ...],
) -> None:
    """Apply a FeatureMatrixV1-wide value scale when present."""
    matrix_scale = data.get("hash_scale")
    if isinstance(matrix_scale, int) and "values" in data:
        overrides[(*path, "values")] = matrix_scale


def _add_row_value_scale_overrides(
    overrides: dict[tuple[str, ...], int],
    data: dict[str, Any],
    path: tuple[str, ...],
) -> None:
    """Apply per-column scales to candidate and selected feature row values."""
    column_scales = _column_hash_scales(data.get("columns"))
    rows = data.get("rows")
    if not column_scales or not isinstance(rows, list):
        return

    for row_index, values in _row_values_by_index(rows):
        _add_value_scale_overrides(overrides, path, row_index, values, column_scales)


def _row_values_by_index(rows: list[Any]) -> list[tuple[int, dict[str, Any]]]:
    """Return row indexes with values mappings for schema-bearing models."""
    indexed: list[tuple[int, dict[str, Any]]] = []
    for row_index, row in enumerate(rows):
        values = _row_values(row)
        if values is not None:
            indexed.append((row_index, values))
    return indexed


def _add_value_scale_overrides(
    overrides: dict[tuple[str, ...], int],
    path: tuple[str, ...],
    row_index: int,
    values: dict[str, Any],
    column_scales: dict[str, int],
) -> None:
    """Add per-column hash scales for one row values mapping."""
    for name, scale in column_scales.items():
        if name in values:
            overrides[(*path, "rows", str(row_index), "values", name)] = scale


def _column_hash_scales(columns: Any) -> dict[str, int]:
    """Return declared integer hash scales by column name."""
    if not isinstance(columns, list):
        return {}
    scales: dict[str, int] = {}
    for column in columns:
        if not isinstance(column, dict):
            continue
        name = column.get("name")
        scale = column.get("hash_scale")
        if isinstance(name, str) and isinstance(scale, int):
            scales[name] = scale
    return scales


def _row_values(row: Any) -> dict[str, Any] | None:
    """Return a feature row's values mapping when it is available."""
    if not isinstance(row, dict):
        return None
    values = row.get("values")
    if not isinstance(values, dict):
        return None
    return values
