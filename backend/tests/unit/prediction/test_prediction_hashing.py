"""Tests for prediction canonical hashing."""

from __future__ import annotations

import pytest

from prediction.core.contracts.features import (
    FeatureFrame,
    FeatureFrameRowV1,
    FeatureMatrixV1,
    FeatureSchemaColumnV1,
)
from prediction.core.hashing.canonical import (
    CanonicalHashError,
    canonical_json,
    canonical_sha256,
    quantize_decimal_string,
)


def test_decimal_quantization_uses_round_half_even() -> None:
    """Decimal strings use declared scale and bankers rounding."""
    assert quantize_decimal_string("2.345", 2) == "2.34"
    assert quantize_decimal_string("2.355", 2) == "2.36"
    assert quantize_decimal_string("-0.000", 3) == "0.000"


def test_canonical_hash_is_stable_and_includes_explicit_nulls() -> None:
    """Repeated hashes over the same canonical payload are identical."""
    payload = {"b": "2.345", "a": None}
    assert canonical_json(payload, default_decimal_scale=2) == (
        '{"a":null,"b":"2.34"}'
    )
    assert (
        canonical_sha256(payload, default_decimal_scale=2)
        == "5d6f658b89b674b082956d74349d01fcd58d5d791b89d32eea3e32c7dd5d40cd"
    )


def test_dependency_versions_are_opaque_strings() -> None:
    """Version strings that look numeric must not be decimal-quantized."""
    assert canonical_json({"dependency_versions": {"python": "3.10"}}) == (
        '{"dependency_versions":{"python":"3.10"}}'
    )
    assert canonical_sha256({"dependency_versions": {"python": "3.1"}}) != (
        canonical_sha256({"dependency_versions": {"python": "3.10"}})
    )


def test_feature_matrix_hash_uses_declared_matrix_scale() -> None:
    """FeatureMatrixV1.hash_scale controls matrix value canonicalization."""
    six = FeatureMatrixV1(
        schema_version="feature_matrix.v1",
        matrix_id="m",
        feature_schema_hash="a" * 64,
        preprocessor_version="identity",
        preprocessor_params_hash="b" * 64,
        row_ids=["r"],
        transformed_feature_names=["x"],
        matrix_dtype="float64",
        shape=(1, 1),
        values=[["1.2345674"]],
        hash_scale=6,
        feature_matrix_hash="0" * 64,
    )
    twelve = six.model_copy(update={"hash_scale": 12})
    assert canonical_json(six, self_hash_field="feature_matrix_hash").count(
        "1.234567"
    ) == 1
    assert canonical_sha256(six, self_hash_field="feature_matrix_hash") != (
        canonical_sha256(twelve, self_hash_field="feature_matrix_hash")
    )


def test_category_feature_values_that_look_numeric_are_opaque() -> None:
    """Category row values keep string identity unless a column scale is declared."""
    frame = FeatureFrame(
        frame_id="f",
        model_family="live_spread",
        feature_schema_hash="a" * 64,
        columns=[
            FeatureSchemaColumnV1(
                name="team_id",
                logical_type="category",
                physical_dtype="string",
                nullable=False,
                hash_scale=None,
                missing_policy="category_unknown",
                categorical_policy="allow_unknown_bucket",
                allowed_categories_hash=None,
                provenance_tags=["fixture"],
            )
        ],
        rows=[
            FeatureFrameRowV1(
                row_id="r",
                event_id="e",
                market_key="m",
                side_key="home",
                prediction_event_ts_us=10,
                prediction_receive_watermark_us=20,
                feature_event_ts_max_us=10,
                feature_provider_ts_max_us=None,
                feature_received_ts_max_us=20,
                values={"team_id": "123"},
            )
        ],
        feature_frame_hash="0" * 64,
    )

    payload = canonical_json(frame, self_hash_field="feature_frame_hash")

    assert '"team_id":"123"' in payload
    assert "123.000000000000" not in payload


def test_nested_hash_fields_are_included_in_parent_hash() -> None:
    """Only the declared top-level self hash is excluded."""
    first = {
        "canonical_hash": "0" * 64,
        "nested": {"feature_frame_hash": "1" * 64},
    }
    second = {
        "canonical_hash": "0" * 64,
        "nested": {"feature_frame_hash": "2" * 64},
    }
    assert canonical_sha256(first, self_hash_field="canonical_hash") != (
        canonical_sha256(second, self_hash_field="canonical_hash")
    )


def test_binary_float_inputs_are_rejected() -> None:
    """Hash inputs must not depend on binary float serialization."""
    with pytest.raises(CanonicalHashError, match="binary floats"):
        canonical_sha256({"value": 1.25})
