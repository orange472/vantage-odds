"""Persistence types and constants shared by OddsHistory and PBPStore."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final, TypedDict

import numpy as np

# Tick callback type: (market_key, book, side, odds, ts) -> None
TickCallback = Callable[[str, str, int, float, float], None]

# Book registry
FAIR_BOOK: Final[str] = "__fair__"
FAIR_INDEX: Final[int] = 0
UNKNOWN_BOOK: Final[str] = "__unknown__"
MAX_BOOK_INDEX: Final[int] = 255


class BookRegistryFullError(Exception):
    """Raised when registry reaches capacity (255 books)."""


@dataclass(slots=True)
class MarketBuffer:
    """Per-market buffer state. All fields in one place for cache locality."""

    buffer: np.ndarray
    length: int = 0
    base_ts: float = 0.0
    meta_buffer: dict[int, dict] = field(default_factory=dict)


# fmt: off
TICK_DTYPE = np.dtype([
    ("ts_delta", np.uint16),
    ("book_idx", np.uint8),
    ("side", np.uint8),
    ("odds", np.float32),
])
# fmt: on

MAX_TS_DELTA: Final[int] = 65535


class TickDict(TypedDict):
    market_key: str
    book_id: int
    side: int
    odds: float
    ts: float
    meta: dict | None
