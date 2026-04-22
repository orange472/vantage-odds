export function toAmericanOdds(decimal: number): string {
	if (!decimal || decimal <= 1) return "";

	if (decimal >= 2.0) {
		const value = (decimal - 1) * 100;
		return `+${Math.round(value)}`;
	} else {
		const value = 100 / (decimal - 1);
		return `-${Math.round(value)}`;
	}
}

export function formatOdds(decimal: number): string {
	// We can default to American, or make it configurable.
	// User requested American.
	return toAmericanOdds(decimal);
}

/** Convert decimal odds to implied probability percentage string (e.g., "35.6%"). */
export function formatProbability(decimal: number): string {
	if (!decimal || decimal <= 1) return "";
	const prob = (1 / decimal) * 100;
	return `${prob.toFixed(2)}%`;
}
