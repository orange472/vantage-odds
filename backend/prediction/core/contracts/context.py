"""Point-in-time prediction context contracts."""

from __future__ import annotations

from typing import Literal

from pydantic import Field, field_validator

from prediction.core.contracts.common import (
    Grade,
    HashValidatedModel,
    SideRole,
    nullable_decimal_string_field,
    validate_decimal_string,
)


class BookQuoteV1(HashValidatedModel):
    """One point-in-time book quote included in a market state."""

    book_id: str
    outcome_id: str
    side_key: str
    american_odds: int | None = None
    decimal_odds: str | None = nullable_decimal_string_field(hash_scale=6)
    fair_probability: str | None = nullable_decimal_string_field(hash_scale=12)
    quote_event_ts_us: int
    quote_provider_ts_us: int | None = None
    quote_received_ts_us: int
    payload_hash: str
    is_stale: bool
    is_exchange: bool

    @field_validator("decimal_odds", "fair_probability")
    @classmethod
    def _validate_decimal(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_decimal_string(value)


class GameStateV1(HashValidatedModel):
    """Point-in-time game state available at the prediction watermark."""

    status: str
    period: int
    clock_seconds_remaining: int | None = None
    is_overtime: bool
    score_home: int
    score_away: int
    score_margin_home: int
    total_points: int
    possession_team_id: str | None = None
    max_event_ts_us: int
    max_received_ts_us: int


class MarketStateV1(HashValidatedModel):
    """Point-in-time market state available at the prediction watermark."""

    current_home_spread_points: str | None = nullable_decimal_string_field(
        hash_scale=6
    )
    home_cover_threshold_points: str | None = nullable_decimal_string_field(
        hash_scale=6
    )
    latest_quotes: list[BookQuoteV1]
    fair_odds_available: bool
    fair_decimal_odds: dict[str, str] = Field(
        default_factory=dict,
        json_schema_extra={"hash_scale": 6},
    )
    fair_probabilities: dict[str, str] = Field(
        default_factory=dict,
        json_schema_extra={"hash_scale": 12},
    )
    fair_probability_ci_lo: dict[str, str] = Field(
        default_factory=dict,
        json_schema_extra={"hash_scale": 12},
    )
    fair_probability_ci_hi: dict[str, str] = Field(
        default_factory=dict,
        json_schema_extra={"hash_scale": 12},
    )
    book_count: int
    n_complete: int
    n_eff: str | None = nullable_decimal_string_field(hash_scale=12)
    grade: Grade
    grade_score: str | None = nullable_decimal_string_field(hash_scale=12)
    mean_decay: str | None = nullable_decimal_string_field(hash_scale=12)
    stale_book_count: int
    consensus_dispersion: str | None = nullable_decimal_string_field(hash_scale=12)
    market_exclusion_flags: list[str] = Field(default_factory=list)
    is_suspended: bool
    is_ambiguous: bool
    max_event_ts_us: int
    max_received_ts_us: int

    @field_validator(
        "current_home_spread_points",
        "home_cover_threshold_points",
        "n_eff",
        "grade_score",
        "mean_decay",
        "consensus_dispersion",
    )
    @classmethod
    def _validate_nullable_decimal(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_decimal_string(value)

    @field_validator(
        "fair_decimal_odds",
        "fair_probabilities",
        "fair_probability_ci_lo",
        "fair_probability_ci_hi",
    )
    @classmethod
    def _validate_decimal_map(cls, value: dict[str, str]) -> dict[str, str]:
        for decimal_value in value.values():
            validate_decimal_string(decimal_value)
        return value


class StreamingWindowV1(HashValidatedModel):
    """Bounded historical context retained for feature builders."""

    lookback_seconds: int
    pbp_event_hashes: list[str]
    odds_event_hashes: list[str]
    min_event_ts_us: int | None = None
    max_event_ts_us: int | None = None
    max_received_ts_us: int


class StreamingContextV1(HashValidatedModel):
    """Full v1 point-in-time input context for prediction."""

    schema_version: Literal["streaming_context.v1"] = "streaming_context.v1"
    context_id: str
    event_id: str
    sport_key: str
    league: str
    season: str
    season_type: str | None = None
    market_key: str
    market_type: str
    side_key: str
    side_role: SideRole
    line: str | None = nullable_decimal_string_field(hash_scale=6)
    prediction_event_ts_us: int
    prediction_receive_watermark_us: int
    home_team_id: str
    away_team_id: str
    player_ids: list[str] = Field(default_factory=list)
    book_ids: list[str]
    game_state: GameStateV1
    market_state: MarketStateV1
    streaming_window: StreamingWindowV1
    engine_contract_version: str
    normalizer_version: str
    state_builder_version: str
    feature_context_config_hash: str
    max_event_ts_us: int
    max_provider_ts_us: int | None = None
    max_received_ts_us: int
    replay_export_identity: str
    snapshot_hash: str | None = None
    source_payload_hashes: list[str]
    streaming_context_hash: str

    @field_validator("line")
    @classmethod
    def _validate_line(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return validate_decimal_string(value)


def context_without_hash(**kwargs: object) -> StreamingContextV1:
    """Build a context with a placeholder self-hash for later canonicalization."""
    return StreamingContextV1.model_validate(
        {**kwargs, "streaming_context_hash": "0" * 64}
    )
