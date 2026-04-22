"""Type definitions for ticker service."""

from typing import TypedDict


class CacheEntry(TypedDict):
    """Cache entry for code discovery.

    Attributes:
        c: The code value (e.g., "LAL", "LBJAMES") or "__MISS__" for failed lookups.
        t: Unix timestamp when the entry was cached.
    """

    c: str
    t: float


Cache = dict[str, CacheEntry]


class EventInfo(TypedDict):
    """Event metadata for code discovery.

    Used to pass event context to discovery methods without untyped dicts.

    Attributes:
        home_team: Full home team name (e.g., "Denver Nuggets").
        away_team: Full away team name (e.g., "Los Angeles Lakers").
        commence_time: ISO 8601 timestamp (e.g., "2025-01-26T19:00:00Z").
    """

    home_team: str
    away_team: str
    commence_time: str
