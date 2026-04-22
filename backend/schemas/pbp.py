"""PBP schemas: normalized play-by-play events.

These types form the contract between PBP parsers
(e.g. ``parse_pbp_message``) and consumers (PBPStore,
models).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, TypedDict


@dataclass(frozen=True, slots=True, kw_only=True)
class PlayEvent:
    """Provider-agnostic play-by-play event.

    Common fields cover all sports. Sport-specific data
    lives in ``details``, typed per-sport via TypedDicts.
    """

    event_id: str  # universal_id from provider
    provider: str  # "bolt"
    sport: str  # "NBA", "NFL", etc.
    game_label: str  # "Rockets vs Clippers, 2025-12-11, 08"
    timestamp: float  # Unix epoch (receive time)
    period: int  # 1-4 for NBA quarters, 0 if unknown
    clock: str  # "05:32" or ""
    score_home: int
    score_away: int
    play_type: str  # "new_play", "stats", etc.
    description: str  # Human-readable or ""
    stream: int  # 2 or 4 for NBA
    action_id: str  # Provider-side ID, "" if absent
    content_hash: str  # MD5 hex digest for dedup
    details: dict[str, Any] = field(default_factory=dict)


class NBAStream2PlayDetails(TypedDict, total=False):
    """Details for Stream 2 new_play / last_play."""

    is_end_of_period: bool
    raw_state: str


class NBAStream4PlayDetails(TypedDict, total=False):
    """Details for Stream 4 new_play (shot coordinates)."""

    player: str
    team: str
    points: int
    shot_x: int
    shot_y: int
    play_subtype: str
    home_team: str
    away_team: str
    is_game_end: bool
    is_period_score: bool
    game_status: str


class NBAStatsDetails(TypedDict):
    """Details for Stream 2 stats."""

    game: dict[str, int]
    team: dict[str, dict[str, int]]


# -- MLB --


class MLBPlayDetails(TypedDict, total=False):
    """Details for MLB Stream 2 new_play."""

    inning: int
    half: str  # "Top" | "Bottom"
    team: str  # "home" | "away"
    hitter: str  # full_name of current/last batter
    balls: int
    strikes: int
    is_live_at_bat: bool
    last_pitch_type: str  # e.g. "4S Fastball", "Changeup"
    last_pitch_speed: float
    rows_count: int  # number of play events in this update


class MLBStatsDetails(TypedDict):
    """Details for MLB Stream 2 stats."""

    game: dict[str, int]
    team: dict[str, Any]
