"""Odds schemas: normalized market data from any provider.

These types form the contract between odds parsers
(e.g. ``parse_bolt_message``) and consumers (OrderBook,
OddsStore, OrderBook).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from typing import NamedTuple


class MarketClass(Enum):
    """Market classification based on field presence."""

    MONEYLINE = auto()
    SPREAD = auto()
    GAME_TOTAL = auto()
    TEAM_TOTAL = auto()
    PLAYER_PROP = auto()
    UNKNOWN = auto()


class ParsedOutcome(NamedTuple):
    """Parsed outcome data for grouping by market_key."""

    label: str
    odds: float
    market_type: str
    line: float | None
    player: str | None
    is_over: bool | None
    period: str | None


@dataclass(frozen=True, slots=True)
class MarketUpdate:
    """Normalized market update for OrderBook.

    Represents a single market update from any odds
    provider. Binary markets have 1-2 outcomes.
    """

    sport: str
    event_id: str
    book: str
    market_key: str
    outcomes: tuple[str, ...]
    odds: tuple[float, ...]
    market_type: str
    line: float | None
    player: str | None
    period: str | None
    home_team: str
    away_team: str
    commence_time: str
    timestamp: float
