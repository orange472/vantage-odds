export {
	BOOK_LABELS,
	MainMarket,
	MARKET_LABELS,
	PERIOD_LABELS,
	PropMarket,
	SPORT_PROPS_MAP,
	SportKey,
} from "@/types/market_enums";

// ---------------------------------------------------------------------------
// Shared sub-types
// ---------------------------------------------------------------------------

export interface BookOdds {
	book: string;
	odds: number;
	ts: number;
}

// ---------------------------------------------------------------------------
// EventInfo — shared event metadata to reduce duplication
// ---------------------------------------------------------------------------

export interface EventInfo {
	event_id: string;
	event_title: string;
	commence_time: string | null;
	home_team: string | null;
	away_team: string | null;
	sport_key: string;
}

// ---------------------------------------------------------------------------
// BookWithTimestamp — book details with freshness timestamp for arbitrage
// ---------------------------------------------------------------------------

export interface BookWithTimestamp {
	book: string;
	team: string; // Which team/outcome this book is betting on
	odds: number; // The odds for this bet
	ts: number; // Epoch seconds
}

// ---------------------------------------------------------------------------
// BetDetail — one side of a binary market
// ---------------------------------------------------------------------------

export interface BetDetail {
	id: string;
	sport_key: string; // Keep for filtering hotpath
	event_id: string | null; // FK to EventInfo
	market_key: string;
	/** Period code ("1h", "1q", etc.) or null for full game. */
	period: string | null;
	// Outcome-specific fields (not duplicated across markets)
	outcome_name: string;
	outcome_point: number | null;
	player_name: string | null;
	// Betting-specific fields
	best_book: string;
	best_odds: number;
	book_odds: BookOdds[];
	books_fair_odds: number;
	books_ev: number;
	/** Epoch seconds of the freshest (most recent) book timestamp. */
	freshest_book_ts: number;
	/** Epoch seconds of the oldest sportsbook offer (worst-case staleness). */
	oldest_book_ts: number;
	kalshi_fair_odds: number | null;
	kalshi_ev: number | null;
	kalshi_fetched_at: string | null;
	kalshi_volume: number | null;
	kalshi_open_interest: number | null;
	kalshi_yes_bid: number | null;
	kalshi_yes_ask: number | null;
	freshest_ts: number | null;
	/** Per-user best EV for this side (from server ev_metadata). Null if no fair odds. */
	user_ev: number | null;
	/** Per-user best book for this side (from server ev_metadata). */
	user_best_book: string | null;
	/** Per-user best odds (looked up from book_odds via user_best_book). 0 if unavailable. */
	user_best_odds: number;
	/** Pre-cached epoch ms from commence_time for sort performance. */
	commence_epoch: number;
	/** Number of complete sportsbooks used in fair odds consensus. */
	n_books: number;
	/** Std dev in American odds magnitude for this side. */
	std: number;
}

// ---------------------------------------------------------------------------
// ArbitrageDetail — a two-leg arbitrage opportunity
// ---------------------------------------------------------------------------

export interface ArbitrageDetail {
	id: string;
	sport_key: string; // Keep for filtering hotpath
	event_id: string | null; // FK to EventInfo
	market_key: string;
	// Outcome-specific fields (not in EventInfo)
	outcome_name: string;
	player_name: string | null;
	// Arbitrage-specific fields
	bet_1_team: string;
	bet_1_point: number | null;
	bet_1_book: string;
	bet_1_odds: number;
	bet_1_ts: number;
	bet_2_team: string;
	bet_2_point: number | null;
	bet_2_book: string;
	bet_2_odds: number;
	bet_2_ts: number;
	profit_percentage: number;
	/** Epoch seconds of the oldest sportsbook offer (worst-case staleness). */
	oldest_book_ts: number;
}

// ---------------------------------------------------------------------------
// Other frontend types
// ---------------------------------------------------------------------------

export interface BetContext {
	marketName: string;
	question: string;
	description: string;
	probability: number;
}
