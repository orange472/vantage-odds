"""Tests for order_book.py - OrderBook state management."""

import time

from clients.bolt.odds.parser import parse_bolt_message
from services.market.market_state import MarketState
from services.market.order_book import OrderBook
from services.market.types import (
    MIN_VALID_ODDS,
    BookOdds,
    ComputeResult,
    MarketSnapshot,
)


def _update_both_sides(
    market: MarketState,
    book: str,
    odds_0: float,
    odds_1: float,
    timestamp: float,
) -> bool:
    """Test helper: Update both sides of a market at once.

    Mimics the old MarketState.update() method for test convenience.
    Uses generic labels "outcome_0" and "outcome_1".

    Returns False if either odds is invalid (<= 1.0), matching old behavior.
    """
    # Reject if either odds is invalid (matching old update() behavior)
    if odds_0 <= MIN_VALID_ODDS or odds_1 <= MIN_VALID_ODDS:
        return False

    # Ensure labels are assigned
    market.get_or_assign_index("outcome_0")
    market.get_or_assign_index("outcome_1")
    # Update both sides - either change counts as "changed"
    # Note: update_by_label returns int | None, and 0 is falsy, so use `is not None`
    side1 = market.update_by_label(book, "outcome_0", odds_0, timestamp)
    side2 = market.update_by_label(book, "outcome_1", odds_1, timestamp)
    return side1 is not None or side2 is not None


class TestMarketState:
    """Tests for MarketState dataclass."""

    def test_initial_state(self):
        """New MarketState should be empty."""
        market = MarketState()
        assert market._n_valid == 0
        assert len(market.books) == 0
        assert market._capacity == MarketState.INITIAL_CAPACITY

    def test_update_new_book(self):
        """Should add new book to market."""
        market = MarketState()
        changed = _update_both_sides(market, "draftkings", 2.0, 1.9, time.time())

        assert changed is True
        assert market._n_valid == 1
        assert "draftkings" in market.books
        assert market._book_idx["draftkings"] == 0

    def test_update_existing_book_changed(self):
        """Should update existing book when odds change."""
        market = MarketState()
        _update_both_sides(market, "draftkings", 2.0, 1.9, time.time())

        # Update with different odds
        changed = _update_both_sides(market, "draftkings", 2.1, 1.85, time.time())

        assert changed is True
        assert market._n_valid == 1  # Still one book
        assert market._odds[0, 0] == 2.1
        assert market._odds[0, 1] == 1.85

    def test_update_existing_book_unchanged(self):
        """Should return False when odds haven't changed."""
        market = MarketState()
        _update_both_sides(market, "draftkings", 2.0, 1.9, time.time())

        # Update with same odds
        changed = _update_both_sides(market, "draftkings", 2.0, 1.9, time.time())

        assert changed is False

    def test_update_invalid_odds(self):
        """Should reject odds <= 1.0."""
        market = MarketState()

        # Zero odds
        changed = _update_both_sides(market, "draftkings", 0.0, 1.9, time.time())
        assert changed is False

        # Odds <= 1.0
        changed = _update_both_sides(market, "draftkings", 1.0, 1.9, time.time())
        assert changed is False

        # Negative odds
        changed = _update_both_sides(market, "draftkings", -2.0, 1.9, time.time())
        assert changed is False

    def test_update_multiple_books(self):
        """Should track multiple books."""
        market = MarketState()
        _update_both_sides(market, "draftkings", 2.0, 1.9, time.time())
        _update_both_sides(market, "fanduel", 2.1, 1.85, time.time())
        _update_both_sides(market, "betmgm", 1.95, 2.0, time.time())

        assert market._n_valid == 3
        assert len(market.books) == 3
        assert "draftkings" in market.books
        assert "fanduel" in market.books
        assert "betmgm" in market.books

    def test_grow_capacity(self):
        """Should double capacity when full."""
        market = MarketState()
        initial_capacity = market._capacity

        # Add more books than initial capacity
        for i in range(initial_capacity + 1):
            _update_both_sides(market, f"book_{i}", 2.0, 1.9, time.time())

        assert market._capacity == initial_capacity * 2
        assert market._n_valid == initial_capacity + 1

    def test_get_odds(self):
        """Should return view of valid odds only."""
        market = MarketState()
        _update_both_sides(market, "draftkings", 2.0, 1.9, time.time())
        _update_both_sides(market, "fanduel", 2.1, 1.85, time.time())

        odds = market.get_odds()
        assert odds.shape == (2, 2)
        assert odds[0, 0] == 2.0
        assert odds[1, 1] == 1.85

    def test_compute_with_two_books(self):
        """Should compute fair odds with 2+ books."""
        market = MarketState()
        _update_both_sides(market, "draftkings", 2.0, 1.9, time.time())
        _update_both_sides(market, "fanduel", 2.1, 1.85, time.time())

        result = market.compute()

        assert result.fair_odds_0 > 1.0
        assert result.fair_odds_1 > 1.0
        assert result.arb_data.shape[1] == 3

    def test_compute_with_one_book(self):
        """Should return empty result with < 2 books."""
        market = MarketState()
        _update_both_sides(market, "draftkings", 2.0, 1.9, time.time())

        result = market.compute()

        assert result.fair_odds_0 == 0.0
        assert result.fair_odds_1 == 0.0
        assert not result.has_arbs

    def test_compute_cached(self):
        """Should cache compute results until next update."""
        market = MarketState()
        _update_both_sides(market, "draftkings", 2.0, 1.9, time.time())
        _update_both_sides(market, "fanduel", 2.1, 1.85, time.time())

        result1 = market.compute()
        result2 = market.compute()

        # Should be the exact same object (cached)
        assert result1 is result2

    def test_compute_cache_invalidated(self):
        """Should invalidate cache on update."""
        market = MarketState()
        _update_both_sides(market, "draftkings", 2.0, 1.9, time.time())
        _update_both_sides(market, "fanduel", 2.1, 1.85, time.time())

        result1 = market.compute()
        _update_both_sides(market, "fanduel", 2.2, 1.8, time.time())
        result2 = market.compute()

        # Should be different objects (cache invalidated)
        assert result1 is not result2

    def test_get_offers(self):
        """Should return list of BookOdds."""
        market = MarketState()
        _update_both_sides(market, "draftkings", 2.0, 1.9, time.time())
        _update_both_sides(market, "fanduel", 2.1, 1.85, time.time())

        offers = market.get_offers()

        assert len(offers) == 2
        assert all(isinstance(o, BookOdds) for o in offers)
        assert offers[0].book == "draftkings"
        assert offers[0].odds_0 == 2.0
        assert offers[0].odds_1 == 1.9

    def test_freshness_timestamps(self):
        """Should track freshest and oldest timestamps."""
        market = MarketState()
        t1 = time.time()
        _update_both_sides(market, "draftkings", 2.0, 1.9, t1)

        t2 = t1 + 1.0
        _update_both_sides(market, "fanduel", 2.1, 1.85, t2)

        freshest_ts, oldest_ts = market.freshness
        assert freshest_ts == t2
        assert oldest_ts == t1


