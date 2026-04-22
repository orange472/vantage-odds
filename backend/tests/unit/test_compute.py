"""Tests for compute.py - Numba JIT computation functions."""

import numpy as np
import pytest

from services.market.compute import scan, warm_up_jit
from services.market.types import ArbitrageOpportunity


class TestScan:
    """Tests for scan() — combined fair odds + arbitrage detection."""

    def test_two_books_equal_odds(self):
        """Fair odds should equal input when all books have same odds."""
        odds = np.array([[2.0, 2.0], [2.0, 2.0]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        fair_0, fair_1, _, n, _, _, _, _, _, _ = scan(odds, evs, 2, 0.0)
        assert n == 2
        assert fair_0 == pytest.approx(2.0)
        assert fair_1 == pytest.approx(2.0)

    def test_two_books_different_odds(self):
        """Fair odds should be average of implied probabilities."""
        odds = np.array([[2.0, 1.8], [1.9, 2.0]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        fair_0, fair_1, _, n, _, _, _, _, _, _ = scan(odds, evs, 2, 0.0)
        assert n == 2
        assert fair_0 == pytest.approx(2.029, rel=0.01)
        assert fair_1 == pytest.approx(1.972, rel=0.01)

    def test_three_books(self):
        """Fair odds should work with any number of books."""
        odds = np.array([[2.0, 1.9], [1.95, 2.0], [2.1, 1.85]], dtype=np.float64)
        evs = np.zeros((3, 2), dtype=np.float64)
        fair_0, fair_1, _, n, _, _, _, _, _, _ = scan(odds, evs, 3, 0.0)
        assert n == 3
        assert fair_0 > 1.0
        assert fair_1 > 1.0

    def test_fair_odds_zero_when_less_than_two_complete(self):
        """Should return 0.0 fair odds when fewer than 2 complete books."""
        odds = np.array([[2.0, 0.0], [0.0, 1.9]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        fair_0, fair_1, _, n, _, _, _, _, _, _ = scan(odds, evs, 2, 0.0)
        assert n == 0
        assert fair_0 == 0.0
        assert fair_1 == 0.0

    def test_fair_odds_skips_incomplete_books(self):
        """Fair odds should skip books where one side is 0.0."""
        odds = np.array([[2.0, 1.9], [2.1, 0.0], [1.95, 2.0]], dtype=np.float64)
        evs = np.zeros((3, 2), dtype=np.float64)
        fair_0, fair_1, _, n, _, _, _, _, _, _ = scan(odds, evs, 3, 0.0)
        assert n == 2
        assert fair_0 > 1.0
        assert fair_1 > 1.0

    def test_no_arbitrage(self):
        """Should return empty arbs when no arbs exist."""
        odds = np.array([[2.0, 2.0], [2.0, 2.0]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        _, _, arbs, _, _, _, _, _, _, _ = scan(odds, evs, 2, 0.0)
        assert arbs.shape[0] == 0

    def test_clear_arbitrage(self):
        """Should detect obvious arbitrage opportunity."""
        odds = np.array([[2.2, 1.8], [1.8, 2.2]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        _, _, arbs, _, _, _, _, _, _, _ = scan(odds, evs, 2, 0.0)
        assert arbs.shape[0] > 0
        best_idx = np.argmax(arbs[:, 2])
        assert arbs[best_idx, 0] == 0
        assert arbs[best_idx, 1] == 1

    def test_arb_profit_calculation(self):
        """Should correctly calculate arbitrage profit percentage."""
        odds = np.array([[2.2, 1.5], [1.5, 2.2]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        _, _, arbs, _, _, _, _, _, _, _ = scan(odds, evs, 2, 0.0)
        for i in range(arbs.shape[0]):
            if arbs[i, 0] == 0 and arbs[i, 1] == 1:
                # scan() stores ((1/inv_sum) - 1) * 100 (guaranteed profit %)
                inv_sum = 1.0 / 2.2 + 1.0 / 2.2
                expected_pct = (1.0 / inv_sum - 1.0) * 100.0
                assert arbs[i, 2] == pytest.approx(expected_pct)
                break

    def test_multiple_arbs(self):
        """Should find all arbitrage combinations."""
        odds = np.array([[2.3, 1.7], [1.7, 2.3], [2.2, 1.8]], dtype=np.float64)
        evs = np.zeros((3, 2), dtype=np.float64)
        _, _, arbs, _, _, _, _, _, _, _ = scan(odds, evs, 3, 0.0)
        assert arbs.shape[0] >= 2

    def test_min_profit_filter(self):
        """Should filter arbs below min_profit threshold."""
        # Use odds that produce a small arb: 1/2.2 + 1/2.2 = 0.909 → profit = 0.0909
        odds = np.array([[2.2, 1.8], [1.8, 2.2]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        _, _, arbs_0, _, _, _, _, _, _, _ = scan(odds, evs, 2, 0.0)
        # min_profit is compared against raw fraction, not percentage
        _, _, arbs_high, _, _, _, _, _, _, _ = scan(odds, evs, 2, 0.15)
        assert arbs_high.shape[0] < arbs_0.shape[0]

    def test_arb_with_incomplete_books(self):
        """Arbs can exist between books that aren't complete."""
        odds = np.array([[2.2, 0.0], [0.0, 2.2]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        fair_0, fair_1, arbs, n, _, _, _, _, _, _ = scan(odds, evs, 2, 0.0)
        assert n == 0
        assert fair_0 == 0.0
        assert arbs.shape[0] > 0
        found = False
        for i in range(arbs.shape[0]):
            if arbs[i, 0] == 0 and arbs[i, 1] == 1:
                found = True
                # scan() stores ((1/inv_sum) - 1) * 100 (guaranteed profit %)
                inv_sum = 1.0 / 2.2 + 1.0 / 2.2
                expected_pct = (1.0 / inv_sum - 1.0) * 100.0
                assert arbs[i, 2] == pytest.approx(expected_pct)
                break
        assert found

    def test_arb_indices_are_original(self):
        """Arb indices should be into ORIGINAL array, not filtered."""
        odds = np.array([[2.2, 0.0], [0.0, 0.0], [0.0, 2.2]], dtype=np.float64)
        evs = np.zeros((3, 2), dtype=np.float64)
        _, _, arbs, _, _, _, _, _, _, _ = scan(odds, evs, 3, 0.0)
        assert arbs.shape[0] > 0
        found = False
        for i in range(arbs.shape[0]):
            if arbs[i, 0] == 0 and arbs[i, 1] == 2:
                found = True
                break
        assert found, "Arb indices should use original array indices (0, 2)"

    def test_no_arb_when_no_valid_sides(self):
        """Should return empty arbs when no valid odds on either side."""
        odds = np.array([[0.0, 0.0], [0.0, 0.0]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        _, _, arbs, _, _, _, _, _, _, _ = scan(odds, evs, 2, 0.0)
        assert arbs.shape[0] == 0

    def test_exchange_excluded_from_fair_odds(self):
        """Exchange books should not contribute to fair odds consensus."""
        odds = np.array([[2.0, 1.9], [1.95, 2.0], [3.0, 1.5]], dtype=np.float64)
        mask = np.array([False, False, True])
        evs = np.zeros((3, 2), dtype=np.float64)

        fair_0, fair_1, _, n, _, _, _, _, _, _ = scan(odds, evs, 3, 0.0, mask)
        assert n == 2  # Only 2 sportsbooks counted

        # Compare to result without exchange
        evs2 = np.zeros((2, 2), dtype=np.float64)
        fair_0_no_ex, fair_1_no_ex, _, _, _, _, _, _, _, _ = scan(
            odds[:2], evs2, 2, 0.0
        )
        assert fair_0 == pytest.approx(fair_0_no_ex)
        assert fair_1 == pytest.approx(fair_1_no_ex)

    def test_exchange_included_in_arbitrage(self):
        """Exchange books should still participate in arbitrage detection."""
        odds = np.array([[2.0, 1.9], [1.9, 2.0], [5.0, 1.2]], dtype=np.float64)
        mask = np.array([False, False, True])
        evs = np.zeros((3, 2), dtype=np.float64)

        _, _, arbs, _, _, _, _, _, _, _ = scan(odds, evs, 3, 0.0, mask)
        # Check if any arb involves exchange (index 2)
        exchange_arbs = [
            i for i in range(arbs.shape[0]) if arbs[i, 0] == 2 or arbs[i, 1] == 2
        ]
        # Exchange with 5.0 odds should create arbs with other books
        assert len(exchange_arbs) > 0


class TestConsensusStats:
    """Tests for n_books and std_dev statistics from scan()."""

    def test_std_dev_zero_with_identical_books(self):
        """Std dev should be 0 when all books have identical odds."""
        odds = np.array([[2.0, 2.0], [2.0, 2.0], [2.0, 2.0]], dtype=np.float64)
        evs = np.zeros((3, 2), dtype=np.float64)
        _, _, _, n, _, _, _, _, std_0, std_1 = scan(odds, evs, 3, 0.0)
        assert n == 3
        assert std_0 == pytest.approx(0.0, abs=1e-12)
        assert std_1 == pytest.approx(0.0, abs=1e-12)

    def test_std_dev_nonzero_with_different_books(self):
        """Std dev should be > 0 when books disagree."""
        odds = np.array([[2.0, 1.9], [1.8, 2.1], [2.2, 1.85]], dtype=np.float64)
        evs = np.zeros((3, 2), dtype=np.float64)
        _, _, _, n, _, _, _, _, std_0, std_1 = scan(odds, evs, 3, 0.0)
        assert n == 3
        assert std_0 > 0.0
        assert std_1 > 0.0

    def test_std_dev_correct_value(self):
        """Std dev should match manual Bessel-corrected calc converted to American odds magnitude."""
        odds = np.array([[2.0, 1.8], [1.9, 2.0]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        fair_0, fair_1, _, n, _, _, _, _, std_0, std_1 = scan(odds, evs, 2, 0.0)
        assert n == 2
        # Manual: implied probs side 0 = [1/2.0, 1/1.9] = [0.5, 0.5263...]
        p0 = [1.0 / 2.0, 1.0 / 1.9]
        p1 = [1.0 / 1.8, 1.0 / 2.0]
        import statistics

        # scan() now converts std from probability space → American odds magnitude
        # via delta method: |dA/dp| = 100/p² (p≤0.5) or 100/(1-p)² (p>0.5)
        std_p0 = statistics.stdev(p0)
        std_p1 = statistics.stdev(p1)
        fp0 = 1.0 / fair_0  # fair implied prob side 0
        fp1 = 1.0 / fair_1  # fair implied prob side 1
        expected_0 = (
            100.0 * std_p0 / (fp0 * fp0)
            if fp0 <= 0.5
            else 100.0 * std_p0 / ((1 - fp0) ** 2)
        )
        expected_1 = (
            100.0 * std_p1 / (fp1 * fp1)
            if fp1 <= 0.5
            else 100.0 * std_p1 / ((1 - fp1) ** 2)
        )
        assert std_0 == pytest.approx(expected_0, rel=1e-6)
        assert std_1 == pytest.approx(expected_1, rel=1e-6)

    def test_stats_zero_when_insufficient_books(self):
        """All consensus stats should be 0 when n_complete < 2."""
        odds = np.array([[2.0, 0.0], [0.0, 1.9]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        _, _, _, n, _, _, _, _, std_0, std_1 = scan(odds, evs, 2, 0.0)
        assert n == 0
        assert std_0 == 0.0
        assert std_1 == 0.0

    def test_n_books_excludes_exchanges(self):
        """n_books should only count non-exchange complete sportsbooks."""
        odds = np.array([[2.0, 1.9], [1.95, 2.0], [3.0, 1.5]], dtype=np.float64)
        mask = np.array([False, False, True])
        evs = np.zeros((3, 2), dtype=np.float64)
        _, _, _, n, _, _, _, _, _, _ = scan(odds, evs, 3, 0.0, mask)
        assert n == 2  # Exchange excluded from count

    def test_std_dev_excludes_exchanges(self):
        """Std dev should only consider non-exchange sportsbooks."""
        # Two identical sportsbooks + one outlier exchange
        odds = np.array([[2.0, 2.0], [2.0, 2.0], [5.0, 1.2]], dtype=np.float64)
        mask = np.array([False, False, True])
        evs = np.zeros((3, 2), dtype=np.float64)
        _, _, _, n, _, _, _, _, std_0, std_1 = scan(odds, evs, 3, 0.0, mask)
        assert n == 2
        # Two identical sportsbooks → std_dev should be 0
        assert std_0 == pytest.approx(0.0, abs=1e-12)
        assert std_1 == pytest.approx(0.0, abs=1e-12)


class TestArbitrageOpportunity:
    """Tests for ArbitrageOpportunity NamedTuple."""

    def test_named_tuple_fields(self):
        """Should have correct named fields."""
        arb = ArbitrageOpportunity(i=0, j=1, pct=5.5)
        assert arb.i == 0
        assert arb.j == 1
        assert arb.pct == 5.5

    def test_immutable(self):
        """NamedTuple should be immutable."""
        arb = ArbitrageOpportunity(i=0, j=1, pct=5.5)
        with pytest.raises(AttributeError):
            arb.pct = 10.0  # type: ignore


class TestWarmUpJit:
    """Tests for warm_up_jit function."""

    def test_warm_up_completes(self):
        """Warm up should complete without errors."""
        warm_up_jit()

    def test_scan_fast_after_warmup(self):
        """scan() should be compiled after warmup."""
        import time

        warm_up_jit()

        odds = np.array([[2.0, 1.9], [1.95, 2.0]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)

        start = time.perf_counter_ns()
        for _ in range(1000):
            scan(odds, evs, 2, 0.0)
        elapsed_ns = time.perf_counter_ns() - start

        # Should be under 2ms for 1000 calls (2us per call average)
        assert elapsed_ns < 2_000_000, f"Too slow: {elapsed_ns / 1000:.2f}us per call"


class TestEVComputation:
    """Tests for inline EV computation in scan()."""

    def test_ev_computed_with_evs_array(self):
        """scan() should populate per-book EVs when evs array is provided."""
        odds = np.array([[2.0, 1.9], [1.95, 2.0]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        fair_0, fair_1, _, n, max_ev_0, max_ev_1, _, _, _, _ = scan(odds, evs, 2, 0.0)
        assert n == 2
        assert fair_0 > 1.0
        assert fair_1 > 1.0
        # EVs should be non-zero for books with odds > fair odds
        assert evs[0, 0] != 0.0 or evs[1, 0] != 0.0
        assert evs[0, 1] != 0.0 or evs[1, 1] != 0.0

    def test_ev_formula_correctness(self):
        """EV = (book_odds / fair_odds) - 1."""
        odds = np.array([[2.5, 1.8], [2.0, 2.0]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        fair_0, fair_1, _, _, _, _, _, _, _, _ = scan(odds, evs, 2, 0.0)
        # Check book 0, side 0
        expected_ev_0_0 = (2.5 / fair_0) - 1.0
        assert evs[0, 0] == pytest.approx(expected_ev_0_0, rel=1e-6)
        # Check book 1, side 1
        expected_ev_1_1 = (2.0 / fair_1) - 1.0
        assert evs[1, 1] == pytest.approx(expected_ev_1_1, rel=1e-6)

    def test_ev_zero_when_odds_zero(self):
        """EV should be 0.0 when book odds are 0.0 (incomplete side)."""
        odds = np.array([[2.0, 1.9], [0.0, 2.0]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        scan(odds, evs, 2, 0.0)
        assert evs[1, 0] == 0.0  # Book 1 has no side 0 odds

    def test_max_ev_tracks_global_maximum(self):
        """max_ev_0/1 should be the highest EV across ALL books (including exchanges)."""
        odds = np.array([[2.0, 1.9], [1.95, 2.0], [3.0, 1.5]], dtype=np.float64)
        mask = np.array([False, False, True])
        evs = np.zeros((3, 2), dtype=np.float64)
        _, _, _, _, max_ev_0, max_ev_1, best_idx_0, best_idx_1, _, _ = scan(
            odds, evs, 3, 0.0, mask
        )
        # Exchange book (idx 2) has 3.0 odds on side 0 — should be highest EV
        assert max_ev_0 == pytest.approx(float(np.max(evs[:3, 0])), rel=1e-6)
        assert max_ev_1 == pytest.approx(float(np.max(evs[:3, 1])), rel=1e-6)
        # Exchange should have the best EV on side 0
        assert evs[2, 0] == max_ev_0
        # Best index should point to exchange (idx 2) for side 0
        assert best_idx_0 == 2

    def test_max_ev_zero_when_no_fair_odds(self):
        """max_ev should be 0.0 when fair odds can't be computed."""
        odds = np.array([[2.0, 0.0], [0.0, 1.9]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        _, _, _, n, max_ev_0, max_ev_1, _, _, _, _ = scan(odds, evs, 2, 0.0)
        assert n == 0
        assert max_ev_0 == 0.0
        assert max_ev_1 == 0.0

    def test_best_idx_tracks_correct_book(self):
        """best_idx_0/1 should be the index of the book with highest EV per side."""
        odds = np.array([[2.5, 1.8], [2.0, 2.2], [1.9, 2.0]], dtype=np.float64)
        evs = np.zeros((3, 2), dtype=np.float64)
        _, _, _, _, _, _, best_idx_0, best_idx_1, _, _ = scan(odds, evs, 3, 0.0)
        # Book 0 has highest odds on side 0 (2.5) → highest EV
        assert best_idx_0 == 0
        # Book 1 has highest odds on side 1 (2.2) → highest EV
        assert best_idx_1 == 1

    def test_best_idx_negative_when_no_fair_odds(self):
        """best_idx should be -1 when fair odds can't be computed."""
        odds = np.array([[2.0, 0.0], [0.0, 1.9]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        _, _, _, n, _, _, best_idx_0, best_idx_1, _, _ = scan(odds, evs, 2, 0.0)
        assert n == 0
        assert best_idx_0 == -1
        assert best_idx_1 == -1

    def test_negative_ev_tracked_correctly(self):
        """When all books have negative EV on a side, max_ev and best_idx must still report the best."""
        # Construct odds where BOTH books have negative EV on side 0:
        # Book 0: low on side 0, high on side 1
        # Book 1: even lower on side 0, even higher on side 1
        odds = np.array([[1.8, 2.1], [1.7, 2.2]], dtype=np.float64)
        evs = np.zeros((2, 2), dtype=np.float64)
        _, _, _, n, max_ev_0, max_ev_1, best_idx_0, best_idx_1, _, _ = scan(
            odds, evs, 2, 0.0
        )
        assert n == 2
        # Both books have negative EV on side 0 (odds below fair)
        assert evs[0, 0] < 0
        assert evs[1, 0] < 0
        # best_idx must still point to a valid book (not -1)
        assert best_idx_0 >= 0
        assert max_ev_0 < 0  # Negative, but correctly reported
        # max_ev must match the actual best (least negative)
        assert max_ev_0 == pytest.approx(evs[best_idx_0, 0], rel=1e-6)
        assert max_ev_0 == pytest.approx(max(evs[0, 0], evs[1, 0]), rel=1e-6)
        # Both sides tracked
        assert best_idx_1 >= 0
        assert max_ev_1 == pytest.approx(evs[best_idx_1, 1], rel=1e-6)

    def test_partial_book_ev_does_not_contaminate_max(self):
        """Partial books (one side missing) must NOT contribute 0.0 sentinel to max EV."""
        # Book 0 and 1 are complete; book 2 is partial (only side 0)
        odds = np.array([[1.8, 2.1], [1.7, 2.2], [5.0, 0.0]], dtype=np.float64)
        evs = np.zeros((3, 2), dtype=np.float64)
        _, _, _, n, max_ev_0, max_ev_1, best_idx_0, best_idx_1, _, _ = scan(
            odds, evs, 3, 0.0
        )
        # Partial book (idx 2) has 0.0 on side 1 — should NOT be considered for best_idx_1
        assert best_idx_1 != 2  # Partial book must not win
        # Partial book's 0.0 EV on side 1 should not override actual max
        assert evs[2, 1] == 0.0  # Sentinel value in array (not a real EV)
        # Side 0: partial book has 5.0 odds — should be the best
        assert best_idx_0 == 2

    def test_exchange_in_global_max_ev(self):
        """Global max EV includes exchanges (valid upper bound for O(1) rejection)."""
        # Fair odds computed from sportsbooks only
        odds = np.array([[2.0, 1.9], [1.95, 2.0], [4.0, 1.3]], dtype=np.float64)
        mask = np.array([False, False, True])
        evs = np.zeros((3, 2), dtype=np.float64)
        _, _, _, _, max_ev_0, _, _, _, _, _ = scan(odds, evs, 3, 0.0, mask)
        # Exchange has 4.0 odds on side 0, with fair odds ~2.0 → EV ~1.0 (100%)
        assert max_ev_0 > 0.5  # Exchange should dominate
        assert evs[2, 0] > evs[0, 0]
        assert evs[2, 0] > evs[1, 0]
