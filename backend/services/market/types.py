"""Shared market domain types."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, NamedTuple, TypedDict

import numpy as np

# ── Domain constants ─────────────────────────────────────────────
MIN_VALID_ODDS: Final[float] = 1.0  # Decimal odds must exceed this
NO_FAIR_ODDS: Final[float] = 0.0  # Sentinel: fair odds not computable

# ── Kalshi exchange metadata ─────────────────────────────────────────


@dataclass
class KalshiMeta:
    """Kalshi depth-of-book metadata for a single market.

    Kalshi odds live in the regular ``books[]``/``_odds`` array
    (tagged via ``MarketState._exchange_mask``) for arb detection.
    This dataclass carries auxiliary depth info not available from
    sportsbooks.  Nested as ``market.kalshi``.
    """

    volume: int | None = None
    open_interest: int | None = None
    yes_bid: float | None = None  # Best YES bid (cents)
    yes_ask: float | None = None  # Best YES ask (cents)

    def update(
        self,
        *,
        volume: float | int | None = None,
        open_interest: float | int | None = None,
        yes_bid: float | int | None = None,
        yes_ask: float | int | None = None,
    ) -> None:
        """Update non-None fields in place."""
        if volume is not None:
            self.volume = int(volume)
        if open_interest is not None:
            self.open_interest = int(open_interest)
        if yes_bid is not None:
            self.yes_bid = float(yes_bid)
        if yes_ask is not None:
            self.yes_ask = float(yes_ask)

    def to_dict(self) -> KalshiMetaSnapshot:
        """Serialize non-None fields for wire format."""
        return {k: v for k, v in vars(self).items() if v is not None}  # type: ignore[return-value]


# ── Snapshot TypedDicts ──────────────────────────────────────────────


class KalshiMetaSnapshot(TypedDict, total=False):
    """Wire format for Kalshi metadata.  All optional."""

    volume: int
    open_interest: int
    yes_bid: float
    yes_ask: float


class MarketSnapshot(TypedDict):
    """Single market in snapshot wire format.

    Offers: ``{book, odds_0, odds_1, ts, ev_0, ev_1}``.
    """

    sport: str
    event_id: str
    label_0: str
    label_1: str
    home_team: str
    away_team: str
    commence_time: str
    market_type: str  # moneyline, spread, total, etc.
    line: float | None  # Point/line value (e.g. 5.5)
    player: str | None  # Player name for props
    period: str | None  # 1h, 1q, 2h, etc. or None
    fair_odds_0: float
    fair_odds_1: float
    freshest_ts: float  # Max ts across all books
    oldest_ts: float  # Min ts among sportsbooks (0.0 if none)
    n_books: int  # Complete sportsbooks in fair odds consensus
    std_0: float  # Std dev in American odds magnitude, side 0
    std_1: float  # Std dev in American odds magnitude, side 1
    offers: list[dict]  # Per-book odds + EVs
    arbitrages: list[dict]  # {i, j, pct}
    kalshi: KalshiMetaSnapshot


# market_key → MarketSnapshot
FullSnapshot = dict[str, MarketSnapshot]


class SportStats(TypedDict):
    """Per-sport aggregate stats for the Quick Stats dashboard."""

    sport_key: str
    ev_plus_count: int  # Markets with positive max EV on either side
    best_ev_pct: float  # Highest EV as percentage (e.g. 5.2)
    total_markets: int  # Total cached markets for this sport
    arb_count: int  # Markets with arbitrage opportunities


# ── OrderBook value types ────────────────────────────────────────────


class ArbitrageOpportunity(NamedTuple):
    """Single arbitrage between two book indices.

    Uses offer-array indices (not names) to save bandwidth.
    Frontend resolves via ``offers[i].book``.
    """

    i: int  # Offer index for side 0
    j: int  # Offer index for side 1
    pct: float  # Profit percentage


class BookOdds(NamedTuple):
    """Single book's decimal odds for both sides."""

    book: str
    odds_0: float
    odds_1: float
    ts: float


_EMPTY_ARBS = np.empty((0, 3), dtype=np.float64)


class ComputeResult(NamedTuple):
    """Output of ``scan()`` — fair odds, arbs, and EV bounds.

    ``arb_data`` is a raw ``(n, 3)`` float64 array with columns
    ``[book_i, book_j, profit_pct]``.

    Per-book EVs stored in ``MarketState._evs`` (not here).
    """

    fair_odds_0: float
    fair_odds_1: float
    # (n_arbs, 3) — columns: [book_i, book_j, profit_pct]
    arb_data: np.ndarray
    # Global max EV per side (O(1) upper bound for filtering)
    max_ev_0: float
    max_ev_1: float
    # Index of best EV book per side (-1 if none)
    best_ev_idx_0: int
    best_ev_idx_1: int
    # Consensus statistics
    n_books: int  # Complete non-exchange sportsbooks in consensus
    std_0: float  # Std dev in American odds magnitude, side 0 (0.0 if n_books < 2)
    std_1: float  # Std dev in American odds magnitude, side 1 (0.0 if n_books < 2)

    @property
    def has_arbs(self) -> bool:
        """O(1) check for arbitrage opportunities."""
        return self.arb_data.shape[0] > 0

    def serialize_arbs(self) -> list[dict]:
        """Convert arb_data to wire-format dicts."""
        arbs = self.arb_data
        return [
            {"i": int(arbs[k, 0]), "j": int(arbs[k, 1]), "pct": arbs[k, 2]}
            for k in range(arbs.shape[0])
        ]

    @classmethod
    def empty(cls) -> ComputeResult:
        """Return a zeroed result with no arbs."""
        return cls(0.0, 0.0, _EMPTY_ARBS, 0.0, 0.0, -1, -1, 0, 0.0, 0.0)