class TestOrderBook:
    """Tests for OrderBook class."""

    def test_process_data_creates_market(self):
        """Should create market from MarketUpdate."""
        book = OrderBook()
        msg = self._make_bolt_message("draftkings", "+100", "-120")
        msg2 = self._make_bolt_message("fanduel", "+105", "-115")

        book.process_data(msg, parse_bolt_message)
        results = book.process_data(msg2, parse_bolt_message)

        assert len(book) == 1
        assert len(results) == 1

    def test_process_data_batches_updates(self):
        """Should apply all updates before computing."""
        book = OrderBook()

        # First message creates market
        msg1 = self._make_bolt_message("draftkings", "+100", "-120")
        book.process_data(msg1, parse_bolt_message)

        # Second message adds another book
        msg2 = self._make_bolt_message("fanduel", "+105", "-115")
        results = book.process_data(msg2, parse_bolt_message)

        # Should have computed once for the market
        assert len(results) == 1
        market, result = list(results.values())[0]
        assert result.fair_odds_0 > 0

    def test_process_data_filters_invalid_odds(self):
        """Should filter the invalid side but keep the valid side."""
        book = OrderBook()

        # Create a message with one invalid odds (parsed as 0.0) and one valid
        msg = {
            "data": {
                "sport": "NBA",
                "sportsbook": "draftkings",
                "info": {"universal_id": "game123"},
                "home_team": "Lakers",
                "away_team": "Celtics",
                "outcomes": {
                    "1": {
                        "outcome_name": "Moneyline",
                        "outcome_target": "Lakers",
                        "odds": "invalid",
                    },
                    "2": {
                        "outcome_name": "Moneyline",
                        "outcome_target": "Celtics",
                        "odds": "+130",
                    },
                },
            }
        }

        results = book.process_data(msg, parse_bolt_message)
        # Market created with valid side, but no fair odds (only 1 partial book)
        assert len(results) == 1
        market, result = list(results.values())[0]
        assert result.fair_odds_0 == 0.0  # No fair odds with 1 partial book

    def test_get_market(self):
        """Should retrieve market by key."""
        book = OrderBook()
        msg = self._make_bolt_message("draftkings", "+100", "-120")
        book.process_data(msg, parse_bolt_message)

        # market_key format: {event_id}:{local_key}
        market = book.get_market("game123:moneyline")
        assert market is not None
        assert market.market_key == "game123:moneyline"

    def test_get_market_not_found(self):
        """Should return None for unknown market."""
        book = OrderBook()
        market = book.get_market("nonexistent")
        assert market is None

    def test_register_and_lookup_ticker(self):
        """Should register and lookup ticker mappings."""
        book = OrderBook()
        book.register_ticker("KALSHI-123", "game123:moneyline", yes_side=0)

        key = book.get_ticker_market_key("KALSHI-123")
        assert key == "game123:moneyline"

    def test_update_by_ticker(self):
        """Should update market via ticker."""
        book = OrderBook()
        msg = self._make_bolt_message("draftkings", "+100", "-120")
        book.process_data(msg, parse_bolt_message)

        # Register ticker with yes_side=0 (Lakers = YES)
        # market_key format: {event_id}:{local_key}
        book.register_ticker("KALSHI-123", "game123:moneyline", yes_side=0)

        # Add second book
        msg2 = self._make_bolt_message("fanduel", "+105", "-115")
        book.process_data(msg2, parse_bolt_message)

        # Update via ticker (yes_odds=2.05, no_odds=1.95)
        result = book.update_by_ticker("KALSHI-123", "kalshi", 2.05, 1.95)

        assert result is not None
        market, comp = result
        # Kalshi is stored in regular books[] array (tagged as exchange via mask)
        assert "kalshi" in market.books
        kalshi_idx = market._book_idx["kalshi"]
        assert market._exchange_mask[kalshi_idx]
        # Fair odds should exclude Kalshi (exchange) but arbs may include it
        assert comp.fair_odds_0 > 1.0

    def test_get_snapshot(self):
        """Should export snapshot of all markets."""
        book = OrderBook()
        msg1 = self._make_bolt_message("draftkings", "+100", "-120")
        msg2 = self._make_bolt_message("fanduel", "+105", "-115")
        book.process_data(msg1, parse_bolt_message)
        book.process_data(msg2, parse_bolt_message)

        snapshot, ev_metadata = book.get_market_snapshot("NBA")

        assert len(snapshot) == 1
        # market_key format: {event_id}:{local_key}
        market_data = snapshot["game123:moneyline"]
        assert market_data["sport"] == "NBA"
        assert len(market_data["offers"]) == 2

    def test_get_snapshot_with_filter(self):
        """Should filter snapshot by sport."""
        book = OrderBook()

        # Add NBA market
        msg_nba = self._make_bolt_message("draftkings", "+100", "-120", sport="NBA")
        msg_nba2 = self._make_bolt_message("fanduel", "+105", "-115", sport="NBA")
        book.process_data(msg_nba, parse_bolt_message)
        book.process_data(msg_nba2, parse_bolt_message)

        # Filter for NFL (should be empty since we only have NBA)
        snapshot, _ = book.get_market_snapshot("NFL")
        assert len(snapshot) == 0

        # Filter for NBA
        snapshot, _ = book.get_market_snapshot("NBA")
        assert len(snapshot) == 1

    def test_load_snapshot(self):
        """Should restore state from snapshot."""
        book = OrderBook()

        # Create snapshot manually (offers use dict format from BookOdds._asdict())
        snapshot = {
            "moneyline": MarketSnapshot(
                sport="NBA",
                event_id="game123",
                label_0="Lakers",
                label_1="Celtics",
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                market_type="moneyline",
                line=None,
                player=None,
                period=None,
                fair_odds_0=2.0,
                fair_odds_1=1.9,
                freshest_ts=time.time(),
                oldest_ts=time.time(),
                n_books=2,
                std_0=0.0,
                std_1=0.0,
                offers=[
                    {"book": "draftkings", "odds_0": 2.0, "odds_1": 1.9},
                    {"book": "fanduel", "odds_0": 2.05, "odds_1": 1.87},
                ],
                arbitrages=[],
                kalshi={},
            )
        }

        book.load_snapshot(snapshot)

        assert len(book) == 1
        market = book.get_market("moneyline")
        assert market is not None
        assert len(market.books) == 2
        assert market.labels[0] == "Lakers"

    def test_len(self):
        """Should return number of markets."""
        book = OrderBook()
        assert len(book) == 0

        msg = self._make_bolt_message("draftkings", "+100", "-120")
        book.process_data(msg, parse_bolt_message)
        assert len(book) == 1

    def test_update_callback_invoked(self):
        """Should invoke callback for every recomputed market."""
        book = OrderBook()
        callback_calls: list[tuple[str, MarketState, ComputeResult]] = []

        def callback(key: str, market: MarketState, result: ComputeResult) -> None:
            callback_calls.append((key, market, result))

        book.set_update_callback(callback)

        # First book - callback fires (no fair odds yet, but market recomputed)
        msg1 = self._make_bolt_message("draftkings", "+100", "-120")
        book.process_data(msg1, parse_bolt_message)
        assert len(callback_calls) == 1
        _, _, result0 = callback_calls[0]
        assert result0.fair_odds_0 == 0.0
        assert not result0.has_arbs

        # Second book - callback fires again (now with fair odds)
        msg2 = self._make_bolt_message("fanduel", "+105", "-115")
        book.process_data(msg2, parse_bolt_message)
        assert len(callback_calls) == 2
        key, market, result = callback_calls[1]
        assert key == "game123:moneyline"  # market_key format: {event_id}:{local_key}
        assert "draftkings" in market.books
        assert "fanduel" in market.books
        assert result.fair_odds_0 > 0

    def test_update_callback_not_invoked_when_none(self):
        """Should not fail when callback is None."""
        book = OrderBook()
        book.set_update_callback(None)

        msg1 = self._make_bolt_message("draftkings", "+100", "-120")
        msg2 = self._make_bolt_message("fanduel", "+105", "-115")
        book.process_data(msg1, parse_bolt_message)
        book.process_data(msg2, parse_bolt_message)
        # Should complete without error

    def test_load_snapshot_preserves_timestamp(self):
        """load_snapshot should preserve the timestamp in market updates."""
        book = OrderBook()
        test_timestamp = 1706300000.0  # Fixed timestamp for testing

        snapshot = {
            "moneyline": MarketSnapshot(
                sport="NBA",
                event_id="game123",
                label_0="Lakers",
                label_1="Celtics",
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                market_type="moneyline",
                line=None,
                player=None,
                period=None,
                fair_odds_0=2.0,
                fair_odds_1=1.9,
                freshest_ts=test_timestamp,
                oldest_ts=test_timestamp,
                n_books=2,
                std_0=0.0,
                std_1=0.0,
                offers=[
                    {"book": "draftkings", "odds_0": 2.0, "odds_1": 1.9},
                    {"book": "fanduel", "odds_0": 2.05, "odds_1": 1.87},
                ],
                arbitrages=[],
                kalshi={},
            )
        }

        book.load_snapshot(snapshot)

        market = book.get_market("moneyline")
        assert market is not None
        assert market.freshness[0] == test_timestamp

    def test_load_snapshot_populates_label_index(self):
        """load_snapshot should populate _label_to_idx for consistency."""
        book = OrderBook()

        snapshot = {
            "moneyline": MarketSnapshot(
                sport="NBA",
                event_id="game123",
                label_0="Lakers",
                label_1="Celtics",
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                market_type="moneyline",
                line=None,
                player=None,
                period=None,
                fair_odds_0=2.0,
                fair_odds_1=1.9,
                freshest_ts=time.time(),
                oldest_ts=time.time(),
                n_books=1,
                std_0=0.0,
                std_1=0.0,
                offers=[
                    {"book": "draftkings", "odds_0": 2.0, "odds_1": 1.9},
                ],
                arbitrages=[],
                kalshi={},
            )
        }

        book.load_snapshot(snapshot)
        market = book.get_market("moneyline")
        assert market is not None

        # _label_to_idx is keyed by normalized label for fuzzy matching
        assert market._label_to_idx["lakers"] == 0
        assert market._label_to_idx["celtics"] == 1
        # Display labels preserve original casing
        assert market.labels[0] == "Lakers"
        assert market.labels[1] == "Celtics"

        # update_by_label should use existing indices, not create new ones
        # Returns outcome_idx (int) on success, None on failure
        outcome_idx = market.update_by_label("fanduel", "Lakers", 2.05, time.time())
        assert outcome_idx is not None  # Success
        assert outcome_idx == 0  # Updated outcome 0 (Lakers)
        assert market._odds[market._book_idx["fanduel"], 0] == 2.05

    def test_player_name_variations_update_same_market(self):
        """Different spellings of the same player must update the same market.

        Regression test: "Kelly Oubre Jr" vs "Kelly Oubre Jr." from different
        books were creating separate labels, causing silently dropped odds
        and false arbitrage detection.
        """
        book = OrderBook()

        def make_player_prop_msg(player_name, sportsbook, odds_over, odds_under):
            return {
                "data": {
                    "sport": "NBA",
                    "sportsbook": sportsbook,
                    "home_team": "Charlotte Hornets",
                    "away_team": "Boston Celtics",
                    "info": {"universal_id": "event1"},
                    "outcomes": {
                        f"{player_name} O 18.5": {
                            "odds": odds_over,
                            "outcome_name": "Points",
                            "outcome_line": "18.5",
                            "outcome_over_under": "O",
                            "outcome_target": player_name,
                        },
                        f"{player_name} U 18.5": {
                            "odds": odds_under,
                            "outcome_name": "Points",
                            "outcome_line": "18.5",
                            "outcome_over_under": "U",
                            "outcome_target": player_name,
                        },
                    },
                },
            }

        ts = time.time()
        # Book 1: "Kelly Oubre Jr" (no dot)
        book.process_data(
            make_player_prop_msg("Kelly Oubre Jr", "draftkings", "-115", "-105"),
            parse_bolt_message,
            ts,
        )
        # Book 2: "Kelly Oubre Jr." (with dot)
        book.process_data(
            make_player_prop_msg("Kelly Oubre Jr.", "fanduel", "-110", "-110"),
            parse_bolt_message,
            ts + 1,
        )

        # Should be ONE market with TWO books
        market_key = "event1:points:kelly oubre jr:18.5"
        market = book.get_market(market_key)
        assert market is not None
        assert len(market) == 2  # 2 books
        assert "draftkings" in market.books
        assert "fanduel" in market.books

        # Both sides should have odds from both books
        dk_idx = market._book_idx["draftkings"]
        fd_idx = market._book_idx["fanduel"]
        assert market._odds[dk_idx, 0] > 1.0
        assert market._odds[dk_idx, 1] > 1.0
        assert market._odds[fd_idx, 0] > 1.0
        assert market._odds[fd_idx, 1] > 1.0

    @staticmethod
    def _make_bolt_message(
        sportsbook: str,
        odds_home: str,
        odds_away: str,
        sport: str = "NBA",
        event_id: str = "game123",
        home_team: str = "Lakers",
        away_team: str = "Celtics",
    ) -> dict:
        """Helper to create Bolt Odds message format."""
        return {
            "data": {
                "sport": sport,
                "sportsbook": sportsbook,
                "info": {"universal_id": event_id},
                "home_team": home_team,
                "away_team": away_team,
                "outcomes": {
                    "1": {
                        "outcome_name": "Moneyline",
                        "outcome_target": home_team,
                        "odds": odds_home,
                    },
                    "2": {
                        "outcome_name": "Moneyline",
                        "outcome_target": away_team,
                        "odds": odds_away,
                    },
                },
            }
        }


