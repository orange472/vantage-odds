"""Contract-level leakage guard tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from prediction.backtesting.contracts import BacktestPredictionRowV1
from prediction.core.contracts.context import StreamingContextV1
from prediction.core.contracts.features import CandidateFeatureRowV1, FeatureFrameRowV1
from prediction.core.hashing.canonical import model_with_hash
from prediction.pipeline.state.replay import build_context_from_envelopes
from prediction.serving.contracts import PredictionRequestV1, PredictionResultV1
from tests.unit.prediction.helpers import golden_request, load_golden_envelopes


def test_candidate_feature_row_rejects_future_event_time() -> None:
    """Candidate rows cannot use events after the prediction event time."""
    with pytest.raises(ValidationError, match="feature event timestamp"):
        CandidateFeatureRowV1(
            row_id="r",
            event_id="e",
            market_key="m",
            side_key="home",
            prediction_event_ts_us=10,
            prediction_receive_watermark_us=20,
            feature_event_ts_max_us=11,
            feature_provider_ts_max_us=None,
            feature_received_ts_max_us=20,
            values={"x": "1.000000000000"},
        )


def test_candidate_feature_row_rejects_receive_watermark_violation() -> None:
    """Candidate rows cannot use data received after the prediction watermark."""
    with pytest.raises(ValidationError, match="feature receive timestamp"):
        CandidateFeatureRowV1(
            row_id="r",
            event_id="e",
            market_key="m",
            side_key="home",
            prediction_event_ts_us=10,
            prediction_receive_watermark_us=20,
            feature_event_ts_max_us=10,
            feature_provider_ts_max_us=None,
            feature_received_ts_max_us=21,
            values={"x": "1.000000000000"},
        )


def test_feature_frame_row_rejects_future_event_time() -> None:
    """Selected feature rows preserve the event-time leakage guard."""
    with pytest.raises(ValidationError, match="feature event timestamp"):
        FeatureFrameRowV1(
            row_id="r",
            event_id="e",
            market_key="m",
            side_key="home",
            prediction_event_ts_us=10,
            prediction_receive_watermark_us=20,
            feature_event_ts_max_us=11,
            feature_provider_ts_max_us=None,
            feature_received_ts_max_us=20,
            values={"x": "1.000000000000"},
        )


def test_feature_frame_row_rejects_receive_watermark_violation() -> None:
    """Selected feature rows preserve the receive-watermark leakage guard."""
    with pytest.raises(ValidationError, match="feature receive timestamp"):
        FeatureFrameRowV1(
            row_id="r",
            event_id="e",
            market_key="m",
            side_key="home",
            prediction_event_ts_us=10,
            prediction_receive_watermark_us=20,
            feature_event_ts_max_us=10,
            feature_provider_ts_max_us=None,
            feature_received_ts_max_us=21,
            values={"x": "1.000000000000"},
        )


def test_prediction_result_rejects_receive_watermark_violation() -> None:
    """Prediction results cannot report features received after the watermark."""
    with pytest.raises(ValidationError, match="feature receive timestamp"):
        PredictionResultV1(
            request_id="r",
            artifact_id="a",
            model_family="live_spread",
            label_definition="label",
            horizon_seconds=None,
            prediction_event_ts_us=10,
            prediction_receive_watermark_us=20,
            probability="0.500000000000",
            predicted_value=None,
            calibration_type="identity",
            feature_schema_hash="a" * 64,
            feature_frame_hash="b" * 64,
            feature_matrix_hash="c" * 64,
            feature_event_ts_max_us=10,
            feature_received_ts_max_us=21,
            warnings=[],
            abstention_reason=None,
            prediction_result_hash="d" * 64,
        )


def test_prediction_result_rejects_future_event_time() -> None:
    """Prediction results cannot report features from future event time."""
    with pytest.raises(ValidationError, match="feature event timestamp"):
        PredictionResultV1(
            request_id="r",
            artifact_id="a",
            model_family="live_spread",
            label_definition="label",
            horizon_seconds=None,
            prediction_event_ts_us=10,
            prediction_receive_watermark_us=20,
            probability="0.500000000000",
            predicted_value=None,
            calibration_type="identity",
            feature_schema_hash="a" * 64,
            feature_frame_hash="b" * 64,
            feature_matrix_hash="c" * 64,
            feature_event_ts_max_us=11,
            feature_received_ts_max_us=20,
            warnings=[],
            abstention_reason=None,
            prediction_result_hash="d" * 64,
        )


def test_backtest_prediction_row_rejects_receive_watermark_violation() -> None:
    """Backtest rows preserve the same receive-watermark leakage guard."""
    with pytest.raises(ValidationError, match="feature receive timestamp"):
        BacktestPredictionRowV1(
            backtest_run_id="run",
            row_id="row",
            event_id="e",
            market_key="m",
            side_key="home",
            prediction_event_ts_us=10,
            prediction_receive_watermark_us=20,
            streaming_context_hash="a" * 64,
            feature_schema_hash="b" * 64,
            feature_frame_hash="c" * 64,
            feature_matrix_hash="d" * 64,
            prediction_result_hash="e" * 64,
            probability_or_value="0.500000000000",
            market_baseline_value=None,
            label_value=True,
            exclusion_reason=None,
            feature_received_ts_max_us=21,
            label_resolution_received_ts_us=None,
        )


def test_backtest_prediction_row_rejects_label_watermark_leakage() -> None:
    """Resolved labels must be unavailable until after the prediction watermark."""
    with pytest.raises(ValidationError, match="label resolution timestamp"):
        BacktestPredictionRowV1.model_validate(
            {
                **_backtest_row_payload(),
                "label_resolution_received_ts_us": 20,
            }
        )


def test_backtest_prediction_row_requires_resolution_for_included_label() -> None:
    """Included labeled rows must record when the label became available."""
    with pytest.raises(ValidationError, match="included labeled row"):
        BacktestPredictionRowV1.model_validate(
            {
                **_backtest_row_payload(),
                "label_resolution_received_ts_us": None,
            }
        )


def test_prediction_request_requires_exactly_one_model_selector() -> None:
    """Serving requests fail closed on ambiguous artifact selection."""
    context = build_context_from_envelopes(load_golden_envelopes(), golden_request())
    base = _request_payload(context)

    with pytest.raises(ValidationError, match="exactly one"):
        PredictionRequestV1(**{**base, "artifact_id": None, "model_alias": None})
    with pytest.raises(ValidationError, match="exactly one"):
        PredictionRequestV1(
            **{**base, "artifact_id": "artifact", "model_alias": "prod"}
        )


@pytest.mark.parametrize(
    ("overrides", "expected_artifact_id", "expected_model_alias"),
    [
        pytest.param(
            {"artifact_id": "artifact", "model_alias": None, "streaming_context": None},
            "artifact",
            None,
            id="artifact_selector_context_hash_only",
        ),
        pytest.param(
            {"artifact_id": None, "model_alias": "prod", "streaming_context": None},
            None,
            "prod",
            id="alias_selector_context_hash_only",
        ),
        pytest.param(
            {"artifact_id": "artifact", "model_alias": None, "streaming_context_hash": None},
            "artifact",
            None,
            id="artifact_selector_embedded_context_only",
        ),
        pytest.param(
            {"artifact_id": None, "model_alias": "prod", "streaming_context_hash": None},
            None,
            "prod",
            id="alias_selector_embedded_context_only",
        ),
    ],
)
def test_prediction_request_accepts_valid_selector_and_context_modes(
    overrides: dict[str, object],
    expected_artifact_id: str | None,
    expected_model_alias: str | None,
) -> None:
    """Serving requests accept each unambiguous selector and context mode."""
    context = build_context_from_envelopes(load_golden_envelopes(), golden_request())
    request = PredictionRequestV1.model_validate({**_request_payload(context), **overrides})

    assert request.artifact_id == expected_artifact_id
    assert request.model_alias == expected_model_alias
    assert request.streaming_context_hash == overrides.get(
        "streaming_context_hash",
        context.streaming_context_hash,
    )
    assert request.streaming_context == overrides.get("streaming_context", context)


def test_prediction_request_requires_context_reference_or_payload() -> None:
    """Serving requests must name or embed a point-in-time context."""
    context = build_context_from_envelopes(load_golden_envelopes(), golden_request())
    payload = _request_payload(context)

    with pytest.raises(ValidationError, match="streaming_context_hash"):
        PredictionRequestV1(
            **{
                **payload,
                "streaming_context_hash": None,
                "streaming_context": None,
            }
        )


def test_prediction_request_rejects_tampered_embedded_context_hash() -> None:
    """Embedded context self-hash must match all context fields."""
    context = build_context_from_envelopes(load_golden_envelopes(), golden_request())
    tampered_context = context.model_copy(update={"league": "tampered"})

    with pytest.raises(ValidationError, match="streaming_context_hash mismatch"):
        PredictionRequestV1(
            **{
                **_request_payload(context),
                "streaming_context": tampered_context,
            }
        )


def test_prediction_request_rejects_rehashed_context_watermark_violation() -> None:
    """A valid embedded context hash still cannot exceed the request watermark."""
    context = build_context_from_envelopes(load_golden_envelopes(), golden_request())
    late_context = model_with_hash(
        context.model_copy(update={"max_received_ts_us": 10_500_001}),
        "streaming_context_hash",
    )

    with pytest.raises(
        ValidationError,
        match="embedded context exceeds prediction receive watermark",
    ):
        PredictionRequestV1(
            **{
                **_request_payload(context),
                "streaming_context_hash": late_context.streaming_context_hash,
                "streaming_context": late_context,
            }
        )


@pytest.mark.parametrize(
    ("request_overrides", "context_overrides", "expected"),
    [
        pytest.param(
            {"streaming_context_hash": "f" * 64},
            {},
            "streaming_context_hash",
            id="hash_mismatch",
        ),
        pytest.param(
            {"event_id": "other_event"},
            {},
            "event_id",
            id="event_mismatch",
        ),
        pytest.param(
            {"sport_key": "mlb"},
            {},
            "sport_key",
            id="sport_mismatch",
        ),
        pytest.param(
            {"market_key": "other_market"},
            {},
            "market_key",
            id="market_mismatch",
        ),
        pytest.param(
            {"side_key": "away"},
            {},
            "side_key",
            id="side_mismatch",
        ),
        pytest.param(
            {"line": "-5.500000"},
            {},
            "line",
            id="line_mismatch",
        ),
        pytest.param(
            {"prediction_event_ts_us": 10_000_001},
            {},
            "prediction event time",
            id="prediction_time_mismatch",
        ),
        pytest.param(
            {"prediction_receive_watermark_us": 10_500_001},
            {},
            "prediction watermark",
            id="receive_watermark_mismatch",
        ),
    ],
)
def test_prediction_request_rejects_embedded_context_mismatches(
    request_overrides: dict[str, object],
    context_overrides: dict[str, object],
    expected: str,
) -> None:
    """Embedded contexts must match request identity, hash, and watermark."""
    context = build_context_from_envelopes(load_golden_envelopes(), golden_request())
    embedded_context = context.model_copy(update=context_overrides)
    payload = _request_payload(context)

    with pytest.raises(ValidationError, match=expected):
        PredictionRequestV1(
            **{
                **payload,
                **request_overrides,
                "streaming_context": embedded_context,
            }
        )


def _request_payload(context: StreamingContextV1) -> dict[str, object]:
    """Build a valid serving request payload from the golden context."""
    return {
        "request_id": "request",
        "artifact_id": "artifact",
        "model_alias": None,
        "event_id": context.event_id,
        "sport_key": context.sport_key,
        "market_key": context.market_key,
        "side_key": context.side_key,
        "line": context.line,
        "prediction_event_ts_us": context.prediction_event_ts_us,
        "prediction_receive_watermark_us": context.prediction_receive_watermark_us,
        "streaming_context_hash": context.streaming_context_hash,
        "streaming_context": context,
    }


def _backtest_row_payload() -> dict[str, object]:
    """Build a valid included backtest row payload."""
    return {
        "backtest_run_id": "run",
        "row_id": "row",
        "event_id": "e",
        "market_key": "m",
        "side_key": "home",
        "prediction_event_ts_us": 10,
        "prediction_receive_watermark_us": 20,
        "streaming_context_hash": "a" * 64,
        "feature_schema_hash": "b" * 64,
        "feature_frame_hash": "c" * 64,
        "feature_matrix_hash": "d" * 64,
        "prediction_result_hash": "e" * 64,
        "probability_or_value": "0.500000000000",
        "market_baseline_value": None,
        "label_value": True,
        "exclusion_reason": None,
        "feature_received_ts_max_us": 20,
        "label_resolution_received_ts_us": 21,
    }
