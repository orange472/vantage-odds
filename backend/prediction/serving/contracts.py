"""Serving request and result contracts."""

from __future__ import annotations

from typing import Literal

from pydantic import field_validator, model_validator

from prediction.core.contracts.common import (
    HashValidatedModel,
    nullable_decimal_string_field,
    validate_decimal_string,
)
from prediction.core.contracts.context import StreamingContextV1
from prediction.core.hashing.canonical import assert_model_hash

_REQUEST_CONTEXT_FIELDS: tuple[tuple[str, str], ...] = (
    ("event_id", "event_id"),
    ("sport_key", "sport_key"),
    ("market_key", "market_key"),
    ("side_key", "side_key"),
    ("line", "line"),
    ("prediction_event_ts_us", "prediction event time"),
    ("prediction_receive_watermark_us", "prediction watermark"),
)


class PredictionRequestV1(HashValidatedModel):
    """Versioned request contract for one prediction."""

    schema_version: Literal["prediction_request.v1"] = "prediction_request.v1"
    request_id: str
    artifact_id: str | None = None
    model_alias: str | None = None
    event_id: str
    sport_key: str
    market_key: str
    side_key: str
    line: str | None = nullable_decimal_string_field(hash_scale=6)
    prediction_event_ts_us: int
    prediction_receive_watermark_us: int
    streaming_context_hash: str | None = None
    streaming_context: StreamingContextV1 | None = None

    @field_validator("line")
    @classmethod
    def _validate_line(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_decimal_string(value)

    @model_validator(mode="after")
    def _validate_request_consistency(self) -> PredictionRequestV1:
        """Bind request selectors and embedded context to one point in time."""
        _validate_model_selector(self.artifact_id, self.model_alias)
        _validate_context_reference(self.streaming_context_hash, self.streaming_context)
        if self.streaming_context is None:
            return self

        _validate_embedded_context_hash(self.streaming_context_hash, self.streaming_context)
        _validate_embedded_context_identity(self, self.streaming_context)
        _validate_embedded_context_watermark(self, self.streaming_context)
        return self


class PredictionResultV1(HashValidatedModel):
    """Versioned prediction result contract."""

    schema_version: Literal["prediction_result.v1"] = "prediction_result.v1"
    request_id: str
    artifact_id: str
    model_family: str
    label_definition: str
    horizon_seconds: int | None = None
    prediction_event_ts_us: int
    prediction_receive_watermark_us: int
    probability: str | None = nullable_decimal_string_field(hash_scale=12)
    predicted_value: str | None = nullable_decimal_string_field(hash_scale=12)
    calibration_type: str
    feature_schema_hash: str
    feature_frame_hash: str
    feature_matrix_hash: str
    feature_event_ts_max_us: int
    feature_received_ts_max_us: int
    warnings: list[str]
    abstention_reason: str | None = None
    prediction_result_hash: str

    @field_validator("probability", "predicted_value")
    @classmethod
    def _validate_decimal(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_decimal_string(value)

    @model_validator(mode="after")
    def _validate_leakage_guards(self) -> PredictionResultV1:
        if self.feature_event_ts_max_us > self.prediction_event_ts_us:
            raise ValueError("feature event timestamp exceeds prediction event time")
        if self.feature_received_ts_max_us > self.prediction_receive_watermark_us:
            raise ValueError("feature receive timestamp exceeds prediction watermark")
        return self


def prediction_result_without_hash(**kwargs: object) -> PredictionResultV1:
    """Build a prediction result with a placeholder self-hash."""
    return PredictionResultV1.model_validate(
        {**kwargs, "prediction_result_hash": "0" * 64}
    )


def _validate_model_selector(artifact_id: str | None, model_alias: str | None) -> None:
    """Require one unambiguous artifact or alias selector."""
    if (artifact_id is None) == (model_alias is None):
        raise ValueError("exactly one of artifact_id or model_alias is required")


def _validate_context_reference(
    streaming_context_hash: str | None,
    streaming_context: StreamingContextV1 | None,
) -> None:
    """Require either a context hash reference or an embedded context."""
    if streaming_context_hash is None and streaming_context is None:
        raise ValueError("streaming_context_hash or streaming_context is required")


def _validate_embedded_context_hash(
    streaming_context_hash: str | None,
    context: StreamingContextV1,
) -> None:
    """Verify embedded context self-hash and optional top-level hash match."""
    assert_model_hash(context, "streaming_context_hash")
    if (
        streaming_context_hash is not None
        and streaming_context_hash != context.streaming_context_hash
    ):
        raise ValueError("streaming_context_hash does not match embedded context")


def _validate_embedded_context_identity(
    request: PredictionRequestV1,
    context: StreamingContextV1,
) -> None:
    """Require embedded context identity fields to match the request."""
    for field_name, label in _REQUEST_CONTEXT_FIELDS:
        if getattr(request, field_name) != getattr(context, field_name):
            raise ValueError(f"request {label} does not match embedded context")


def _validate_embedded_context_watermark(
    request: PredictionRequestV1,
    context: StreamingContextV1,
) -> None:
    """Reject contexts whose folded data exceeds the request receive watermark."""
    if context.max_received_ts_us > request.prediction_receive_watermark_us:
        raise ValueError("embedded context exceeds prediction receive watermark")