class TestMarketStatePartialUpdates:
    """Tests for MarketState.update_by_label() partial update handling."""

    def test_update_by_label_existing_book_outcome_0(self):
        """Should update outcome 0 for existing book."""
        market = MarketState()
        # Set up labels first and add a complete book
        market.get_or_assign_index("Lakers")
        market.get_or_assign_index("Celtics")
        market.update_by_label("draftkings", "Lakers", 2.0, time.time())
        market.update_by_label("draftkings", "Celtics", 1.9, time.time())

        # update_by_label returns outcome_idx (int) on success, None on failure
        outcome_idx = market.update_by_label("draftkings", "Lakers", 2.1, time.time())

        assert outcome_idx is not None  # Success
        assert outcome_idx == 0  # Updated outcome 0
        assert market._odds[0, 0] == 2.1
        assert market._odds[0, 1] == 1.9  # Unchanged

    def test_update_by_label_existing_book_outcome_1(self):
        """Should update outcome 1 for existing book."""
        market = MarketState()
        # Set up labels first and add a complete book
        market.get_or_assign_index("Lakers")
        market.get_or_assign_index("Celtics")
        market.update_by_label("draftkings", "Lakers", 2.0, time.time())
        market.update_by_label("draftkings", "Celtics", 1.9, time.time())

        # update_by_label returns outcome_idx (int) on success, None on failure
        outcome_idx = market.update_by_label("draftkings", "Celtics", 1.85, time.time())

        assert outcome_idx is not None  # Success
        assert outcome_idx == 1  # Updated outcome 1
        assert market._odds[0, 0] == 2.0  # Unchanged
        assert market._odds[0, 1] == 1.85

    def test_update_by_label_new_book_creates_partial(self):
        """Should create new book with partial data (other side = 0.0)."""
        market = MarketState()
        # Set up labels first and add a complete book
        market.get_or_assign_index("Lakers")
        market.get_or_assign_index("Celtics")
        market.update_by_label("draftkings", "Lakers", 2.0, time.time())
        market.update_by_label("draftkings", "Celtics", 1.9, time.time())

        # Add a new book with just one outcome
        # update_by_label returns outcome_idx (int) on success, None on failure
        outcome_idx = market.update_by_label("fanduel", "Lakers", 2.1, time.time())

        assert outcome_idx is not None  # Success
        assert outcome_idx == 0  # Updated outcome 0
        assert "fanduel" in market.books
        # Check that side 0 has odds, side 1 is 0.0
        idx = market._book_idx["fanduel"]
        assert market._odds[idx, 0] == 2.1
        assert market._odds[idx, 1] == 0.0  # Not yet filled

    def test_update_by_label_unchanged_odds(self):
        """Should return None when odds haven't changed."""
        market = MarketState()
        market.get_or_assign_index("Lakers")
        market.update_by_label("draftkings", "Lakers", 2.0, time.time())

        result = market.update_by_label("draftkings", "Lakers", 2.0, time.time())

        assert result is None  # No change

    def test_update_by_label_invalid_odds(self):
        """Should reject odds <= 1.0 (return None)."""
        market = MarketState()
        market.get_or_assign_index("Lakers")
        market.update_by_label("draftkings", "Lakers", 2.0, time.time())

        assert market.update_by_label("draftkings", "Lakers", 0.0, time.time()) is None
        assert market.update_by_label("draftkings", "Lakers", 1.0, time.time()) is None
        assert market.update_by_label("draftkings", "Lakers", -2.0, time.time()) is None

    def test_update_by_label_third_label_rejected(self):
        """Should reject third label when market already has 2 different labels."""
        market = MarketState()
        # Assign 2 labels
        market.get_or_assign_index("Lakers")
        market.get_or_assign_index("Celtics")

        # Third label should be rejected (return None)
        result = market.update_by_label("draftkings", "Warriors", 2.1, time.time())

        assert result is None
        assert "draftkings" not in market.books

    def test_update_by_label_invalidates_cache(self):
        """Should invalidate compute cache on partial update."""
        market = MarketState()
        # Set up labels and add two complete books
        market.get_or_assign_index("Lakers")
        market.get_or_assign_index("Celtics")
        market.update_by_label("draftkings", "Lakers", 2.0, time.time())
        market.update_by_label("draftkings", "Celtics", 1.9, time.time())
        market.update_by_label("fanduel", "Lakers", 2.1, time.time())
        market.update_by_label("fanduel", "Celtics", 1.85, time.time())

        result1 = market.compute()
        market.update_by_label("draftkings", "Lakers", 2.15, time.time())
        result2 = market.compute()

        assert result1 is not result2

    def test_get_book_odds(self):
        """Should return current odds for a book."""
        market = MarketState()
        _update_both_sides(market, "draftkings", 2.0, 1.9, time.time())

        odds = market.get_book_odds("draftkings")

        assert odds == (2.0, 1.9)

    def test_get_book_odds_not_found(self):
        """Should return None for unknown book."""
        market = MarketState()
        _update_both_sides(market, "draftkings", 2.0, 1.9, time.time())

        assert market.get_book_odds("fanduel") is None

    def test_compute_excludes_incomplete_books(self):
        """Compute should exclude books where one side is 0.0."""
        market = MarketState()
        # Set up labels first
        market.get_or_assign_index("Lakers")
        market.get_or_assign_index("Celtics")
        # Add two complete books
        market.update_by_label("draftkings", "Lakers", 2.0, time.time())
        market.update_by_label("draftkings", "Celtics", 1.9, time.time())
        market.update_by_label("fanduel", "Lakers", 2.1, time.time())
        market.update_by_label("fanduel", "Celtics", 1.85, time.time())
        # Add one incomplete book (only side 0)
        market.update_by_label("betmgm", "Lakers", 2.05, time.time())

        # We have 3 books total, but only 2 are complete
        assert market._n_valid == 3

        # Compute should work with 2 complete books (ignoring incomplete)
        result = market.compute()
        assert result.fair_odds_0 > 1.0
        assert result.fair_odds_1 > 1.0

        # Arbitrage indices should reference original array
        # (if any arbs exist, indices should be valid for books[] lookup)
        for k in range(result.arb_data.shape[0]):
            assert 0 <= int(result.arb_data[k, 0]) < market._n_valid
            assert 0 <= int(result.arb_data[k, 1]) < market._n_valid


