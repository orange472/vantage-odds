/**
 * Wire format types matching backend MarketSnapshot exactly.
 *
 * Source of truth: backend/services/market/types.py
 * These types describe the JSON shape received over the WebSocket.
 * Do NOT add frontend-only fields here — use the adapter layer instead.
 */

// ---------------------------------------------------------------------------
// Market data
// ---------------------------------------------------------------------------

/** Two-sided odds from one sportsbook, with per-book EVs. */
export interface WireBookOdds {
	book: string;
	odds_0: number;
	odds_1: number;
	ts: number;
	/** EV for side 0: (odds_0 / fair_odds_0) - 1. Null if no fair odds. */
	ev_0: number | null;
	/** EV for side 1: (odds_1 / fair_odds_1) - 1. Null if no fair odds. */
	ev_1: number | null;
}

/**
 * Index-based arbitrage opportunity. Matches ArbitrageOpportunity._asdict().
 *
 * i and j are indices into the market's offers array.
 * Frontend looks up: offers[i].book, offers[j].book
 */
export interface WireArbitrage {
	i: number;
	j: number;
	pct: number;
}

/** Kalshi exchange depth-of-book metadata. All fields optional. */
export interface WireKalshiMeta {
	volume?: number;
	open_interest?: number;
	yes_bid?: number;
	yes_ask?: number;
}

/**
 * Single market snapshot. Matches backend MarketSnapshot TypedDict.
 *
 * Markets are binary (two outcomes): label_0/label_1, fair_odds_0/fair_odds_1.
 * Each offer contains odds for BOTH sides. Frontend splits per-outcome.
 */
export interface WireMarketSnapshot {
	sport: string;
	event_id: string;
	label_0: string;
	label_1: string;
	home_team: string;
	away_team: string;
	commence_time: string;
	market_type: string;
	line: number | null;
	player: string | null;
	period: string | null; // "1h", "1q", "2h", "2q", "3q", "4q", or null (full game)
	fair_odds_0: number;
	fair_odds_1: number;
	freshest_ts: number;
	/** Number of complete sportsbooks used in fair odds consensus. */
	n_books: number;
	/** Std dev in American odds magnitude across books for side 0. */
	std_0: number;
	/** Std dev in American odds magnitude across books for side 1. */
	std_1: number;
	offers: WireBookOdds[];
	arbitrages: WireArbitrage[];
	kalshi: WireKalshiMeta;
}

// ---------------------------------------------------------------------------
// EV metadata (per-market, per-user books)
// ---------------------------------------------------------------------------

/** Per-market EV metadata computed server-side for the user's selected books.
 *
 * Field names are compressed for bandwidth while remaining LLM-legible:
 * - ev0/ev1: best expected value for side 0/1
 * - book0/book1: best sportsbook for side 0/1
 */
export interface WireEVMetadata {
	ev0: number | null;
	ev1: number | null;
	book0: string | null;
	book1: string | null;
}

// ---------------------------------------------------------------------------
// WebSocket message types
// ---------------------------------------------------------------------------

/** Snapshot message: dict of market_key -> MarketSnapshot. */
export interface WireSnapshotMessage {
	type: "snapshot";
	feed: "bets" | "arbs";
	data: Record<string, WireMarketSnapshot>;
	ev_metadata?: Record<string, WireEVMetadata>;
}

/** Update message: flat MarketSnapshot fields with key. */
export interface WireUpdateMessage extends WireMarketSnapshot {
	type: "update";
	key: string;
	ev_metadata?: WireEVMetadata;
}

/** Union of all possible WebSocket messages from the backend. */
export type WireMessage = WireSnapshotMessage | WireUpdateMessage;
