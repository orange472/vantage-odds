"""Feature schema drift validation tests."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from prediction.core.contracts.common import FeatureLogicalType
from prediction.core.contracts.features import (
    CandidateFeatureFrameV1,
    FeatureFrame,
    FeatureFrameRowV1,
    FeatureMatrixV1,
    FeatureSchemaColumnV1,
    FeatureSchemaV1,
)
from prediction.models.live_spread.feature_builder import (
    build_candidate_frame,
    build_feature_matrix,
    build_feature_schema,
    select_feature_frame,
)
from prediction.pipeline.features.schema import (
    FeatureSchemaValidationError,
    validate_feature_frame,
)
from prediction.pipeline.state.replay import build_context_from_envelopes
from tests.unit.prediction.helpers import golden_request, load_golden_envelopes


def _valid_schema_and_frame():
    context = build_context_from_envelopes(load_golden_envelopes(), golden_request())
    schema = build_feature_schema()
    frame = select_feature_frame(build_candidate_frame(context), schema)
    return schema, frame


def test_feature_schema_validation_accepts_fixture_frame() -> None:
    """The golden selected frame matches the frozen live-spread schema."""
    schema, frame = _valid_schema_and_frame()

    validate_feature_frame(schema, frame)


def test_feature_schema_validation_accepts_nullable_and_category_values() -> None:
    """Valid nullable nulls and category strings pass schema validation."""
    schema, frame = _nullable_category_schema_and_frame()

    validate_feature_frame(schema, frame)


def _nullable_category_schema_and_frame() -> tuple[FeatureSchemaV1, FeatureFrame]:
    """Build a valid schema/frame pair for nullable and category boundaries."""
    columns = _nullable_category_columns()
    schema = FeatureSchemaV1(
        feature_builder_version="builder",
        feature_builder_config_hash="a" * 64,
        feature_selection_method="manual",
        selected_columns=["maybe_null", "team_id"],
        columns=columns,
        canonical_hash="b" * 64,
    )
    return schema, FeatureFrame(
        frame_id="frame",
        model_family="test",
        feature_schema_hash=schema.canonical_hash,
        columns=columns,
        rows=[_nullable_category_row()],
        feature_frame_hash="c" * 64,
    )


def _nullable_category_columns() -> list[FeatureSchemaColumnV1]:
    """Build columns for nullable and category acceptance coverage."""
    return [
        _schema_column("maybe_null", "float", "float64", True),
        _schema_column("team_id", "category", "string", False),
    ]


def _schema_column(
    name: str,
    logical_type: FeatureLogicalType,
    physical_dtype: str,
    nullable: bool,
) -> FeatureSchemaColumnV1:
    """Build one feature schema column for boundary tests."""
    is_category = logical_type == "category"
    return FeatureSchemaColumnV1(
        name=name,
        logical_type=logical_type,
        physical_dtype=physical_dtype,
        nullable=nullable,
        hash_scale=None if is_category else 12,
        missing_policy="category_unknown" if is_category else "impute_constant",
        categorical_policy="allow_unknown_bucket" if is_category else "not_categorical",
        allowed_categories_hash=None,
        provenance_tags=["test"],
    )


def _nullable_category_row() -> FeatureFrameRowV1:
    """Build one valid row for nullable and category acceptance coverage."""
    return FeatureFrameRowV1(
        row_id="row",
        event_id="event",
        market_key="market",
        side_key="home",
        prediction_event_ts_us=10,
        prediction_receive_watermark_us=20,
        feature_event_ts_max_us=10,
        feature_provider_ts_max_us=None,
        feature_received_ts_max_us=20,
        values={"maybe_null": None, "team_id": "123"},
    )


def test_feature_schema_validation_catches_missing_column() -> None:
    """Missing feature values fail before scoring."""
    schema, frame = _valid_schema_and_frame()
    row = frame.rows[0]
    values = dict(row.values)
    values.pop("period")
    bad_frame = frame.model_copy(update={"rows": [row.model_copy(update={"values": values})]})

    with pytest.raises(FeatureSchemaValidationError, match="missing"):
        validate_feature_frame(schema, bad_frame)


def test_feature_schema_validation_catches_extra_column() -> None:
    """Extra feature values fail before scoring."""
    schema, frame = _valid_schema_and_frame()
    row = frame.rows[0]
    values = dict(row.values)
    values["extra"] = "1.000000000000"
    bad_frame = frame.model_copy(update={"rows": [row.model_copy(update={"values": values})]})

    with pytest.raises(FeatureSchemaValidationError, match="extra"):
        validate_feature_frame(schema, bad_frame)


def test_feature_schema_validation_catches_reordered_columns() -> None:
    """Selected feature order is part of the artifact contract."""
    schema, frame = _valid_schema_and_frame()
    bad_frame = frame.model_copy(update={"columns": list(reversed(frame.columns))})

    with pytest.raises(FeatureSchemaValidationError, match="reordered"):
        validate_feature_frame(schema, bad_frame)


def test_feature_schema_validation_catches_wrong_dtype() -> None:
    """Feature values must match declared logical dtypes."""
    schema, frame = _valid_schema_and_frame()
    row = frame.rows[0]
    values = dict(row.values)
    values["period"] = "4"
    bad_frame = frame.model_copy(update={"rows": [row.model_copy(update={"values": values})]})

    with pytest.raises(FeatureSchemaValidationError, match="period: expected int"):
        validate_feature_frame(schema, bad_frame)


def test_feature_schema_validation_catches_wrong_nullability() -> None:
    """Changed nullability is schema drift."""
    schema, frame = _valid_schema_and_frame()
    changed_column = frame.columns[0].model_copy(update={"nullable": True})
    bad_frame = frame.model_copy(
        update={"columns": [changed_column, *frame.columns[1:]]}
    )

    with pytest.raises(FeatureSchemaValidationError, match="nullability"):
        validate_feature_frame(schema, bad_frame)


def test_feature_schema_validation_catches_schema_hash_mismatch() -> None:
    """Feature schema hash drift fails before estimator scoring."""
    schema, frame = _valid_schema_and_frame()
    bad_frame = frame.model_copy(update={"feature_schema_hash": "0" * 64})

    with pytest.raises(FeatureSchemaValidationError, match="schema hash"):
        validate_feature_frame(schema, bad_frame)


def test_feature_schema_validation_catches_frame_column_missing_and_extra() -> None:
    """Frame column set drift fails before row validation."""
    schema, frame = _valid_schema_and_frame()
    missing_frame = frame.model_copy(update={"columns": frame.columns[:-1]})

    with pytest.raises(FeatureSchemaValidationError, match="missing"):
        validate_feature_frame(schema, missing_frame)

    extra_column = frame.columns[0].model_copy(update={"name": "extra_feature"})
    extra_frame = frame.model_copy(update={"columns": [*frame.columns, extra_column]})

    with pytest.raises(FeatureSchemaValidationError, match="extra"):
        validate_feature_frame(schema, extra_frame)


def test_feature_schema_validation_catches_column_name_mismatch() -> None:
    """Schema column names must agree with selected column identity."""
    schema, frame = _valid_schema_and_frame()
    changed_column = schema.columns[0].model_copy(update={"name": "wrong_name"})
    bad_schema = schema.model_copy(
        update={"columns": [changed_column, *schema.columns[1:]]}
    )

    with pytest.raises(FeatureSchemaValidationError, match="column name"):
        validate_feature_frame(bad_schema, frame)


def test_feature_schema_validation_catches_row_value_reordering() -> None:
    """Row value order is part of the selected feature contract."""
    schema, frame = _valid_schema_and_frame()
    row = frame.rows[0]
    reversed_values = dict(reversed(list(row.values.items())))
    bad_frame = frame.model_copy(
        update={"rows": [row.model_copy(update={"values": reversed_values})]}
    )

    with pytest.raises(FeatureSchemaValidationError, match="row values are reordered"):
        validate_feature_frame(schema, bad_frame)


def test_feature_schema_validation_catches_null_and_type_failures() -> None:
    """Value validation fails closed for nulls and logical type mismatches."""
    schema, frame = _valid_schema_and_frame()
    row = frame.rows[0]

    for column_name, value, message in (
        ("score_margin_home", None, "null value forbidden"),
        ("score_margin_home", 1, "expected decimal string"),
        ("is_overtime", "false", "expected bool"),
    ):
        bad_values = {**row.values, column_name: value}
        bad_row = row.model_copy(update={"values": bad_values})
        bad_frame = frame.model_copy(update={"rows": [bad_row]})

        with pytest.raises(FeatureSchemaValidationError, match=message):
            validate_feature_frame(schema, bad_frame)


def test_feature_schema_validation_catches_category_type_failure() -> None:
    """Category values must be strings when schema declares a category."""
    schema, frame = _valid_schema_and_frame()
    category_column = schema.columns[0].model_copy(
        update={
            "logical_type": "category",
            "physical_dtype": "string",
            "missing_policy": "category_unknown",
            "categorical_policy": "allow_unknown_bucket",
        }
    )
    category_schema = schema.model_copy(
        update={"columns": [category_column, *schema.columns[1:]]}
    )
    row = frame.rows[0]
    bad_values = {**row.values, "score_margin_home": 123}
    bad_frame = frame.model_copy(
        update={
            "columns": category_schema.columns,
            "rows": [row.model_copy(update={"values": bad_values})],
        }
    )

    with pytest.raises(FeatureSchemaValidationError, match="expected category"):
        validate_feature_frame(category_schema, bad_frame)


def test_feature_schema_validation_catches_duplicate_validation_inputs() -> None:
    """Validator rejects duplicate schema names even when Pydantic is bypassed."""
    schema, frame = _valid_schema_and_frame()
    bad_schema = schema.model_copy(
        update={
            "selected_columns": [
                schema.selected_columns[0],
                schema.selected_columns[0],
                *schema.selected_columns[2:],
            ]
        }
    )

    with pytest.raises(FeatureSchemaValidationError, match="schema feature columns"):
        validate_feature_frame(bad_schema, frame)


def test_feature_schema_contract_rejects_duplicate_selected_columns() -> None:
    """Frozen schemas cannot repeat selected feature names."""
    schema = build_feature_schema()
    payload = schema.model_dump(mode="python")
    payload["selected_columns"][1] = payload["selected_columns"][0]

    with pytest.raises(ValidationError, match="selected_columns"):
        FeatureSchemaV1.model_validate(payload)


def test_feature_schema_contract_rejects_duplicate_declared_columns() -> None:
    """Frozen schemas cannot repeat declared feature names."""
    schema = build_feature_schema()
    payload = schema.model_dump(mode="python")
    payload["columns"][1]["name"] = payload["columns"][0]["name"]

    with pytest.raises(ValidationError, match="feature schema columns"):
        FeatureSchemaV1.model_validate(payload)


def test_feature_schema_contract_rejects_selected_column_order_drift() -> None:
    """Frozen schemas require selected columns to match declared column order."""
    schema = build_feature_schema()
    payload = schema.model_dump(mode="python")
    payload["selected_columns"] = list(reversed(payload["selected_columns"]))

    with pytest.raises(ValidationError, match="selected_columns"):
        FeatureSchemaV1.model_validate(payload)


def test_candidate_frame_contract_rejects_duplicate_column_names() -> None:
    """Candidate frames cannot collapse duplicate columns into one row key."""
    context = build_context_from_envelopes(load_golden_envelopes(), golden_request())
    candidate = build_candidate_frame(context)
    payload = candidate.model_dump(mode="python")
    payload["columns"][1]["name"] = payload["columns"][0]["name"]

    with pytest.raises(ValidationError, match="candidate columns"):
        CandidateFeatureFrameV1.model_validate(payload)


def test_candidate_frame_contract_rejects_duplicate_row_ids() -> None:
    """Candidate frame rows must have unique identities."""
    context = build_context_from_envelopes(load_golden_envelopes(), golden_request())
    candidate = build_candidate_frame(context)
    payload = candidate.model_dump(mode="python")
    payload["rows"].append(dict(payload["rows"][0]))

    with pytest.raises(ValidationError, match="candidate row ids"):
        CandidateFeatureFrameV1.model_validate(payload)


def test_candidate_frame_contract_rejects_row_value_drift() -> None:
    """Candidate row values must match candidate columns exactly."""
    context = build_context_from_envelopes(load_golden_envelopes(), golden_request())
    candidate = build_candidate_frame(context)
    payload = candidate.model_dump(mode="python")
    payload["rows"][0]["values"].pop("period")

    with pytest.raises(ValidationError, match="candidate row values"):
        CandidateFeatureFrameV1.model_validate(payload)


def test_feature_frame_contract_rejects_duplicate_column_names() -> None:
    """Selected frames cannot carry ambiguous duplicate column names."""
    _, frame = _valid_schema_and_frame()
    payload = frame.model_dump(mode="python")
    payload["columns"][1]["name"] = payload["columns"][0]["name"]

    with pytest.raises(ValidationError, match="feature frame columns"):
        FeatureFrame.model_validate(payload)


def test_feature_frame_contract_rejects_duplicate_row_ids() -> None:
    """Feature frame rows must have stable unique identities."""
    _, frame = _valid_schema_and_frame()
    payload = frame.model_dump(mode="python")
    payload["rows"].append(dict(payload["rows"][0]))

    with pytest.raises(ValidationError, match="row ids"):
        FeatureFrame.model_validate(payload)


def test_feature_frame_contract_rejects_row_value_drift() -> None:
    """Selected row values must match selected columns exactly."""
    _, frame = _valid_schema_and_frame()
    payload = frame.model_dump(mode="python")
    payload["rows"][0]["values"].pop("period")

    with pytest.raises(ValidationError, match="feature row values"):
        FeatureFrame.model_validate(payload)


def test_feature_matrix_contract_rejects_duplicate_names_and_rows() -> None:
    """Feature matrix row and transformed-column identities are unique."""
    schema, frame = _valid_schema_and_frame()
    matrix = build_feature_matrix(frame, schema)
    duplicate_feature_names = matrix.model_dump(mode="python")
    duplicate_feature_names["transformed_feature_names"][1] = (
        duplicate_feature_names["transformed_feature_names"][0]
    )

    with pytest.raises(ValidationError, match="transformed feature names"):
        FeatureMatrixV1.model_validate(duplicate_feature_names)

    duplicate_row_ids = matrix.model_dump(mode="python")
    duplicate_row_ids["row_ids"].append(duplicate_row_ids["row_ids"][0])
    duplicate_row_ids["values"].append(list(duplicate_row_ids["values"][0]))
    duplicate_row_ids["shape"] = (2, len(duplicate_row_ids["transformed_feature_names"]))

    with pytest.raises(ValidationError, match="matrix row ids"):
        FeatureMatrixV1.model_validate(duplicate_row_ids)


def test_feature_matrix_contract_roundtrips_json_shape() -> None:
    """Feature matrix shape survives JSON array roundtrip under strict models."""
    schema, frame = _valid_schema_and_frame()
    matrix = build_feature_matrix(frame, schema)

    roundtripped = FeatureMatrixV1.model_validate_json(matrix.model_dump_json())

    assert roundtripped == matrix


def test_feature_matrix_contract_rejects_shape_and_row_width_drift() -> None:
    """Feature matrices fail closed on inconsistent shapes and row widths."""
    schema, frame = _valid_schema_and_frame()
    matrix = build_feature_matrix(frame, schema)
    bad_shape = matrix.model_dump(mode="python")
    bad_shape["shape"] = (2, len(bad_shape["transformed_feature_names"]))

    with pytest.raises(ValidationError, match="shape"):
        FeatureMatrixV1.model_validate(bad_shape)

    bad_width = matrix.model_dump(mode="python")
    bad_width["values"][0] = bad_width["values"][0][:-1]

    with pytest.raises(ValidationError, match="row width"):
        FeatureMatrixV1.model_validate(bad_width)

    bad_row_ids = matrix.model_dump(mode="python")
    bad_row_ids["values"].append(list(bad_row_ids["values"][0]))
    bad_row_ids["shape"] = (2, len(bad_row_ids["transformed_feature_names"]))

    with pytest.raises(ValidationError, match="row_ids length"):
        FeatureMatrixV1.model_validate(bad_row_ids)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("hash_scale", 6, "hash scale"),
        ("missing_policy", "impute_median", "missing policy"),
        ("categorical_policy", "closed", "categorical policy"),
        ("allowed_categories_hash", "a" * 64, "allowed categories"),
    ],
)
def test_feature_schema_validation_catches_column_metadata_drift(
    field: str,
    value: object,
    message: str,
) -> None:
    """Column metadata is part of the fail-closed feature schema boundary."""
    schema, frame = _valid_schema_and_frame()
    changed_column = frame.columns[0].model_copy(update={field: value})
    bad_frame = frame.model_copy(
        update={"columns": [changed_column, *frame.columns[1:]]}
    )

    with pytest.raises(FeatureSchemaValidationError, match=message):
        validate_feature_frame(schema, bad_frame)


def test_feature_schema_validation_catches_non_decimal_float_value() -> None:
    """Float logical types require decimal-string values."""
    schema, frame = _valid_schema_and_frame()
    row = frame.rows[0]
    values = dict(row.values)
    values["score_margin_home"] = "not-a-decimal"
    bad_frame = frame.model_copy(update={"rows": [row.model_copy(update={"values": values})]})

    with pytest.raises(FeatureSchemaValidationError, match="score_margin_home"):
        validate_feature_frame(schema, bad_frame)
