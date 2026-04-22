"""In-memory OrderBook managing all markets."""

from __future__ import annotations

import asyncio
import sys
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from schemas.odds import MarketUpdate
from utils.logger import get_logger

from .book_registry import BookRegistry
from .market_state import MarketState, _parse_commence_ts
from .odds_history import OddsHistory
from .persistence_types import FAIR_BOOK, TickCallback
from .types import (
    MIN_VALID_ODDS,
    NO_FAIR_ODDS,
    ComputeResult,
    FullSnapshot,
    MarketSnapshot,
    SportStats,
)

logger = get_logger("OrderBook")

UpdateCallback = Callable[[str, MarketState, ComputeResult], None]

_STRIPE_COUNT = 64  # 64 stripe locks (for 10K+ markets, ~156 markets/stripe)


@dataclass
class OrderBook:
    """Central order book.

    Key format: ``{event_id}:{market_key}`` where *market_key*
    encodes market type, line, player, and period.

    Snapshot strategy: incremental rebuilds — only dirty markets are
    serialized, reducing CPU from O(all) to O(changed) per rebuild.

    Thread safety: stripe locks (64) serialize same-market updates while
    allowing different markets to update in parallel. Required because
    process_data and update_by_ticker run in thread pool executors.
    """

    _markets: dict[str, MarketState] = field(default_factory=dict)
    _ticker_index: dict[str, tuple[str, int]] = field(default_factory=dict)
    _on_update: UpdateCallback | None = field(default=None, repr=False)

    # Snapshot cache: sport → {key → MarketSnapshot}
    _snapshot_cache: dict[str, FullSnapshot] = field(default_factory=dict)

    # Secondary indexes: sport → {type/book → set of keys}
    _type_index: dict[str, dict[str, set[str]]] = field(default_factory=dict)
    _book_index: dict[str, dict[str, set[str]]] = field(default_factory=dict)
    _arb_index: dict[str, set[str]] = field(default_factory=dict)
    _dirty_markets: set[str] = field(default_factory=set)

    # Odds history (thread-safe recording under stripe locks)
    _odds_history: OddsHistory | None = field(default=None, repr=False)

    # Stripe locks for thread-safe market updates
    _locks: list[threading.Lock] = field(
        default_factory=lambda: [threading.Lock() for _ in range(_STRIPE_COUNT)],
        repr=False,
    )

    # ── Public API ──────────────────────────────────────────────

    @property
    def market_count(self) -> int:
        """Total number of tracked markets."""
        return len(self._markets)

    def set_update_callback(self, callback: UpdateCallback | None) -> None:
        """Set callback invoked after each valid market update."""
        self._on_update = callback

    async def init_history(
        self,
        registry: BookRegistry,
        loop: asyncio.AbstractEventLoop,
        *,
        capacity: int = 2048,
    ) -> None:
        """Construct the owned OddsHistory. Called once by Worker.start().

        ``meta_provider`` is bound to ``self.get_market_meta`` so the
        history can resolve market metadata for cold-tier upserts
        without a circular setter.
        """
        if self._odds_history is not None:
            return
        self._odds_history = OddsHistory(
            registry=registry,
            meta_provider=self.get_market_meta,
            loop=loop,
            capacity=capacity,
        )

    def set_tick_callback(self, callback: TickCallback | None) -> None:
        """Wire live tick broadcast into the owned OddsHistory."""
        if self._odds_history is None:
            return
        self._odds_history.set_tick_callback(callback)

    @property
    def odds_history(self) -> OddsHistory | None:
        """Read-only accessor for consumers that need the full API (e.g. snapshots)."""
        return self._odds_history

    async def drain_odds_history(self, *, scheduled: bool = True) -> int:
        """Flush active buffers into pending, then drain pending to DB."""
        if self._odds_history is None:
            return 0
        flushed = self._odds_history.flush_active_buffers()
        await self._odds_history.drain(_scheduled=scheduled)
        return flushed

    async def shutdown_odds_history(self) -> None:
        """Final flush + drain on shutdown."""
        if self._odds_history is None:
            return
        await self._odds_history.shutdown()

    def get_market(self, key: str) -> MarketState | None:
        return self._markets.get(key)

    def get_market_meta(self, key: str) -> dict | None:
        """Return metadata dict for a market (used by OddsHistory drain)."""
        market = self._markets.get(key)
        if market is None:
            return None
        return {
            "market_key": key,
            "sport": market.sport,
            "event_id": market.event_id,
            "label_0": market.labels[0],
            "label_1": market.labels[1],
            "home_team": market.home_team,
            "away_team": market.away_team,
            "commence_time": market.commence_time,
            "market_type": market.market_type,
            "line": market.line,
            "player": market.player,
            "period": market.period,
        }

    def register_ticker(self, ticker: str, market_key: str, yes_side: int) -> None:
        """Register exchange ticker → (market_key, yes_side).

        Args:
            ticker: Exchange ticker (e.g. "KXPLAYERPROPS-123-YES").
            market_key: Internal market key this ticker maps to.
            yes_side: 0 if YES → label_0, 1 if YES → label_1.
        """
        self._ticker_index[ticker] = (market_key, yes_side)

    def get_ticker_market_key(self, ticker: str) -> str | None:
        mapping = self._ticker_index.get(ticker)
        return mapping[0] if mapping else None

    def _get_lock(self, market_key: str) -> threading.Lock:
        """Return stripe lock for a market key."""
        return self._locks[hash(market_key) % _STRIPE_COUNT]

    # ── Data ingestion ──────────────────────────────────────────

    def process_data(
        self,
        data: Any,
        parser: Callable[[Any, float], Iterable[MarketUpdate]],
        timestamp: float | None = None,
    ) -> dict[str, tuple[MarketState, ComputeResult]]:
        """Ingest raw data via pluggable parser.
            1. Apply all odds updates, track changed markets.
            2. Recompute fair odds + arbs once per changed market.

        Thread-safe via stripe locks (one lock per market hash bucket).
        """
        hs = self._odds_history
        ts = timestamp if timestamp is not None else time.time()
        changed: dict[str, MarketState] = {}

        for update in parser(data, ts):
            if any(o <= MIN_VALID_ODDS for o in update.odds):
                continue

            market_key = update.market_key
            update_book = update.book
            update_ts = update.timestamp

            with self._get_lock(market_key):
                market = self._get_or_create(update)
                update_by_label = market.update_by_label

                for label, odds in zip(update.outcomes, update.odds, strict=True):
                    side = update_by_label(update_book, label, odds, update_ts)
                    if side is None:
                        continue
                    changed[market_key] = market
                    if hs:
                        hs.record(market_key, update_book, side, odds, update_ts)

        if changed:
            self._dirty_markets.update(changed.keys())

        on_update = self._on_update
        results: dict[str, tuple[MarketState, ComputeResult]] = {}

        for key, market in changed.items():
            result = market.compute()
            if hs:
                hs.record(key, FAIR_BOOK, 0, result.fair_odds_0, ts)
                hs.record(key, FAIR_BOOK, 1, result.fair_odds_1, ts)
            if on_update:
                on_update(key, market, result)
            results[key] = (market, result)

        return results

    def update_by_ticker(
        self,
        ticker: str,
        book: str,
        yes_odds: float,
        no_odds: float,
        timestamp: float | None = None,
        *,
        meta: dict | None = None,
    ) -> tuple[MarketState, ComputeResult] | None:
        """Update a market via exchange ticker lookup.

        Exchange YES/NO sides are mapped to label_0/label_1 via the
        ``_ticker_index``.

        Computes immediately (single-market update from exchange tick).
        """
        mapping = self._ticker_index.get(ticker)
        if not mapping:
            return None

        market_key, yes_side = mapping
        hs = self._odds_history

        with self._get_lock(market_key):
            market = self._markets.get(market_key)
            if not market:
                return None

            yes_label = market.labels[yes_side]
            no_label = market.labels[1 - yes_side]
            if not yes_label or not no_label:
                return None

            ts = timestamp if timestamp is not None else time.time()
            update_by_label = market.update_by_label

            side1 = update_by_label(book, yes_label, yes_odds, ts, is_exchange=True)
            side2 = update_by_label(book, no_label, no_odds, ts, is_exchange=True)

            if book == "kalshi" and meta:
                market.kalshi.update(**meta)

            if side1 is None and side2 is None:
                return None

            # Record odds history for changed sides
            if hs:
                if side1 is not None:
                    hs.record(market_key, book, side1, yes_odds, ts, meta=meta)
                if side2 is not None:
                    hs.record(market_key, book, side2, no_odds, ts, meta=meta)

            self._dirty_markets.add(market_key)

            result = market.compute()
            if hs:
                hs.record(market_key, FAIR_BOOK, 0, result.fair_odds_0, ts)
                hs.record(market_key, FAIR_BOOK, 1, result.fair_odds_1, ts)

            if self._on_update:
                self._on_update(market_key, market, result)

            return (market, result)

    # ── Filtered snapshot ───────────────────────────────────────

    def _keys_any_book(self, sport: str, books: set[str]) -> set[str]:
        """Union of market keys that have at least one of the given books."""
        sport_idx = self._book_index.get(sport, {})
        keys: set[str] = set()
        for book in books:
            keys.update(sport_idx.get(book, set()))
        return keys

    @staticmethod
    def _build_snapshot_entry(market: MarketState, cached: ComputeResult):
        """Serialize a MarketState + ComputeResult into a wire-format snapshot."""
        freshest_ts, oldest_ts = market.freshness
        return MarketSnapshot(
            sport=market.sport,
            event_id=market.event_id,
            label_0=market.labels[0],
            label_1=market.labels[1],
            home_team=market.home_team,
            away_team=market.away_team,
            commence_time=market.commence_time,
            market_type=market.market_type,
            line=market.line,
            player=market.player,
            period=market.period,
            fair_odds_0=cached.fair_odds_0,
            fair_odds_1=cached.fair_odds_1,
            freshest_ts=freshest_ts,
            oldest_ts=oldest_ts,
            n_books=cached.n_books,
            std_0=cached.std_0,
            std_1=cached.std_1,
            offers=market.serialize_offers(),
            arbitrages=cached.serialize_arbs(),
            kalshi=market.kalshi.to_dict(),
        )

    def get_market_snapshot(
        self,
        sport: str,
        market_types: set[str] | None = None,
        include_books: set[str] | None = None,
        must_have_books: set[str] | None = None,
        min_ev: float | None = None,
        max_stale_newest: float | None = None,
        max_stale_oldest: float | None = None,
    ) -> tuple[FullSnapshot, dict[str, dict]]:
        """Return market-feed snapshot filtered by type, books, EV, freshness.

        Arb callers should use :meth:`get_arb_snapshot` instead.

        Filtering strategy:
            - Type: ``_type_index`` set union.
            - Include books: ``_book_index`` set union (OR — any match).
            - Must-have books: intersection (AND — ALL must be present).
            - EV: O(1) global max rejection, then O(|books|)
              per-user computation for survivors.
            - Freshness: float comparison in single-pass loop.
        """
        if self._dirty_markets:
            self.rebuild_snapshot()

        type_idx = self._type_index.get(sport, {})
        cache = self._snapshot_cache.get(sport, {})

        # Candidate keys by market type
        if market_types is not None:
            candidates: set[str] = set()
            for mt in market_types:
                candidates.update(type_idx.get(mt, set()))
        else:
            candidates = set(cache.keys())

        # Include-books filter via inverted index (OR — any match)
        if include_books is not None:
            candidates &= self._keys_any_book(sport, include_books)

        # Must-have books pre-filter (AND — ALL must be present)
        if must_have_books is not None:
            sport_book_idx = self._book_index.get(sport, {})
            for req_book in must_have_books:
                candidates.intersection_update(sport_book_idx.get(req_book, set()))

        # Single-pass: remaining filters + EV metadata
        now = time.time()
        result: FullSnapshot = {}
        metadata: dict[str, dict] = {}
        markets = self._markets

        for key in candidates:
            snapshot = cache.get(key)
            if snapshot is None:
                continue
            market = markets.get(key)
            if market is None:
                continue
            cr = market._cached
            if cr is None:
                continue

            # Freshness gates
            freshest_age = now - snapshot["freshest_ts"]
            if max_stale_newest is not None and freshest_age > max_stale_newest:
                continue
            oldest_age = now - snapshot["oldest_ts"]
            if max_stale_oldest is not None and oldest_age > max_stale_oldest:
                continue

            # Markets without fair odds are arb-only
            if cr.fair_odds_0 <= NO_FAIR_ODDS:
                continue

            # O(1) global max EV gate
            if min_ev is not None and cr.max_ev_0 < min_ev and cr.max_ev_1 < min_ev:
                continue

            # Selected sportsbooks EV gate
            ev_0, ev_1, book_0, book_1 = market.get_best_ev(include_books)
            if min_ev is not None and (
                (ev_0 is None or ev_0 < min_ev) and (ev_1 is None or ev_1 < min_ev)
            ):
                continue

            metadata[key] = {"ev0": ev_0, "ev1": ev_1, "book0": book_0, "book1": book_1}
            result[key] = snapshot

        return result, metadata

    def get_arb_snapshot(
        self,
        sport: str,
        include_books: set[str] | None = None,
        must_have_books: set[str] | None = None,
        max_stale_newest: float | None = None,
        max_stale_oldest: float | None = None,
    ) -> tuple[FullSnapshot, dict[str, dict]]:
        """Return arb snapshot with per-arb filtering.

        Unlike ``get_market_snapshot`` (market feed), this method:
        - Restricts to markets with arbitrage opportunities (arb index).
        - Uses union-based must-have books pre-filter (any must-have book present).
        - Applies per-arb filtering for must-have books and freshness.
        - Skips EV and fair-odds gates (not relevant for arbs).
        """
        if self._dirty_markets:
            self.rebuild_snapshot()

        cache = self._snapshot_cache.get(sport, {})
        candidates = set(cache.keys())

        # Arb index — only markets with arbitrage opportunities
        arb_keys = self._arb_index.get(sport, set())
        candidates.intersection_update(arb_keys)

        # Include-books filter (OR — any match)
        if include_books is not None:
            candidates &= self._keys_any_book(sport, include_books)

        # Must-have books pre-filter (OR — any match)
        # _filter_arbs handles per-arb book checks downstream
        if must_have_books is not None:
            candidates &= self._keys_any_book(sport, must_have_books)

        # Single-pass with per-arb filtering
        now = time.time()
        result: FullSnapshot = {}
        metadata: dict[str, dict] = {}
        markets = self._markets

        for key in candidates:
            snapshot = cache.get(key)
            if snapshot is None:
                continue
            market = markets.get(key)
            if market is None or market._cached is None:
                continue

            # Per-arb filtering (include/must-have books + freshness)
            snapshot = self._filter_arbs(
                snapshot,
                include_books,
                must_have_books,
                max_stale_oldest,
                now,
            )
            if snapshot is None:
                continue

            ev_0, ev_1, book_0, book_1 = market.get_best_ev(include_books)
            metadata[key] = {
                "ev0": ev_0,
                "ev1": ev_1,
                "book0": book_0,
                "book1": book_1,
            }
            result[key] = snapshot

        return result, metadata

    @staticmethod
    def _filter_arbs(
        snapshot: MarketSnapshot,
        include_books: set[str] | None,
        must_have_books: set[str] | None,
        max_stale_oldest: float | None,
        now: float,
    ) -> MarketSnapshot | None:
        """Filter individual arbs within a snapshot.

        Returns a new snapshot with filtered arbs, the original snapshot
        if nothing was filtered, or ``None`` if all arbs were removed.

        ``include_books`` requires **at least one** leg to use a book
        from the set (OR semantics, same as the market-level check).
        """
        if not (arbs := snapshot.get("arbitrages")):
            return snapshot

        if (
            include_books is None
            and must_have_books is None
            and max_stale_oldest is None
        ):
            return snapshot

        offers = snapshot["offers"]
        filtered = []
        for arb in arbs:
            offer_i = offers[arb["i"]]
            offer_j = offers[arb["j"]]

            # include_books: at least one leg from the selected set
            if include_books is not None:
                bi = offer_i["book"] in include_books
                bj = offer_j["book"] in include_books
                if not (bi and bj):
                    continue

            if must_have_books is not None:
                bi = offer_i["book"] in must_have_books
                bj = offer_j["book"] in must_have_books
                need_both = len(must_have_books) != 1  # i.e., size >= 2
                if need_both and not (bi and bj):
                    continue
                if not need_both and not (bi or bj):
                    continue

            # Freshness: oldest leg timestamp (includes exchanges)
            oldest_age = now - min(offer_i["ts"], offer_j["ts"])
            if max_stale_oldest is not None and oldest_age > max_stale_oldest:
                continue

            filtered.append(arb)

        if not filtered:
            return None
        if len(filtered) == len(arbs):
            return snapshot
        # Shallow copy — avoids mutating the shared snapshot cache
        return {**snapshot, "arbitrages": filtered}

    # ── Sport stats ──────────────────────────────────────────

    def get_sport_stats(self) -> list[SportStats]:
        """Per-sport aggregates for the Quick Stats dashboard.

        Iterates ``_snapshot_cache`` (sport-keyed) and reads each
        market's cached ``ComputeResult`` for EV bounds. O(N) where
        N = total cached markets.
        """
        if self._dirty_markets:
            self.rebuild_snapshot()

        results: list[SportStats] = []
        markets = self._markets

        for sport, sport_cache in self._snapshot_cache.items():
            total = len(sport_cache)
            if total == 0:
                continue

            ev_plus = 0
            best_ev = 0.0

            for key in sport_cache:
                market = markets.get(key)
                if market is None:
                    continue
                cr = market._cached
                if cr is None:
                    continue
                max_ev = max(cr.max_ev_0, cr.max_ev_1)
                if max_ev > 0:
                    ev_plus += 1
                if max_ev > best_ev:
                    best_ev = max_ev

            arb_count = len(self._arb_index.get(sport, set()))
            stats = SportStats(
                sport_key=sport,
                ev_plus_count=ev_plus,
                best_ev_pct=round(best_ev * 100, 2),
                total_markets=total,
                arb_count=arb_count,
            )
            results.append(stats)

        return results

    # ── Snapshot rebuild ────────────────────────────────────────

    def rebuild_snapshot(self) -> None:
        """Incrementally rebuild snapshot cache for dirty markets.

        Updates ``_snapshot_cache``, ``_type_index``, ``_book_index``, and
        ``_arb_index`` in place.
        """
        if not self._dirty_markets:
            return

        # Atomic swap — new updates go to fresh set
        batch = self._dirty_markets
        self._dirty_markets = set()

        cache = self._snapshot_cache
        type_idx = self._type_index
        book_idx = self._book_index
        arb_idx = self._arb_index
        markets = self._markets

        for market_key in batch:
            market = markets.get(market_key)
            if not market:
                self._remove_from_indexes(market_key)
                continue

            cached = market._cached
            sport = market.sport
            market_type = market.market_type
            if cached is None:
                self._remove_market_from_sport(market_key, sport, market_type)
                continue

            # Primary cache
            entry = self._build_snapshot_entry(market, cached)
            cache.setdefault(sport, {})[market_key] = entry

            # Type index (key-only set)
            market_type_idx = type_idx.setdefault(sport, {})
            market_type_idx.setdefault(market_type, set()).add(market_key)

            # Book index (key-only set)
            sport_book_idx = book_idx.setdefault(sport, {})
            for book_name in market.books:
                sport_book_idx.setdefault(book_name, set()).add(market_key)

            # Arb index
            arbs = entry.get("arbitrages")
            sport_arb_set = arb_idx.setdefault(sport, set())
            if arbs:
                sport_arb_set.add(market_key)
            else:
                sport_arb_set.discard(market_key)

    # ── Persistence ─────────────────────────────────────────────

    def load_snapshot(self, snapshot: FullSnapshot) -> None:
        """Restore state from a persisted snapshot dict."""
        for key, data in snapshot.items():
            self._markets[key] = MarketState.from_snapshot(key, data)
        self._dirty_markets.update(self._markets.keys())

    # ── Pruning ─────────────────────────────────────────────────

    def prune(
        self,
        max_age_seconds: float = 3600.0,
        live_max_age_seconds: float | None = None,
    ) -> tuple[int, list[str], set[str]]:
        """Remove markets not updated within staleness thresholds.

        Args:
            max_age_seconds: Staleness threshold for pre-game markets.
            live_max_age_seconds: Shorter threshold for markets whose
                commence_time has passed.  Falls back to max_age_seconds.

        Cleans markets, snapshot cache, dirty set, ticker index.
        Flushes history for pruned markets before removal.

        Returns:
            (pruned_count, stale_tickers, stale_keys)
        """
        now = time.time()
        cutoff = now - max_age_seconds
        live_cutoff = now - (live_max_age_seconds or max_age_seconds)
        markets = self._markets

        # Phase 1: Identify stale keys (read-only, no lock needed)
        stale_keys: set[str] = set()
        for k, m in markets.items():
            freshest = m.freshness[0]
            ct = m._commence_ts
            # Commenced game → use shorter live cutoff
            if ct > 0.0 and ct <= now:
                if freshest < live_cutoff:
                    stale_keys.add(k)
            elif freshest < cutoff:
                stale_keys.add(k)
        if not stale_keys:
            return 0, [], set()

        ticker_index = self._ticker_index
        hs = self._odds_history

        # Phase 2: Remove stale markets (under stripe lock per market)
        for key in stale_keys:
            with self._get_lock(key):
                market = markets.pop(key, None)
                if market is None:
                    continue  # Already removed by concurrent update
                self._remove_market_from_sport(key, market.sport, market.market_type)
                # Flush remaining history ticks before removing
                if hs:
                    hs.flush_and_remove(key)

        self._dirty_markets -= stale_keys

        # Phase 3: Clean ticker index
        stale_tickers = [t for t, (mk, _) in ticker_index.items() if mk in stale_keys]
        n_stale_tickers = len(stale_tickers)
        n_total_tickers = len(ticker_index)

        # >50% stale → rebuild is faster than individual deletes
        if n_total_tickers > 0 and n_stale_tickers >= (n_total_tickers >> 1):
            new_idx = {t: m for t, m in ticker_index.items() if m[0] not in stale_keys}
            self._ticker_index = new_idx
        else:
            for t in stale_tickers:
                del ticker_index[t]

        n_stale = len(stale_keys)
        logger.info(f"Pruned {n_stale} markets, {len(stale_tickers)} tickers")
        return n_stale, stale_tickers, stale_keys

    # ── Internal ────────────────────────────────────────────────

    def _remove_from_indexes(self, market_key: str) -> None:
        """Remove a deleted market from all indexes."""
        for sport_cache in self._snapshot_cache.values():
            sport_cache.pop(market_key, None)
        for sport_types in self._type_index.values():
            for type_keys in sport_types.values():
                type_keys.discard(market_key)
        for sport_books in self._book_index.values():
            for book_keys in sport_books.values():
                book_keys.discard(market_key)
        for arb_set in self._arb_index.values():
            arb_set.discard(market_key)

    def _remove_market_from_sport(
        self, market_key: str, sport: str, market_type: str
    ) -> None:
        """Remove an invalid market from its sport indexes."""
        cache = self._snapshot_cache
        type_idx = self._type_index
        book_idx = self._book_index
        arb_idx = self._arb_index

        if sport in cache:
            cache[sport].pop(market_key, None)
        mt_keys = type_idx.get(sport, {}).get(market_type)
        if mt_keys:
            mt_keys.discard(market_key)
        for book_keys in book_idx.get(sport, {}).values():
            book_keys.discard(market_key)
        if sport in arb_idx:
            arb_idx[sport].discard(market_key)

    def _get_or_create(self, update: MarketUpdate) -> MarketState:
        """Get existing or create market from update metadata.

        Metadata (teams, commence_time, etc.) is set only on
        creation.  Subsequent updates only modify odds.
        """
        if update.market_key in self._markets:
            return self._markets[update.market_key]

        market = MarketState()
        market.market_key = update.market_key
        market.sport = sys.intern(update.sport)
        market.event_id = update.event_id
        market.home_team = update.home_team
        market.away_team = update.away_team
        market.commence_time = update.commence_time
        market._commence_ts = _parse_commence_ts(update.commence_time)
        market.market_type = sys.intern(update.market_type)
        market.line = update.line
        market.player = update.player
        market.period = update.period

        self._markets[update.market_key] = market
        return market

    def __len__(self) -> int:
        return len(self._markets)
