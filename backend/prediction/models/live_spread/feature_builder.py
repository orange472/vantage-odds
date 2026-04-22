"""Golden-fixture live-spread feature builder."""

from __future__ import annotations

from dataclasses import dataclass

from prediction.core.contracts.common import CanonicalScalar, FeatureLogicalType
from prediction.core.contracts.context import StreamingContextV1
from prediction.core.contracts.features import (
    CandidateFeatureColumnV1,
    CandidateFeatureFrameV1,
    CandidateFeatureRowV1,
    FeatureFrame,
    FeatureFrameRowV1,
    FeatureMatrixV1,
    FeatureSchemaColumnV1,
    FeatureSchemaV1,
    candidate_frame_without_hash,
    feature_frame_without_hash,
    feature_matrix_without_hash,
    feature_schema_without_hash,
)
from prediction.core.hashing.canonical import canonical_sha256, model_with_hash
from prediction.pipeline.features.schema import validate_feature_frame

MODEL_FAMILY = "live_spread"
FEATURE_BUILDER_VERSION = "live_spread_feature_builder.fixture.v1"
FEATURE_SELECTION_METHOD = "manual_fixture_v1"
FEATURE_BUILDER_CONFIG_HASH = canonical_sha256(
    {
        "model_family": MODEL_FAMILY,
        "features": [
            "score_margin_home",
            "total_points",
            "clock_seconds_remaining",
            "period",
            "is_overtime",
            "home_cover_threshold_points",
            "pregame_home_cover_prior",
        ],
    }
)

SELECTED_COLUMNS = [
    "score_margin_home",
    "total_points",
    "clock_seconds_remaining",
    "period",
    "is_overtime",
    "home_cover_threshold_points",
    "pregame_home_cover_prior",
]


@dataclass(frozen=True, slots=True)
class _CandidateColumnSpec:
    """Static candidate-column metadata owned by the fixture builder."""

    name: str
    logical_type: FeatureLogicalType
    physical_dtype: str
    nullable: bool
    hash_scale: int | None
    provenance_tags: tuple[str, ...]


_CANDIDATE_COLUMN_SPECS = (
    _CandidateColumnSpec(
        "score_margin_home",
        "float",
        "float64",
        False,
        12,
        ("game_state",),
    ),
    _CandidateColumnSpec(
        "total_points",
        "float",
        "float64",
        False,
        12,
        ("game_state",),
    ),
    _CandidateColumnSpec(
        "clock_seconds_remaining",
        "float",
        "float64",
        False,
        12,
        ("game_state",),
    ),
    _CandidateColumnSpec(
        "period",
        "int",
        "int64",
        False,
        None,
        ("game_state",),
    ),
    _CandidateColumnSpec(
        "is_overtime",
        "bool",
        "bool",
        False,
        None,
        ("game_state",),
    ),
    _CandidateColumnSpec(
        "home_cover_threshold_points",
        "float",
        "float64",
        False,
        12,
        ("pregame_market",),
    ),
    _CandidateColumnSpec(
        "pregame_home_cover_prior",
        "float",
        "float64",
        False,
        12,
        ("pregame_market",),
    ),
)


def build_candidate_frame(context: StreamingContextV1) -> CandidateFeatureFrameV1:
    """Build the fixture candidate feature frame from full context."""
    frame = candidate_frame_without_hash(
        frame_id=f"{context.context_id}:candidate:{MODEL_FAMILY}",
        model_family=MODEL_FAMILY,
        feature_builder_version=FEATURE_BUILDER_VERSION,
        feature_builder_config_hash=FEATURE_BUILDER_CONFIG_HASH,
        context_hash=context.streaming_context_hash,
        columns=build_candidate_columns(),
        rows=[_candidate_row(context)],
    )
    return model_with_hash(frame, "candidate_feature_frame_hash")


def build_feature_schema() -> FeatureSchemaV1:
    """Return the frozen fixture selected feature schema."""
    columns = [
        FeatureSchemaColumnV1(
            name=column.name,
            logical_type=column.logical_type,
            physical_dtype=column.physical_dtype,
            nullable=column.nullable,
            hash_scale=column.hash_scale,
            missing_policy="error",
            categorical_policy="not_categorical",
            allowed_categories_hash=None,
            provenance_tags=column.provenance_tags,
        )
        for column in build_candidate_columns()
    ]
    schema = feature_schema_without_hash(
        feature_builder_version=FEATURE_BUILDER_VERSION,
        feature_builder_config_hash=FEATURE_BUILDER_CONFIG_HASH,
        feature_selection_method=FEATURE_SELECTION_METHOD,
        selected_columns=SELECTED_COLUMNS,
        columns=columns,
    )
    return model_with_hash(schema, "canonical_hash")


