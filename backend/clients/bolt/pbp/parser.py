"""Parse Bolt PBP WebSocket messages into PlayEvent objects.

Mirrors ``parse_bolt_message`` for odds: converts raw
provider JSON into normalized, typed events. Sport dispatch
via ``league`` field.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

from schemas.pbp import (
    MLBPlayDetails,
    MLBStatsDetails,
    NBAStatsDetails,
    NBAStream2PlayDetails,
    NBAStream4PlayDetails,
    PlayEvent,
)

_QUARTER_SECONDS = 720  # 12 min per NBA quarter

# Actions that produce PlayEvents (skip connected, error, ping, etc.)
_VALID_ACTIONS = frozenset({"new_play", "stats", "current_state", "last_play"})


def parse_pbp_message(msg: dict[str, Any], ts: float) -> list[PlayEvent]:
    """Convert raw Bolt PBP message to PlayEvents.

    Returns empty list for non-play messages (connected,
    error, ping, subscription_updated) or unsupported
    sports.
    """
    action = msg.get("action", "")
    if action not in _VALID_ACTIONS:
        return []
    if not msg.get("universal_id"):
        return []

    league = msg.get("league", "")
    if league == "NBA":
        return _parse_nba(msg, ts)
    if league == "MLB":
        return _parse_mlb(msg, ts)
    return []


# -- NBA parsing --


def _parse_nba(raw: dict[str, Any], ts: float) -> list[PlayEvent]:
    """Dispatch NBA message by (stream, action)."""
    stream = raw.get("stream", 0)
    action = raw.get("action", "")

    if action == "stats" and stream == 2:
        return _nba_stats(raw, ts)
    if stream == 2:
        return _nba_stream2(raw, ts)
    if stream == 4:
        return _nba_stream4(raw, ts)
    return []


def _nba_stream2(raw: dict[str, Any], ts: float) -> list[PlayEvent]:
    """Stream 2: play archives with clock/description."""
    play_info = raw.get("play_info", [])
    if not isinstance(play_info, list):
        return []

    score = raw.get("score", {})
    event_id = raw.get("universal_id", "")
    game_label = raw.get("event", "")
    state = raw.get("state", "")
    action = raw.get("action", "")
    stream = raw.get("stream", 2)

    events: list[PlayEvent] = []
    for info in play_info:
        clock = info.get("clock", "")
        desc = info.get("description", "")
        is_eop = info.get("isEndOfPeriod", False)

        details: NBAStream2PlayDetails = {}
        if is_eop:
            details["is_end_of_period"] = True
        if state:
            details["raw_state"] = state

        events.append(
            PlayEvent(
                event_id=event_id,
                provider="bolt",
                sport="NBA",
                game_label=game_label,
                timestamp=ts,
                period=0,
                clock=clock,
                score_home=score.get("home", 0),
                score_away=score.get("away", 0),
                play_type=action,
                description=desc,
                stream=stream,
                action_id=raw.get("action_id", ""),
                content_hash=_content_hash(event_id, stream, action, clock, desc),
                details=dict(details),
            )
        )
    return events


def _nba_stream4(raw: dict[str, Any], ts: float) -> list[PlayEvent]:
    """Stream 4: real-time plays with shot coordinates."""
    play_info = raw.get("play_info", [])
    if not isinstance(play_info, list):
        return []

    score = raw.get("score", {})
    event_id = raw.get("universal_id", "")
    game_label = raw.get("event", "")
    home_team = raw.get("home", "")
    away_team = raw.get("away", "")

    events: list[PlayEvent] = []
    for info in play_info:
        subtype = info.get("type", "unknown")
        seconds = info.get("seconds", 0)
        period = _seconds_to_period(seconds)
        clock = _seconds_to_clock(seconds, period)
        name = info.get("name", "")
        event_type = _nba_stream4_event_type(subtype, name)

        details: NBAStream4PlayDetails = {
            "play_subtype": subtype,
            "team": info.get("team", ""),
            "points": info.get("points", 0),
            "player": name,
        }
        if event_type == "game_end":
            details["is_game_end"] = True
            details["game_status"] = "final"
        elif event_type == "period_score":
            details["is_period_score"] = True
        x = info.get("X")
        y = info.get("Y")
        if x is not None:
            details["shot_x"] = x
        if y is not None:
            details["shot_y"] = y
        if home_team:
            details["home_team"] = home_team
        if away_team:
            details["away_team"] = away_team

        events.append(
            PlayEvent(
                event_id=event_id,
                provider="bolt",
                sport="NBA",
                game_label=game_label,
                timestamp=ts,
                period=period,
                clock=clock,
                score_home=score.get("home", 0),
                score_away=score.get("away", 0),
                play_type=event_type,
                description="",
                stream=4,
                action_id=raw.get("action_id", ""),
                content_hash=_content_hash(event_id, 4, subtype, clock, name),
                details=dict(details),
            )
        )
    return events


def _nba_stream4_event_type(subtype: str, name: str) -> str:
    """Map terminal/status stream-4 subtypes to semantic event types."""
    normalized_name = name.strip().lower()
    if subtype == "match_ended" or normalized_name == "match end":
        return "game_end"
    if subtype == "periodscore":
        return "period_score"
    return "new_play"


def _nba_stats(raw: dict[str, Any], ts: float) -> list[PlayEvent]:
    """Stream 2 stats: game/team aggregates."""
    play_info = raw.get("play_info", {})
    if not isinstance(play_info, dict):
        return []

    event_id = raw.get("universal_id", "")
    action_id = raw.get("action_id", "")

    details: NBAStatsDetails = {
        "game": play_info.get("game", {}),
        "team": play_info.get("team", {}),
    }

    return [
        PlayEvent(
            event_id=event_id,
            provider="bolt",
            sport="NBA",
            game_label=raw.get("event", ""),
            timestamp=ts,
            period=0,
            clock="",
            score_home=0,
            score_away=0,
            play_type="stats",
            description="",
            stream=2,
            action_id=action_id,
            content_hash=_payload_hash(event_id, 2, "stats", details),
            details=dict(details),
        )
    ]


# -- MLB parsing --


def _parse_mlb(raw: dict[str, Any], ts: float) -> list[PlayEvent]:
    """Dispatch MLB message by action."""
    action = raw.get("action", "")
    if action == "stats":
        return _mlb_stats(raw, ts)
    if action in ("new_play", "current_state", "last_play"):
        return _mlb_play(raw, ts)
    return []


def _mlb_play(raw: dict[str, Any], ts: float) -> list[PlayEvent]:
    """MLB Stream 2: play-by-play with pitch data."""
    play_info = raw.get("play_info", {})
    if not isinstance(play_info, dict):
        return []

    score = raw.get("score", {})
    event_id = raw.get("universal_id", "")
    game_label = raw.get("event", "")
    action = raw.get("action", "")

    # Extract inning from key like "inning-7-half-2"
    key = play_info.get("key", "")
    inning = _parse_inning(key)
    half = play_info.get("half", "")
    subtitle = play_info.get("subTitle", "")

    # Find the live at-bat row for description + hitter
    rows = play_info.get("rows", [])
    description = ""
    hitter = ""
    balls = 0
    strikes = 0
    is_live = False
    last_pitch_type = ""
    last_pitch_speed = 0.0

    for row in rows:
        if row.get("isLiveAtBat"):
            hitter_info = row.get("hitter", {})
            hitter = hitter_info.get("full_name", "")
            description = row.get("title", "")
            balls = row.get("balls", 0)
            strikes = row.get("strikes", 0)
            is_live = True
            plays = row.get("plays", [])
            if plays:
                latest = plays[0]
                last_pitch_type = latest.get("type", "")
                last_pitch_speed = latest.get("speed", 0.0)
            break
        if not description:
            description = row.get("title", "")

    details: MLBPlayDetails = {
        "inning": inning,
        "half": half,
        "team": play_info.get("team", ""),
        "hitter": hitter,
        "balls": balls,
        "strikes": strikes,
        "is_live_at_bat": is_live,
        "rows_count": len(rows),
    }
    if last_pitch_type:
        details["last_pitch_type"] = last_pitch_type
    if last_pitch_speed:
        details["last_pitch_speed"] = last_pitch_speed

    return [
        PlayEvent(
            event_id=event_id,
            provider="bolt",
            sport="MLB",
            game_label=game_label,
            timestamp=ts,
            period=inning,
            clock=subtitle,
            score_home=score.get("home", 0),
            score_away=score.get("away", 0),
            play_type=action,
            description=description,
            stream=2,
            action_id=raw.get("action_id", ""),
            content_hash=_content_hash(event_id, 2, action, subtitle, description),
            details=dict(details),
        )
    ]


def _mlb_stats(raw: dict[str, Any], ts: float) -> list[PlayEvent]:
    """MLB Stream 2 stats."""
    play_info = raw.get("play_info", {})
    if not isinstance(play_info, dict):
        return []

    event_id = raw.get("universal_id", "")
    action_id = raw.get("action_id", "")

    details: MLBStatsDetails = {
        "game": play_info.get("game", {}),
        "team": play_info.get("team", {}),
    }

    return [
        PlayEvent(
            event_id=event_id,
            provider="bolt",
            sport="MLB",
            game_label=raw.get("event", ""),
            timestamp=ts,
            period=0,
            clock="",
            score_home=0,
            score_away=0,
            play_type="stats",
            description="",
            stream=2,
            action_id=action_id,
            content_hash=_payload_hash(event_id, 2, "stats", details),
            details=dict(details),
        )
    ]


def _parse_inning(key: str) -> int:
    """Extract inning number from key like 'inning-7-half-2'."""
    if not key.startswith("inning-"):
        return 0
    parts = key.split("-")
    if len(parts) < 2:
        return 0
    try:
        return int(parts[1])
    except ValueError:
        return 0


# -- Helpers --


def _content_hash(
    event_id: str,
    stream: int,
    play_type: str,
    clock: str,
    description: str,
) -> str:
    """Deterministic hash for dedup across reconnects."""
    key = f"{event_id}:{stream}:{play_type}:{clock}:{description[:100]}"
    return hashlib.md5(key.encode()).hexdigest()


def _payload_hash(
    event_id: str,
    stream: int,
    play_type: str,
    payload: Mapping[str, Any],
) -> str:
    """Deterministic hash for action-id-less state snapshots."""
    body = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    key = f"{event_id}:{stream}:{play_type}:{body}"
    return hashlib.md5(key.encode()).hexdigest()


def _seconds_to_period(seconds: int) -> int:
    """Derive NBA quarter from total game seconds.

    Confirmed from live data: ``seconds`` is elapsed.
    Q1: 1-720, Q2: 721-1440, Q3: 1441-2160, Q4: 2161-2880.
    """
    if seconds <= 0:
        return 0
    return min((seconds - 1) // _QUARTER_SECONDS + 1, 8)


def _seconds_to_clock(seconds: int, period: int) -> str:
    """Total game seconds → MM:SS remaining in period.

    Confirmed: seconds=1794 period=3 → 6:06.
    """
    if period <= 0 or seconds <= 0:
        return ""
    period_start = (period - 1) * _QUARTER_SECONDS
    elapsed = seconds - period_start
    remaining = _QUARTER_SECONDS - elapsed
    if remaining < 0:
        return "0:00"
    return f"{remaining // 60}:{remaining % 60:02d}"
