import { BetDetail } from "@/types/betting";

/**
 * Result of user-specific metric calculations.
 */
export interface UserMetrics {
	/** The best decimal odds available among the user's selected sportsbooks. */
	bestOdds: number;
	/** The name of the sportsbook offering the bestOdds. */
	bestBook: string;
	/** The expected value percentage (e.g., 5.2 for 5.2%). */
	ev: number;
	/** Whether the EV is positive. */
	isPositive: boolean;
	/** The implied probability from consensus fair odds, used for Kelly sizing. */
	fairProbability: number;
}

/**
 * Calculates betting metrics (Best Price, EV, fair probability) based on
 * an opportunity and the user's filtered list of sportsbooks.
 *
 * @param opportunity The betting opportunity object from the server.
 * @param selectedBooks Array of sportsbook names the user has enabled in filters.
 * @returns Derived metrics specific to the user's available books.
 */
export function calculateUserMetrics(opportunity: BetDetail, selectedBooks: string[]): UserMetrics {
	// 1. Prepare filtering set
	const allowedBooks = new Set(selectedBooks);
	const filterByBooks = allowedBooks.size > 0;

	let bestPrice = -Infinity;
	let bestBookName = "No Book";

	// 2. Find the best price among allowed sportsbooks
	const bookOdds = opportunity.book_odds || [];

	for (const entry of bookOdds) {
		const { book, odds } = entry;

		// If no filter is set, or the book is in the allowed set
		if (!filterByBooks || allowedBooks.has(book)) {
			if (odds > bestPrice) {
				bestPrice = odds;
				bestBookName = book;
			}
		}
	}

	// 3. Handle cases where no odds are found
	if (bestPrice === -Infinity) {
		// If the user has specific books selected but none offer this bet,
		// we return zeroed metrics rather than falling back to global best.
		if (filterByBooks) {
			return {
				bestOdds: 0,
				bestBook: "None",
				ev: 0,
				isPositive: false,
				fairProbability: 0,
			};
		}

		// Default to global best if no specific filtering was requested
		// (this handles cases where book_odds might be missing but global best exists)
		bestPrice = opportunity.best_odds || 0;
		bestBookName = opportunity.best_book || "Unknown";
	}

	// 4. Calculate Expected Value (EV)
	// Formula: EV = (User Price / Consensus Fair Price) - 1
	const consensusFairOdds = opportunity.books_fair_odds;
	let evDecimal = 0;
	let fairProbability = 0;

	if (consensusFairOdds > 1.0) {
		fairProbability = 1 / consensusFairOdds;
		evDecimal = bestPrice / consensusFairOdds - 1;
	}

	return {
		bestOdds: bestPrice,
		bestBook: bestBookName,
		ev: Number((evDecimal * 100).toFixed(2)), // Convert to percentage (e.g., 5.20)
		isPositive: evDecimal > 0,
		fairProbability,
	};
}
