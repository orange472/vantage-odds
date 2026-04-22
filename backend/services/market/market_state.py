"""MarketState: odds tracking for a single binary market across books."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import ClassVar
from zoneinfo import ZoneInfo

import numpy as np

from utils.logger import get_logger
from utils.normalize import normalize_name

from .compute import scan
from .types import (
    MIN_VALID_ODDS,
    NO_FAIR_ODDS,
    BookOdds,
    ComputeResult,
    KalshiMeta,
    MarketSnapshot,
)

logger = get_logger("MarketState")

_EASTERN = ZoneInfo("America/New_York")
_TZ_SUFFIX_RE = re.compile(r"[Zz]|[+-]\d{2}:\d{2}$")


def _parse_commence_ts(ct: str) -> float:
    """Parse commence_time ISO string to epoch float. Returns 0.0 on failure."""
    if not ct:
        return 0.0
    try:
        return datetime.fromisoformat(ct).timestamp()
    except (ValueError, OSError):
        return 0.0


def _normalize_commence_time(ct: str) -> str:
    """Ensure commence_time is a proper UTC ISO string.

    Legacy snapshots stored naive ISO strings (e.g. "2026-02-02T19:30:00")
    which the parser originally produced before the Eastern -> UTC fix.
    These naive strings represent Eastern time. This normalizer converts
    them to UTC so the frontend can correctly compare against Date.now().
    """
    if not ct or _TZ_SUFFIX_RE.search(ct):
        return ct  # Already has timezone info (or empty)
    try:
        dt = datetime.fromisoformat(ct)
        dt_eastern = dt.replace(tzinfo=_EASTERN)
        return dt_eastern.astimezone(timezone.utc).isoformat()
    except ValueError:
        return ct


@dataclass(slots=True)
class MarketState:
    """State for a single binary market across multiple books.

    Arrays (``_odds``, ``_evs``, ``_exchange_mask``) are parallel to
    ``books`` and share the same index space.  Capacity doubles on
    demand (amortized O(1) appends).
    """

    INITIAL_CAPACITY: ClassVar[int] = 16

    # Market identification
    sport: str = ""
    event_id: str = ""
    market_key: str = ""

    # Book tracking (parallel to odds arrays)
    books: list[str] = field(default_factory=list)
    _book_idx: dict[str, int] = field(default_factory=dict)
    _book_timestamps: list[float] = field(default_factory=list)

    # Outcome labels (assigned on first two distinct labels seen)
    labels: list[str] = field(default_factory=lambda: ["", ""])
    _norm_labels: list[str] = field(default_factory=lambda: ["", ""])
    _label_to_idx: dict[str, int] = field(default_factory=dict)

    # Event metadata
    home_team: str = ""
    away_team: str = ""
    commence_time: str = ""
    market_type: str = ""
    line: float | None = None
    player: str | None = None
    period: str | None = None
    kalshi: KalshiMeta = field(default_factory=KalshiMeta)
    _commence_ts: float = 0.0  # cached epoch from commence_time (0 = unknown)

    # Numeric state (initialized in __post_init__)
    _odds: np.ndarray = field(init=False, repr=False)
    _evs: np.ndarray = field(init=False, repr=False)
    _exchange_mask: np.ndarray = field(init=False, repr=False)
    _capacity: int = field(init=False)
    _n_valid: int = field(default=0, init=False)
    _cached: ComputeResult | None = field(default=None, init=False, repr=False)

    # Python-native EV cache: book → (ev0, ev1).
    # None sentinel per side when odds are missing (partial book).
    _book_evs: dict[str, tuple[float | None, float | None]] = field(
        default_factory=dict, init=False, repr=False
    )

    def __post_init__(self) -> None:
        self._capacity = self.INITIAL_CAPACITY
        self._odds = np.zeros((self._capacity, 2), dtype=np.float64)
        self._evs = np.zeros((self._capacity, 2), dtype=np.float64)
        self._exchange_mask = np.zeros(self._capacity, dtype=np.bool_)

        # Intern for O(1) pointer equality in filter chains
        if self.sport:
            self.sport = sys.intern(self.sport)
        if self.market_type:
            self.market_type = sys.intern(self.market_type)

    # ── Properties ──────────────────────────────────────────────

    @property
    def freshness(self) -> tuple[float, float]:
        """Return (freshest_ts, oldest_sportsbook_ts).

        Single pass over book timestamps.  Exchanges are excluded
        from the oldest calculation.  Returns 0.0 for oldest if
        no sportsbook timestamps exist.
        """
        timestamps = self._book_timestamps
        mask = self._exchange_mask
        n = self._n_valid

        freshest = 0.0
        oldest = float("inf")
        for i in range(n):
            t = timestamps[i]
            if t > freshest:
                freshest = t
            if not mask[i] and t > 0 and t < oldest:
                oldest = t
        return freshest, oldest if oldest != float("inf") else 0.0

    # ── Array management ────────────────────────────────────────

    def _grow_if_needed(self) -> None:
        """Double array capacity when full.  Amortized O(1)."""
        if self._n_valid < self._capacity:
            return

        new_cap = self._capacity << 1
        new_odds = np.zeros((new_cap, 2), dtype=np.float64)
        new_odds[: self._capacity] = self._odds
        self._odds = new_odds

        new_evs = np.zeros((new_cap, 2), dtype=np.float64)
        new_evs[: self._capacity] = self._evs
        self._evs = new_evs

        new_mask = np.zeros(new_cap, dtype=np.bool_)
        new_mask[: self._capacity] = self._exchange_mask
        self._exchange_mask = new_mask
        self._capacity = new_cap

    # ── Label management ────────────────────────────────────────

    def get_or_assign_index(self, label: str) -> int:
        """Map label → side index (0 or 1), assigning on first use.

        Uses normalized form for identity matching so that
        ``"Kelly Oubre Jr Over"`` and ``"Kelly Oubre Jr. Over"``
        map to the same index.  The raw label is stored for display.

        Returns:
            0 or 1 on success, -1 if both labels are taken.
        """
        norm = normalize_name(label)
        label_idx = self._label_to_idx.get(norm)
        if label_idx is not None:
            return label_idx

        idx = len(self._label_to_idx)
        if idx < 2:
            self._label_to_idx[norm] = idx
            self.labels[idx] = label
            self._norm_labels[idx] = norm
            return idx

        return -1

    # ── Odds updates ────────────────────────────────────────────

    def update_by_label(
        self,
        book: str,
        label: str,
        odds: float,
        ts: float = 0.0,
        *,
        is_exchange: bool = False,
    ) -> int | None:
        """Update odds for a book + outcome label.

        Args:
            book: Sportsbook name.
            label: Outcome label (e.g. "Lakers", "Over 225.5").
            odds: Decimal odds (must be > 1.0).
            ts: Update timestamp.
            is_exchange: If True, excluded from fair odds consensus.

        Returns:
            The side index (0 or 1) if odds changed, None otherwise.

        Side-effects:
            Invalidates ``_cached`` on any change.
        """
        if odds <= MIN_VALID_ODDS:
            return None

        # Fast path: both labels already assigned (compare normalized)
        norm_labels = self._norm_labels
        if norm_labels[0] and norm_labels[1]:
            norm = normalize_name(label)
            if norm == norm_labels[0]:
                outcome_idx = 0
            elif norm == norm_labels[1]:
                outcome_idx = 1
            else:
                return None
        elif (outcome_idx := self.get_or_assign_index(label)) < 0:
            return None

        book_idx = self._book_idx.get(book)
        if book_idx is not None:
            # Reject stale ticks (older than existing timestamp)
            existing_ts = self._book_timestamps[book_idx]
            if ts > 0 and existing_ts > 0 and ts < existing_ts:
                return None
            self._book_timestamps[book_idx] = ts
            if is_exchange:
                self._exchange_mask[book_idx] = True
            if self._odds[book_idx, outcome_idx] == odds:
                return None
            self._odds[book_idx, outcome_idx] = odds
        else:
            self._grow_if_needed()
            book_idx = self._n_valid
            self._book_idx[book] = book_idx
            self._odds[book_idx, outcome_idx] = odds
            self._odds[book_idx, 1 - outcome_idx] = 0.0
            self._exchange_mask[book_idx] = is_exchange
            self._book_timestamps.append(ts)
            self.books.append(book)
            self._n_valid += 1

        self._cached = None
        return outcome_idx

    # ── Computation ─────────────────────────────────────────────

    def compute(self) -> ComputeResult:
        """Compute fair odds, per-book EVs, and all arbitrages. Arb indices
        reference the original array (valid for ``books[i]`` lookup).

        Results are cached until the next ``update_by_label`` call.

        Side-effects:
            - Populates ``_evs`` array in place.
            - Populates ``_book_evs`` Python dict
        """
        if self._cached is not None:
            return self._cached

        try:
            (
                fair_0,
                fair_1,
                arbs,
                n_complete,
                max_ev_0,
                max_ev_1,
                best_idx_0,
                best_idx_1,
                std_0,
                std_1,
            ) = scan(self._odds, self._evs, self._n_valid, 0.0, self._exchange_mask)
        except Exception as e:
            logger.error(f"Compute failed for {self.market_key}: {e}")
            self._cached = ComputeResult.empty()
            return self._cached

        if n_complete < 2:
            self._book_evs = {}
        else:
            # Convert per-book EVs as Python dict (optimizes snapshot).
            evs = self._evs
            odds = self._odds
            books = self.books
            book_evs: dict[str, tuple[float | None, float | None]] = {}
            for i in range(self._n_valid):
                ev0: float | None = evs[i, 0] if odds[i, 0] > MIN_VALID_ODDS else None
                ev1: float | None = evs[i, 1] if odds[i, 1] > MIN_VALID_ODDS else None
                book_evs[books[i]] = (ev0, ev1)
            self._book_evs = book_evs

        self._cached = ComputeResult(
            fair_0,
            fair_1,
            arbs,
            max_ev_0,
            max_ev_1,
            best_idx_0,
            best_idx_1,
            n_complete,
            std_0,
            std_1,
        )
        return self._cached

    def get_best_ev(
        self, book_filter: set[str] | None = None
    ) -> tuple[float | None, float | None, str | None, str | None]:
        """Compute best EV values across a filtered set of books.

        Args:
            book_filter: Set of book names to consider.

        Returns:
            tuple: (best_ev_0, best_ev_1, best_book_0, best_book_1)

        Complexity:
            O(|book_filter|) dict lookups in `_book_evs`.

        Precondition:
            `compute()` has been called (`_book_evs` and `_cached` are populated).
        """
        cr = self._cached
        if cr is None:
            return None, None, None, None

        if book_filter is None:
            idx0 = cr.best_ev_idx_0
            idx1 = cr.best_ev_idx_1

            best_ev_0 = cr.max_ev_0 if idx0 >= 0 else None
            best_ev_1 = cr.max_ev_1 if idx1 >= 0 else None
            best_book_0 = self.books[idx0] if idx0 >= 0 else None
            best_book_1 = self.books[idx1] if idx1 >= 0 else None

            return best_ev_0, best_ev_1, best_book_0, best_book_1

        best_ev_0: float | None = None
        best_ev_1: float | None = None
        best_book_0: str | None = None
        best_book_1: str | None = None

        book_evs = self._book_evs
        for book in book_filter:
            if (ev_pair := book_evs.get(book)) is None:
                continue
            ev0, ev1 = ev_pair
            if ev0 is not None and (best_ev_0 is None or ev0 > best_ev_0):
                best_ev_0 = ev0
                best_book_0 = book
            if ev1 is not None and (best_ev_1 is None or ev1 > best_ev_1):
                best_ev_1 = ev1
                best_book_1 = book

        return best_ev_0, best_ev_1, best_book_0, best_book_1

    # ── Accessors ───────────────────────────────────────────────

    def get_book_odds(self, book: str) -> tuple[float, float] | None:
        """Return (odds_0, odds_1) for *book*, or None."""
        idx = self._book_idx.get(book)
        if idx is None:
            return None
        return (self._odds[idx, 0], self._odds[idx, 1])

    def get_odds(self) -> np.ndarray:
        """Return view of valid odds rows."""
        return self._odds[: self._n_valid]

    def get_offers(self) -> list[BookOdds]:
        """Return book offers as NamedTuples."""
        books = self.books
        odds = self._odds
        ts = self._book_timestamps
        n = self._n_valid
        return [BookOdds(books[i], odds[i, 0], odds[i, 1], ts[i]) for i in range(n)]

    def serialize_offers(self) -> list[dict]:
        """Return book offers as dicts for JSON serialization.

        Includes per-book EVs when fair odds are available per
        side.  ``None`` sentinel when fair odds are missing
        (EV cannot be computed).
        """
        books = self.books
        odds = self._odds
        ts = self._book_timestamps
        evs = self._evs
        exchange_mask = self._exchange_mask
        n = self._n_valid
        cr = self._cached

        has_ev_0 = cr is not None and cr.fair_odds_0 > NO_FAIR_ODDS
        has_ev_1 = cr is not None and cr.fair_odds_1 > NO_FAIR_ODDS
        return [
            {
                "book": books[i],
                "odds_0": odds[i, 0],
                "odds_1": odds[i, 1],
                "ev_0": evs[i, 0] if has_ev_0 else None,
                "ev_1": evs[i, 1] if has_ev_1 else None,
                "ts": ts[i],
                "is_exchange": bool(exchange_mask[i]),
            }
            for i in range(n)
        ]

    # ── Deserialization ─────────────────────────────────────────

    @classmethod
    def from_snapshot(cls, key: str, data: MarketSnapshot) -> MarketState:
        """Restore a MarketState from a persisted snapshot entry.

        Replays all offers through ``update_by_label`` to rebuild
        the internal arrays, then calls ``compute()``.
        """
        market = cls()
        market.market_key = key
        market.sport = sys.intern(data.get("sport", ""))
        market.event_id = data.get("event_id", "")
        market.labels = [data.get("label_0", ""), data.get("label_1", "")]
        market.home_team = data.get("home_team", "")
        market.away_team = data.get("away_team", "")
        market.commence_time = _normalize_commence_time(data.get("commence_time", ""))
        market._commence_ts = _parse_commence_ts(market.commence_time)
        market.market_type = sys.intern(data.get("market_type", ""))
        market.line = data.get("line")
        market.player = data.get("player")
        market.period = data.get("period")
        freshest_ts = data.get("freshest_ts", 0.0)

        kalshi_data = data.get("kalshi", {})
        valid_keys = {"volume", "open_interest", "yes_bid", "yes_ask"}
        filtered = {k: v for k, v in kalshi_data.items() if k in valid_keys}
        if filtered:
            market.kalshi = KalshiMeta(**filtered)  # type: ignore[arg-type]

        market._norm_labels = [
            normalize_name(market.labels[0]),
            normalize_name(market.labels[1]),
        ]
        if market.labels[0]:
            market._label_to_idx[market._norm_labels[0]] = 0
        if market.labels[1]:
            market._label_to_idx[market._norm_labels[1]] = 1

        update = market.update_by_label
        label_0 = market.labels[0]
        label_1 = market.labels[1]

        for offer in data.get("offers", []):
            book = offer["book"]
            ts = offer.get("ts", freshest_ts)
            exchange = offer.get("is_exchange", False)
            if label_0:
                update(book, label_0, offer["odds_0"], ts, is_exchange=exchange)
            if label_1:
                update(book, label_1, offer["odds_1"], ts, is_exchange=exchange)

        market.compute()
        return market

    def __len__(self):
        return self._n_valid
