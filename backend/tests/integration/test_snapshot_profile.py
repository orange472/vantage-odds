"""Profile get_market_snapshot() with real snapshot data.

Measures per-filter impact on latency. Uses the cached snapshot at
backend/cache/orderbook_snapshot.json (captured from a live session).

Usage:
    cd backend
    python -m pytest tests/integration/test_snapshot_profile.py -v -s
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from services.market.order_book import OrderBook

SNAPSHOT_PATH = (
    Path(__file__).resolve().parents[2] / "cache" / "orderbook_snapshot.json"
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def order_book() -> OrderBook:
    """Load real snapshot into an OrderBook and rebuild indexes."""
    if not SNAPSHOT_PATH.exists():
        pytest.skip(f"Snapshot not found: {SNAPSHOT_PATH}")

    with open(SNAPSHOT_PATH) as f:
        snapshot = json.load(f)

    ob = OrderBook()
    ob.load_snapshot(snapshot)
    ob.rebuild_snapshot()
    return ob


@pytest.fixture(scope="module")
def stats(order_book: OrderBook) -> dict:
    """Gather dataset stats for reference in test output."""
    cache = order_book._snapshot_cache
    total = sum(len(v) for v in cache.values())
    arb_count = sum(len(v) for v in order_book._arb_index.values())
    sports = list(cache.keys())
    books: set[str] = set()
    market_types: set[str] = set()
    for markets_dict in cache.values():
        for snap in markets_dict.values():
            for o in snap["offers"]:
                books.add(o["book"])
            market_types.add(snap["market_type"])
    return {
        "total_markets": total,
        "arb_markets": arb_count,
        "sports": sports,
        "books": sorted(books),
        "market_types": sorted(market_types),
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _bench(fn, *, warmup: int = 3, iterations: int = 50) -> dict:
    """Run fn, return timing stats in microseconds."""
    for _ in range(warmup):
        fn()

    result = None
    times_us: list[float] = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        result = fn()
        elapsed_us = (time.perf_counter() - t0) * 1e6
        times_us.append(elapsed_us)
    assert result is not None

    times_us.sort()
    n = len(times_us)
    return {
        "p50_us": times_us[n // 2],
        "p95_us": times_us[int(n * 0.95)],
        "p99_us": times_us[int(n * 0.99)],
        "min_us": times_us[0],
        "max_us": times_us[-1],
        "mean_us": sum(times_us) / n,
        "result_size": len(result[0]) if isinstance(result, tuple) else len(result),
    }


def _print_bench(label: str, stats: dict) -> None:
    """Print a benchmark row."""
    print(
        f"  {label:<45s}  "
        f"p50={stats['p50_us']:>8.0f}µs  "
        f"p95={stats['p95_us']:>8.0f}µs  "
        f"p99={stats['p99_us']:>8.0f}µs  "
        f"results={stats['result_size']}"
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestSnapshotProfile:
    """Profile get_market_snapshot under various filter combinations."""

    def test_dataset_stats(self, stats: dict):
        """Print dataset summary."""
        print(f"\n  Total markets: {stats['total_markets']}")
        print(f"  Markets with arbs: {stats['arb_markets']}")
        print(f"  Sports: {stats['sports']}")
        print(f"  Books ({len(stats['books'])}): {', '.join(stats['books'][:10])}...")
        print(
            f"  Market types ({len(stats['market_types'])}): {', '.join(stats['market_types'][:8])}..."
        )

    def test_no_filters(self, order_book: OrderBook, stats: dict):
        """Baseline: no filters at all."""
        sport = stats["sports"][0]
        result = _bench(lambda: order_book.get_market_snapshot(sport))
        print()
        _print_bench("no filters (baseline)", result)

    def test_market_type_filter(self, order_book: OrderBook, stats: dict):
        """Single market type filter."""
        sport = stats["sports"][0]
        print()
        for mt in ["moneyline", "spread", "total", "points"]:
            result = _bench(
                lambda mt=mt: order_book.get_market_snapshot(sport, market_types={mt})
            )
            _print_bench(f"type={mt}", result)

    def test_book_filter_small(self, order_book: OrderBook, stats: dict):
        """Small book filter (< threshold, uses stream filter)."""
        sport = stats["sports"][0]
        all_books = stats["books"]
        print()
        for n in [1, 2, 3, 4]:
            book_set = set(all_books[:n])
            result = _bench(
                lambda bs=book_set: order_book.get_market_snapshot(
                    sport, include_books=bs
                )
            )
            _print_bench(f"books={n} (stream)", result)

    def test_book_filter_large(self, order_book: OrderBook, stats: dict):
        """Large book filter (>= threshold, uses set intersection)."""
        sport = stats["sports"][0]
        all_books = stats["books"]
        print()
        for n in [5, 8, 12, len(all_books)]:
            n = min(n, len(all_books))
            book_set = set(all_books[:n])
            result = _bench(
                lambda bs=book_set: order_book.get_market_snapshot(
                    sport, include_books=bs
                )
            )
            _print_bench(f"books={n} (index)", result)

    def test_ev_filter(self, order_book: OrderBook, stats: dict):
        """EV filter at various thresholds."""
        sport = stats["sports"][0]
        print()
        for ev in [0.0, 0.02, 0.05, 0.10]:
            result = _bench(
                lambda ev=ev: order_book.get_market_snapshot(sport, min_ev=ev)
            )
            _print_bench(f"min_ev={ev:.0%}", result)

    def test_arbs_only(self, order_book: OrderBook, stats: dict):
        """Arbs-only filter using arb snapshot method."""
        sport = stats["sports"][0]
        result = _bench(lambda: order_book.get_arb_snapshot(sport))
        print()
        _print_bench("get_arb_snapshot (index)", result)

    def test_combined_type_plus_books(self, order_book: OrderBook, stats: dict):
        """Combined: market type + book filter."""
        sport = stats["sports"][0]
        all_books = stats["books"]
        book_set = set(all_books[:3])
        print()
        result = _bench(
            lambda: order_book.get_market_snapshot(
                sport, market_types={"moneyline"}, include_books=book_set
            )
        )
        _print_bench("type=moneyline + books=3", result)

    def test_combined_type_books_ev(self, order_book: OrderBook, stats: dict):
        """Combined: market type + books + EV filter."""
        sport = stats["sports"][0]
        all_books = stats["books"]
        book_set = set(all_books[:5])
        print()
        result = _bench(
            lambda: order_book.get_market_snapshot(
                sport, market_types={"points"}, include_books=book_set, min_ev=0.02
            )
        )
        _print_bench("type=points + books=5 + ev=2%", result)

    def test_combined_arbs_plus_books(self, order_book: OrderBook, stats: dict):
        """Combined: arbs only + book filter."""
        sport = stats["sports"][0]
        all_books = stats["books"]
        book_set = set(all_books[:5])
        print()
        result = _bench(
            lambda: order_book.get_arb_snapshot(sport, include_books=book_set)
        )
        _print_bench("arb_snapshot + books=5", result)

    def test_freshness_filter(self, order_book: OrderBook, stats: dict):
        """Freshness filter (stale data will fail fast)."""
        sport = stats["sports"][0]
        print()
        for secs in [60, 300, 3600, 86400]:
            result = _bench(
                lambda s=secs: order_book.get_market_snapshot(
                    sport, max_stale_newest=float(s)
                )
            )
            _print_bench(f"freshness<{secs}s", result)

    def test_worst_case_all_filters(self, order_book: OrderBook, stats: dict):
        """Worst case: all filters active simultaneously (arb snapshot)."""
        sport = stats["sports"][0]
        all_books = stats["books"]
        book_set = set(all_books[:8])
        print()
        result = _bench(
            lambda: order_book.get_arb_snapshot(
                sport,
                include_books=book_set,
                max_stale_newest=3600.0,
            )
        )
        _print_bench("arb_snapshot ALL filters (worst case)", result)
