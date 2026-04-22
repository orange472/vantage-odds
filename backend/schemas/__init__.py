"""Normalized data schemas.

Provider-agnostic shapes that form the contract between
parsers (producers) and services (consumers). Each schema
represents data after provider-specific normalization.
"""

from .odds import MarketClass, MarketUpdate, ParsedOutcome
from .pbp import (
    NBAStatsDetails,
    NBAStream2PlayDetails,
    NBAStream4PlayDetails,
    PlayEvent,
)

__all__ = [
    "MarketClass",
    "MarketUpdate",
    "NBAStatsDetails",
    "NBAStream2PlayDetails",
    "NBAStream4PlayDetails",
    "ParsedOutcome",
    "PlayEvent",
]