class TestOrderBookPartialUpdates:
    """Tests for OrderBook handling of partial updates (single outcome per message)."""

    def test_partial_update_existing_market(self):
        """Should apply partial update to existing market."""

        book = OrderBook()

        # Create market with both outcomes first
        msg = TestOrderBook._make_bolt_message("draftkings", "+100", "-120")
        book.process_data(msg, parse_bolt_message)

        # Add second book for compute to work
        msg2 = TestOrderBook._make_bolt_message("fanduel", "+105", "-115")
        book.process_data(msg2, parse_bolt_message)

        market = book.get_market("game123:moneyline")
        assert market is not None

        # Apply partial update via update_by_label
        # Note: labels now preserve original casing
        # update_by_label returns outcome_idx (int) on success, None on failure
        outcome_idx = market.update_by_label("draftkings", "Lakers", 2.15, time.time())
        assert outcome_idx is not None  # Success
        assert outcome_idx == 0  # Updated outcome 0 (Lakers)
        assert market._odds[market._book_idx["draftkings"], 0] == 2.15

    def test_partial_update_creates_market(self):
        """Should create market from partial updates using label-based indexing."""
        from schemas.odds import MarketUpdate

        book = OrderBook()

        # Create a parser that yields partial updates (single outcome each)
        def partial_parser(data: dict, ts: float):
            # First partial update - "Over 225.5" gets index 0 (first seen)
            yield MarketUpdate(
                sport="NBA",
                event_id="game456",
                book="draftkings",
                market_key="game456:total:225.5",
                outcomes=("Over 225.5",),
                odds=(1.91,),
                market_type="total",
                line=225.5,
                player=None,
                period=None,
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                timestamp=ts,
            )
            # Second partial update - "Under 225.5" gets index 1 (second seen)
            yield MarketUpdate(
                sport="NBA",
                event_id="game456",
                book="draftkings",
                market_key="game456:total:225.5",
                outcomes=("Under 225.5",),
                odds=(1.91,),
                market_type="total",
                line=225.5,
                player=None,
                period=None,
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                timestamp=ts,
            )

        book.process_data({}, partial_parser)

        # Market should exist with labels set
        market = book.get_market("game456:total:225.5")
        assert market is not None
        assert market.labels[0] == "Over 225.5"
        assert market.labels[1] == "Under 225.5"
        assert "draftkings" in market.books

    def test_partial_update_via_process_data(self):
        """Should handle partial MarketUpdate via process_data."""
        from schemas.odds import MarketUpdate

        book = OrderBook()

        # Create a parser that yields partial updates for a spread market
        def partial_parser(data: dict, ts: float):
            # First side - "Lakers -5.5" gets index 0
            yield MarketUpdate(
                sport="NBA",
                event_id="game789",
                book="fanduel",
                market_key="game789:spread:5.5",
                outcomes=("Lakers -5.5",),
                odds=(1.91,),
                market_type="spread",
                line=5.5,
                player=None,
                period=None,
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                timestamp=ts,
            )
            # Second side - "Celtics +5.5" gets index 1
            yield MarketUpdate(
                sport="NBA",
                event_id="game789",
                book="fanduel",
                market_key="game789:spread:5.5",
                outcomes=("Celtics +5.5",),
                odds=(1.91,),
                market_type="spread",
                line=5.5,
                player=None,
                period=None,
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                timestamp=ts,
            )

        book.process_data({}, partial_parser)

        market = book.get_market("game789:spread:5.5")
        assert market is not None
        assert "fanduel" in market.books
        assert market.labels[0] == "Lakers -5.5"
        assert market.labels[1] == "Celtics +5.5"

    def test_partial_update_fills_missing_label(self):
        """Should fill in missing label when second partial arrives."""
        from schemas.odds import MarketUpdate

        book = OrderBook()

        # First partial creates market with labels[0] only
        def parser1(data: dict, ts: float):
            yield MarketUpdate(
                sport="NBA",
                event_id="game999",
                book="dk",
                market_key="game999:moneyline",
                outcomes=("Lakers",),
                odds=(2.0,),
                market_type="moneyline",
                line=None,
                player=None,
                period=None,
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                timestamp=ts,
            )

        book.process_data({}, parser1)
        market = book.get_market("game999:moneyline")
        assert market is not None
        assert market.labels[0] == "Lakers"
        assert market.labels[1] == ""  # Not yet filled

        # Second partial fills labels[1]
        def parser2(data: dict, ts: float):
            yield MarketUpdate(
                sport="NBA",
                event_id="game999",
                book="dk",
                market_key="game999:moneyline",
                outcomes=("Celtics",),
                odds=(1.9,),
                market_type="moneyline",
                line=None,
                player=None,
                period=None,
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                timestamp=ts,
            )

        book.process_data({}, parser2)
        assert market.labels[1] == "Celtics"

    def test_label_based_indexing_reuses_existing(self):
        """Should reuse existing index when same label is seen again."""
        from schemas.odds import MarketUpdate

        book = OrderBook()

        # First partial creates market with label_0
        def parser1(data: dict, ts: float):
            yield MarketUpdate(
                sport="NBA",
                event_id="game111",
                book="dk",
                market_key="game111:moneyline",
                outcomes=("Lakers",),
                odds=(2.0,),
                market_type="moneyline",
                line=None,
                player=None,
                period=None,
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                timestamp=ts,
            )

        book.process_data({}, parser1)
        market = book.get_market("game111:moneyline")
        assert market is not None

        # Same label again from different book - should reuse index 0
        def parser2(data: dict, ts: float):
            yield MarketUpdate(
                sport="NBA",
                event_id="game111",
                book="fanduel",
                market_key="game111:moneyline",
                outcomes=("Lakers",),
                odds=(2.05,),
                market_type="moneyline",
                line=None,
                player=None,
                period=None,
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                timestamp=ts,
            )

        book.process_data({}, parser2)

        # Both books should have odds at index 0
        assert market._odds[market._book_idx["dk"], 0] == 2.0
        assert market._odds[market._book_idx["fanduel"], 0] == 2.05