def build_candidate_columns() -> list[CandidateFeatureColumnV1]:
    """Return candidate column metadata without requiring a context."""
    return [
        CandidateFeatureColumnV1(
            name=spec.name,
            logical_type=spec.logical_type,
            physical_dtype=spec.physical_dtype,
            nullable=spec.nullable,
            hash_scale=spec.hash_scale,
            provenance_tags=list(spec.provenance_tags),
        )
        for spec in _CANDIDATE_COLUMN_SPECS
    ]


def select_feature_frame(
    candidate_frame: CandidateFeatureFrameV1,
    schema: FeatureSchemaV1,
) -> FeatureFrame:
    """Select artifact-frozen feature columns from a candidate frame."""
    rows = [
        FeatureFrameRowV1(
            row_id=row.row_id,
            event_id=row.event_id,
            market_key=row.market_key,
            side_key=row.side_key,
            prediction_event_ts_us=row.prediction_event_ts_us,
            prediction_receive_watermark_us=row.prediction_receive_watermark_us,
            feature_event_ts_max_us=row.feature_event_ts_max_us,
            feature_provider_ts_max_us=row.feature_provider_ts_max_us,
            feature_received_ts_max_us=row.feature_received_ts_max_us,
            values={name: row.values[name] for name in schema.selected_columns},
        )
        for row in candidate_frame.rows
    ]
    frame = feature_frame_without_hash(
        frame_id=candidate_frame.frame_id.replace(":candidate:", ":feature:"),
        model_family=candidate_frame.model_family,
        feature_schema_hash=schema.canonical_hash,
        columns=schema.columns,
        rows=rows,
    )
    frame = model_with_hash(frame, "feature_frame_hash")
    validate_feature_frame(schema, frame)
    return frame


def build_feature_matrix(
    frame: FeatureFrame,
    schema: FeatureSchemaV1,
) -> FeatureMatrixV1:
    """Transform a validated selected feature frame into a float64 matrix."""
    validate_feature_frame(schema, frame)
    matrix_values = [_matrix_row(row, schema.columns) for row in frame.rows]
    matrix = feature_matrix_without_hash(
        matrix_id=frame.frame_id.replace(":feature:", ":matrix:"),
        feature_schema_hash=schema.canonical_hash,
        preprocessor_version="identity_float64.fixture.v1",
        preprocessor_params_hash=canonical_sha256({"type": "identity_float64"}),
        row_ids=[row.row_id for row in frame.rows],
        transformed_feature_names=schema.selected_columns,
        matrix_dtype="float64",
        shape=(len(matrix_values), len(schema.selected_columns)),
        values=matrix_values,
        hash_scale=12,
    )
    return model_with_hash(matrix, "feature_matrix_hash")


def _candidate_row(context: StreamingContextV1) -> CandidateFeatureRowV1:
    """Build the single fixture row with point-in-time provenance."""
    return CandidateFeatureRowV1(
        row_id=f"{context.context_id}:row:home",
        event_id=context.event_id,
        market_key=context.market_key,
        side_key=context.side_key,
        prediction_event_ts_us=context.prediction_event_ts_us,
        prediction_receive_watermark_us=context.prediction_receive_watermark_us,
        feature_event_ts_max_us=context.max_event_ts_us,
        feature_provider_ts_max_us=context.max_provider_ts_us,
        feature_received_ts_max_us=context.max_received_ts_us,
        values=_feature_values(context),
    )


def _feature_values(context: StreamingContextV1) -> dict[str, CanonicalScalar]:
    """Extract live-spread fixture candidate values from context."""
    game = context.game_state
    market = context.market_state
    threshold = market.home_cover_threshold_points
    if threshold is None:
        raise ValueError("home_cover_threshold_points is required")
    if game.clock_seconds_remaining is None:
        raise ValueError("clock_seconds_remaining is required")
    return {
        "score_margin_home": f"{game.score_margin_home:.12f}",
        "total_points": f"{game.total_points:.12f}",
        "clock_seconds_remaining": f"{game.clock_seconds_remaining:.12f}",
        "period": game.period,
        "is_overtime": game.is_overtime,
        "home_cover_threshold_points": threshold,
        "pregame_home_cover_prior": "0.500000000000",
    }


def _matrix_row(
    row: FeatureFrameRowV1,
    columns: list[FeatureSchemaColumnV1],
) -> list[str]:
    """Project one selected feature row into matrix cell strings."""
    return [_matrix_cell(row.values[column.name], column) for column in columns]


def _matrix_cell(value: CanonicalScalar, column: FeatureSchemaColumnV1) -> str:
    """Convert one canonical scalar into an identity float64 cell."""
    if isinstance(value, bool):
        return "1.000000000000" if value else "0.000000000000"
    if isinstance(value, int):
        return f"{value:.12f}"
    if isinstance(value, str):
        return value
    raise ValueError(f"unsupported matrix value for {column.name}")
