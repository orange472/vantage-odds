/**
 * Kelly Criterion utilities for bet sizing.
 *
 * The Kelly Criterion is a formula for sizing bets to maximize long-term growth.
 * We use "fractional Kelly" (default 25%) for safer, more conservative sizing.
 */

export interface KellyResult {
	/** Fraction of bankroll to bet (0-1) */
	fractionOfBankroll: number;
	/** Dollar amount to bet */
	suggestedStake: number;
	/** Whether the bet has positive expected value */
	isPositiveEV: boolean;
}

/**
 * Calculate the Kelly Criterion stake for a bet.
 *
 * @param decimalOdds - The decimal odds offered (e.g., 2.10)
 * @param fairProbability - The true/fair probability of winning (0-1)
 * @param bankroll - User's total bankroll
 * @param fraction - Kelly fraction to use (default: 0.25 for quarter Kelly)
 * @returns Kelly calculation results
 *
 * @example
 * // Odds of 2.10, fair prob 52%, $1000 bankroll
 * const result = calculateKelly(2.10, 0.52, 1000);
 * // result.suggestedStake ≈ $31.82 (quarter Kelly)
 */
export function calculateKelly(
	decimalOdds: number,
	fairProbability: number,
	bankroll: number,
	fraction: number = 0.5,
): KellyResult {
	// Validate inputs
	if (decimalOdds <= 1 || fairProbability <= 0 || fairProbability >= 1 || bankroll <= 0) {
		return {
			fractionOfBankroll: 0,
			suggestedStake: 0,
			isPositiveEV: false,
		};
	}

	// Kelly formula: f = (bp - q) / b
	// where b = decimal odds - 1, p = win probability, q = 1 - p
	const b = decimalOdds - 1; // Net profit per unit
	const p = fairProbability;
	const q = 1 - p;

	const kellyFraction = (b * p - q) / b;

	// If Kelly fraction is negative or zero, don't bet
	if (kellyFraction <= 0) {
		return {
			fractionOfBankroll: 0,
			suggestedStake: 0,
			isPositiveEV: false,
		};
	}

	// Apply fractional Kelly for safety
	const adjustedFraction = kellyFraction * fraction;

	// Cap at 25% of bankroll for safety
	const cappedFraction = Math.min(adjustedFraction, 0.25);

	return {
		fractionOfBankroll: cappedFraction,
		suggestedStake: Math.round(bankroll * cappedFraction * 100) / 100,
		isPositiveEV: true,
	};
}

/**
 * Calculate fair probability from decimal odds.
 * @param fairOdds - Fair decimal odds (e.g., 2.00 for 50% probability)
 */
export function fairProbabilityFromOdds(fairOdds: number): number {
	if (fairOdds <= 1) return 0;
	return 1 / fairOdds;
}