class TestComputeResult:
    """Tests for ComputeResult NamedTuple."""

    def test_empty_result(self):
        """Empty result should have zeros and empty list."""
        result = ComputeResult.empty()
        assert result.fair_odds_0 == 0.0
        assert result.fair_odds_1 == 0.0
        assert not result.has_arbs

    def test_named_tuple_fields(self):
        """Should have correct named fields."""
        import numpy as np

        result = ComputeResult(
            fair_odds_0=2.0,
            fair_odds_1=1.9,
            arb_data=np.empty((0, 3), dtype=np.float64),
            max_ev_0=0.05,
            max_ev_1=0.03,
            best_ev_idx_0=0,
            best_ev_idx_1=1,
            n_books=2,
            std_0=0.01,
            std_1=0.02,
        )
        assert result.fair_odds_0 == 2.0
        assert result.fair_odds_1 == 1.9
        assert not result.has_arbs
        assert result.max_ev_0 == 0.05
        assert result.max_ev_1 == 0.03
        assert result.best_ev_idx_0 == 0
        assert result.best_ev_idx_1 == 1


class TestArbOnlyMarkets:
    """Tests for markets with arbs but no fair odds."""

    @staticmethod
    def _make_arb_only_parser():
        """Return a parser that yields 2 books with opposing single sides.

        Book A: side 0 = 2.2, side 1 = 0 (incomplete)
        Book B: side 0 = 0, side 1 = 2.2 (incomplete)
        No complete books → no fair odds. But 1/2.2 + 1/2.2 < 1 → arb exists.
        """
        from schemas.odds import MarketUpdate

        def parser(data, ts):
            yield MarketUpdate(
                sport="NBA",
                event_id="g1",
                book="bookA",
                market_key="g1:moneyline",
                outcomes=("Lakers",),
                odds=(2.2,),
                market_type="moneyline",
                line=None,
                player=None,
                period=None,
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                timestamp=ts,
            )
            yield MarketUpdate(
                sport="NBA",
                event_id="g1",
                book="bookB",
                market_key="g1:moneyline",
                outcomes=("Celtics",),
                odds=(2.2,),
                market_type="moneyline",
                line=None,
                player=None,
                period=None,
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                timestamp=ts,
            )

        return parser

    def test_callback_fires_for_arb_only_market(self):
        """Callback should fire even when fair odds are invalid, if arbs exist."""
        book = OrderBook()
        callback_calls: list[tuple[str, MarketState, ComputeResult]] = []

        def callback(key, market, result):
            callback_calls.append((key, market, result))

        book.set_update_callback(callback)
        results = book.process_data({}, self._make_arb_only_parser())

        # Callback should have fired
        assert len(callback_calls) == 1
        key, market, result = callback_calls[0]
        assert result.fair_odds_0 == 0.0  # No fair odds
        assert result.has_arbs  # But arb exists!
        assert result.arb_data.shape[0] > 0

        # Also in results dict
        assert "g1:moneyline" in results

    def test_rebuild_snapshot_includes_arb_only_markets(self):
        """Markets without fair odds but with arbs should appear in arb snapshot."""
        book = OrderBook()
        book.process_data({}, self._make_arb_only_parser())
        book.rebuild_snapshot()

        snapshot, _ = book.get_arb_snapshot("NBA")
        assert "g1:moneyline" in snapshot
        entry = snapshot["g1:moneyline"]
        assert entry["fair_odds_0"] == 0.0
        assert len(entry["arbitrages"]) > 0

    def test_filtered_snapshot_excludes_no_fair_odds_for_bets(self):
        """Markets without fair odds should NOT appear in market-feed snapshot."""
        book = OrderBook()
        book.process_data({}, self._make_arb_only_parser())
        book.rebuild_snapshot()

        snapshot, _ = book.get_market_snapshot("NBA")
        assert "g1:moneyline" not in snapshot


