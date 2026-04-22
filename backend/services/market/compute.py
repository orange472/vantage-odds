"""Numba-optimized computation: fair odds, EVs, arbitrage detection."""

import numpy as np
from numba import njit

__all__ = ["scan", "warm_up_jit"]


@njit(cache=True, fastmath=True)
def scan(
    odds: np.ndarray,
    evs: np.ndarray,
    n_valid: int,
    min_profit: float = 0.0,
    is_exchange: np.ndarray | None = None,
) -> tuple[float, float, np.ndarray, int, float, float, int, int, float, float]:
    """Compute fair odds, per-book EVs, and find all arbitrages.

    Exchange books (``is_exchange[i] == True``) are excluded from
    the fair odds consensus but participate in arb detection and
    EV computation.

    Note: ``1.0`` literals below correspond to ``MIN_VALID_ODDS``
    in ``types.py``.  Cannot use the Python constant inside @njit.

    Args:
        odds: (capacity, 2) decimal odds; incomplete rows have 0.0.
        evs: (capacity, 2) output array, mutated in place.
        n_valid: Number of valid rows.
        min_profit: Minimum arb profit margin (0.0 = any).
        is_exchange: (capacity,) boolean mask for exchange books.

    Returns:
        tuple: (fair_0, fair_1, arb_data, n_complete,
         max_ev_0, max_ev_1, best_idx_0, best_idx_1,
         std_0, std_1)

        - ``arb_data``: (n_arbs, 3) — [book_i, book_j, profit].
        - ``n_complete``: sportsbooks with both sides valid.
        - ``best_idx_*``: index of best EV book per side (-1 if none).
        - ``std_*``: Bessel-corrected std dev converted to American odds
          magnitude (via delta method) per side across consensus
          sportsbooks (0.0 if n_complete < 2).

    Complexity:
        O(n) fair odds scan + O(n) EV scan + O(n^2) arb search.
    """
    side0_idx = np.empty(n_valid, dtype=np.int64)
    side1_idx = np.empty(n_valid, dtype=np.int64)
    side0_inv = np.empty(n_valid, dtype=np.float64)
    side1_inv = np.empty(n_valid, dtype=np.float64)

    n_side0 = n_side1 = 0
    s0 = s1 = 0.0
    sum_sq_0 = sum_sq_1 = 0.0
    n_complete = 0

    # Pass 1: fair odds (sportsbooks only) + collect valid sides
    for i in range(n_valid):
        o0, o1 = odds[i, 0], odds[i, 1]
        has0, has1 = o0 > 1.0, o1 > 1.0

        if has0:
            side0_idx[n_side0] = i
            inv0 = 1.0 / o0
            side0_inv[n_side0] = inv0
            n_side0 += 1

        if has1:
            side1_idx[n_side1] = i
            inv1 = 1.0 / o1
            side1_inv[n_side1] = inv1
            n_side1 += 1

        exchange = is_exchange is not None and is_exchange[i]
        if has0 and has1 and not exchange:
            s0 += inv0  # type: ignore[possibly-unbound]
            s1 += inv1  # type: ignore[possibly-unbound]
            sum_sq_0 += inv0 * inv0  # type: ignore[possibly-unbound]
            sum_sq_1 += inv1 * inv1  # type: ignore[possibly-unbound]
            n_complete += 1

    fair_0 = fair_1 = 0.0
    std_0 = std_1 = 0.0
    max_ev_0 = max_ev_1 = 0.0
    best_idx_0 = best_idx_1 = -1

    if n_complete >= 2:
        total = s0 + s1
        fair_0 = total / s0
        fair_1 = total / s1

        # Bessel-corrected std dev of implied probabilities
        mu_0 = s0 / n_complete
        mu_1 = s1 / n_complete
        var_0 = (sum_sq_0 / n_complete - mu_0 * mu_0) * n_complete / (n_complete - 1)
        var_1 = (sum_sq_1 / n_complete - mu_1 * mu_1) * n_complete / (n_complete - 1)
        if var_0 > 0.0:
            std_0 = var_0**0.5
        if var_1 > 0.0:
            std_1 = var_1**0.5

        # Convert std from implied-probability space → American odds magnitude.
        # Delta method: |dA/dp| = 100/p² (positive) or 100/(1-p)² (negative).
        if fair_0 > 1.0 and std_0 > 0.0:
            p0 = 1.0 / fair_0
            if p0 <= 0.5:
                std_0 = 100.0 * std_0 / (p0 * p0)
            else:
                q0 = 1.0 - p0
                std_0 = 100.0 * std_0 / (q0 * q0)

        if fair_1 > 1.0 and std_1 > 0.0:
            p1 = 1.0 / fair_1
            if p1 <= 0.5:
                std_1 = 100.0 * std_1 / (p1 * p1)
            else:
                q1 = 1.0 - p1
                std_1 = 100.0 * std_1 / (q1 * q1)

        # Pass 2: per-book EVs
        for i in range(n_valid):
            ev0 = ev1 = 0.0
            has_ev0 = fair_0 > 1.0 and odds[i, 0] > 1.0
            has_ev1 = fair_1 > 1.0 and odds[i, 1] > 1.0
            if has_ev0:
                ev0 = (odds[i, 0] / fair_0) - 1.0
            if has_ev1:
                ev1 = (odds[i, 1] / fair_1) - 1.0
            evs[i, 0] = ev0
            evs[i, 1] = ev1
            if has_ev0 and (best_idx_0 < 0 or ev0 > max_ev_0):
                max_ev_0 = ev0
                best_idx_0 = i
            if has_ev1 and (best_idx_1 < 0 or ev1 > max_ev_1):
                max_ev_1 = ev1
                best_idx_1 = i

    if n_side0 == 0 or n_side1 == 0:
        return (
            fair_0,
            fair_1,
            np.empty((0, 3), dtype=np.float64),
            n_complete,
            max_ev_0,
            max_ev_1,
            best_idx_0,
            best_idx_1,
            std_0,
            std_1,
        )

    # Pass 3: all arbitrages (sportsbooks AND exchanges)
    max_arbs = n_side0 * n_side1
    arb_data = np.empty((max_arbs, 3), dtype=np.float64)
    arb_count = 0

    for ci in range(n_side0):
        i = side0_idx[ci]
        inv0 = side0_inv[ci]
        for cj in range(n_side1):
            j = side1_idx[cj]
            inv_sum = inv0 + side1_inv[cj]
            if inv_sum >= 1.0:
                continue
            profit = (1.0 / inv_sum) - 1.0
            if profit > min_profit:
                arb_data[arb_count, 0] = i
                arb_data[arb_count, 1] = j
                arb_data[arb_count, 2] = profit * 100.0
                arb_count += 1

    return (
        fair_0,
        fair_1,
        arb_data[:arb_count],
        n_complete,
        max_ev_0,
        max_ev_1,
        best_idx_0,
        best_idx_1,
        std_0,
        std_1,
    )


def warm_up_jit() -> None:
    """Trigger JIT compilation at startup."""
    dummy = np.array([[1.9, 1.85], [2.0, 1.9]], dtype=np.float64)
    dummy_evs = np.zeros((2, 2), dtype=np.float64)
    scan(dummy, dummy_evs, 2, 0.0, np.array([False, False]))