class TestExchangeMaskPersistence:
    """Tests for exchange mask surviving snapshot round-trips.

    Bug context: serialize_offers() previously omitted is_exchange,
    causing exchanges (Kalshi) to be treated as sportsbooks after reload,
    corrupting fair odds and EV calculations.
    """

    def test_snapshot_round_trip_preserves_exchange_mask(self):
        """Exchange mask should survive serialize → load cycle."""
        book = OrderBook()

        # Create market with 2 sportsbooks via Bolt parser
        msg1 = TestOrderBook._make_bolt_message("draftkings", "+100", "-120")
        msg2 = TestOrderBook._make_bolt_message("fanduel", "+105", "-115")
        book.process_data(msg1, parse_bolt_message)
        book.process_data(msg2, parse_bolt_message)

        # Add exchange via ticker
        book.register_ticker("KALSHI-123", "game123:moneyline", yes_side=0)
        book.update_by_ticker("KALSHI-123", "kalshi", 2.05, 1.95)

        # Verify exchange mask is set before serialization
        market = book.get_market("game123:moneyline")
        assert market is not None
        kalshi_idx = market._book_idx["kalshi"]
        assert market._exchange_mask[kalshi_idx]

        # Serialize → rebuild snapshot
        book.rebuild_snapshot()
        snapshot = book._snapshot_cache.get("NBA", {})
        entry = snapshot["game123:moneyline"]

        # Verify is_exchange persisted in offers
        kalshi_offer = next(o for o in entry["offers"] if o["book"] == "kalshi")
        assert kalshi_offer["is_exchange"] is True

        # Round-trip: load into fresh OrderBook
        book2 = OrderBook()
        book2.load_snapshot({"game123:moneyline": entry})

        market2 = book2.get_market("game123:moneyline")
        assert market2 is not None
        kalshi_idx2 = market2._book_idx["kalshi"]
        assert market2._exchange_mask[kalshi_idx2]

        # Fair odds should exclude exchange (n_books = 2 sportsbooks, not 3)
        result = market2._cached
        assert result is not None
        assert result.n_books == 2

    def test_old_snapshot_without_is_exchange_defaults_false(self):
        """Snapshots without is_exchange field should default to False (sportsbook)."""
        book = OrderBook()
        snapshot = {
            "moneyline": MarketSnapshot(
                sport="NBA",
                event_id="game123",
                label_0="Lakers",
                label_1="Celtics",
                home_team="Lakers",
                away_team="Celtics",
                commence_time="",
                market_type="moneyline",
                line=None,
                player=None,
                period=None,
                fair_odds_0=2.0,
                fair_odds_1=1.9,
                freshest_ts=time.time(),
                oldest_ts=time.time(),
                n_books=2,
                std_0=0.0,
                std_1=0.0,
                offers=[
                    {"book": "draftkings", "odds_0": 2.0, "odds_1": 1.9},
                    {"book": "kalshi", "odds_0": 2.05, "odds_1": 1.95},
                ],
                arbitrages=[],
                kalshi={},
            )
        }

        book.load_snapshot(snapshot)
        market = book.get_market("moneyline")
        assert market is not None

        # Without is_exchange, all books default to sportsbook (False)
        for i in range(market._n_valid):
            assert market._exchange_mask[i] == False

    def test_update_by_label_corrects_exchange_mask(self):
        """Safety net: is_exchange=True should set mask even for existing books."""
        market = MarketState()
        market.get_or_assign_index("Lakers")
        market.get_or_assign_index("Celtics")

        # Add "kalshi" without exchange flag (simulates old snapshot load)
        market.update_by_label("kalshi", "Lakers", 2.05, time.time())
        kalshi_idx = market._book_idx["kalshi"]
        assert market._exchange_mask[kalshi_idx] == False

        # Update with is_exchange=True (safety net)
        market.update_by_label("kalshi", "Lakers", 2.10, time.time(), is_exchange=True)
        assert market._exchange_mask[kalshi_idx] == True


class TestBookOdds:
    """Tests for BookOdds NamedTuple."""

    def test_named_tuple_fields(self):
        """Should have correct named fields."""
        odds = BookOdds(book="draftkings", odds_0=2.0, odds_1=1.9, ts=1000.0)
        assert odds.book == "draftkings"
        assert odds.odds_0 == 2.0
        assert odds.ts == 1000.0
        assert odds.odds_1 == 1.9
