/**
 * Adapter layer: Wire format -> Frontend display types.
 *
 * The backend sends market-centric data (both sides of a binary market in one
 * object). The frontend is outcome-centric (one BetDetail per side). This
 * module bridges the two representations.
 *
 * Data flow:
 *   WireMarketSnapshot -> marketToBetDetails()     -> [BetDetail, BetDetail]
 *   WireMarketSnapshot -> marketToArbitrageDetails() -> ArbitrageDetail[]
 */

import type { ArbitrageDetail, BetDetail, BookOdds, EventInfo } from "@/types/betting";
import type { WireMarketSnapshot } from "@/types/market";
import type { TrackedMarket } from "@/stores/trackedMarketsStore";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

/** Books excluded from best-odds / EV calculations (exchanges have different pricing). */
export const EXCHANGE_BOOKS = new Set(["kalshi", "polymarket"]);

function buildEventTitle(m: WireMarketSnapshot): string {
	return `${m.home_team} vs ${m.away_team}`;
}

/** Epoch seconds of the oldest sportsbook offer (excluding exchanges). */
function deriveOldestBookTs(bookOdds: { book: string; ts: number }[], fallback: number): number {
	let min = Infinity;
	for (const bo of bookOdds) {
		if (!EXCHANGE_BOOKS.has(bo.book) && bo.ts > 0 && bo.ts < min) {
			min = bo.ts;
		}
	}
	return min === Infinity ? fallback : min;
}

/** Derive kalshi_fetched_at from the Kalshi offer's timestamp. */
function deriveKalshiFetchedAt(m: WireMarketSnapshot): string | null {
	for (const o of m.offers) {
		if (o.book === "kalshi") {
			return o.ts > 0 ? new Date(o.ts * 1000).toISOString() : null;
		}
	}
	return null;
}

// ---------------------------------------------------------------------------
// Tracked market reconstruction from tick data
// ---------------------------------------------------------------------------

interface TickData {
	odds: number;
	ts: number;
}

/**
 * Compute Bessel-corrected std dev of implied probabilities, then convert
 * to American odds via the delta method. Replicates compute.py lines 76-119.
 *
 * Only "complete" books (both sides, non-exchange, odds > 1.0) participate.
 * Returns 0 when fewer than 2 complete books exist.
 */
function computeStdFromTicks(
	side0Ticks: Record<string, TickData>,
	side1Ticks: Record<string, TickData>,
	targetSide: number,
): number {
	let sumInv = 0;
	let sumSqInv = 0;
	let nComplete = 0;

	for (const book of Object.keys(side0Ticks)) {
		if (book === "fair" || EXCHANGE_BOOKS.has(book)) continue;
		const t1 = side1Ticks[book];
		if (!t1) continue;

		const odds0 = side0Ticks[book].odds;
		const odds1 = t1.odds;
		if (odds0 <= 1.0 || odds1 <= 1.0) continue;

		const inv = 1.0 / (targetSide === 0 ? odds0 : odds1);
		sumInv += inv;
		sumSqInv += inv * inv;
		nComplete++;
	}

	if (nComplete < 2) return 0;

	const mu = sumInv / nComplete;
	const variance = ((sumSqInv / nComplete - mu * mu) * nComplete) / (nComplete - 1);
	if (variance <= 0) return 0;

	const stdProb = Math.sqrt(variance);
	const fairProb = mu;

	// Delta method: convert probability-space std to American odds
	if (fairProb <= 0.5) {
		return (100.0 * stdProb) / (fairProb * fairProb);
	}
	const q = 1.0 - fairProb;
	return (100.0 * stdProb) / (q * q);
}

/**
 * Build a BetDetail entirely from TrackedMarket metadata and live tick data.
 * Used when a tracked market is not in the active WebSocket feed.
 *
 * Tick keys are "${market_key}:${side}" — pass both sides so we can
 * compute std and n_books (requires complete-book identification).
 */
export function buildTrackedBetDetail(
	tracked: TrackedMarket,
	side0Ticks: Record<string, TickData> | undefined,
	side1Ticks: Record<string, TickData> | undefined,
	targetSide: number,
): BetDetail | null {
	const ticks = targetSide === 0 ? side0Ticks : side1Ticks;
	if (!ticks || Object.keys(ticks).length === 0) return null;

	// Build book_odds (exclude "fair" synthetic entry)
	const bookOdds: BookOdds[] = [];
	let kalshiOdds: number | null = null;
	let freshestTs = 0;
	let oldestTs = Infinity;

	for (const [book, data] of Object.entries(ticks)) {
		if (book === "fair") continue;
		if (data.odds <= 1.0) continue;
		bookOdds.push({ book, odds: data.odds, ts: data.ts });
		if (book === "kalshi") kalshiOdds = data.odds;
		if (data.ts > freshestTs) freshestTs = data.ts;
		if (!EXCHANGE_BOOKS.has(book) && data.ts > 0 && data.ts < oldestTs) {
			oldestTs = data.ts;
		}
	}

	if (oldestTs === Infinity) oldestTs = freshestTs;

	// Best odds among sportsbooks (exclude exchanges)
	let bestOdds = 0;
	let bestBook = "";
	for (const bo of bookOdds) {
		if (!EXCHANGE_BOOKS.has(bo.book) && bo.odds > bestOdds) {
			bestOdds = bo.odds;
			bestBook = bo.book;
		}
	}

	// Fair odds from consensus "fair" tick
	const fairTick = ticks["fair"];
	const fairOdds = fairTick?.odds ?? 0;

	// EV
	const ev = fairOdds > 1.0 ? (bestOdds / fairOdds - 1) * 100 : 0;

	// Kalshi
	const hasKalshi = kalshiOdds != null && kalshiOdds > 1.0;
	const kalshiFairOdds = hasKalshi ? kalshiOdds : null;
	const kalshiEv = hasKalshi && kalshiFairOdds ? (bestOdds / kalshiFairOdds - 1) * 100 : null;
	const kalshiTick = ticks["kalshi"];
	const kalshiFetchedAt = kalshiTick ? new Date(kalshiTick.ts * 1000).toISOString() : null;

	// n_books: count complete books (both sides, non-exchange, odds > 1.0)
	let nBooks = 0;
	const s0 = side0Ticks ?? {};
	const s1 = side1Ticks ?? {};
	for (const book of Object.keys(s0)) {
		if (book === "fair" || EXCHANGE_BOOKS.has(book)) continue;
		if (!s1[book]) continue;
		if (s0[book].odds <= 1.0 || s1[book].odds <= 1.0) continue;
		nBooks++;
	}

	// Std dev (requires both sides)
	const std = computeStdFromTicks(s0, s1, targetSide);

	return {
		id: tracked.bet_id,
		sport_key: tracked.sport_key,
		event_id: tracked.event_id,
		market_key: tracked.market_type,
		period: tracked.period,
		outcome_name: tracked.outcome_name,
		outcome_point: tracked.outcome_point,
		player_name: tracked.player_name,
		best_book: bestBook,
		best_odds: bestOdds,
		book_odds: bookOdds,
		books_fair_odds: fairOdds,
		books_ev: ev,
		freshest_book_ts: freshestTs,
		oldest_book_ts: oldestTs,
		freshest_ts: freshestTs,
		kalshi_fair_odds: kalshiFairOdds,
		kalshi_ev: kalshiEv != null ? Number(kalshiEv.toFixed(2)) : null,
		kalshi_fetched_at: kalshiFetchedAt,
		kalshi_volume: null,
		kalshi_open_interest: null,
		kalshi_yes_bid: null,
		kalshi_yes_ask: null,
		user_ev: null,
		user_best_book: null,
		user_best_odds: 0,
		commence_epoch: 0,
		n_books: nBooks,
		std,
	};
}

// ---------------------------------------------------------------------------
// EV Bets: Market -> two BetDetail objects (one per outcome side) + EventInfo
// ---------------------------------------------------------------------------

/** Helper to extract EventInfo from wire format. */
export function extractEventInfo(key: string, m: WireMarketSnapshot): EventInfo {
	const eventId = m.event_id || key.split(":")[0];
	return {
		event_id: eventId,
		event_title: buildEventTitle(m),
		commence_time: m.commence_time,
		home_team: m.home_team,
		away_team: m.away_team,
		sport_key: m.sport,
	};
}

/**
 * Split a two-sided market into two BetDetail objects and extract EventInfo.
 *
 * Side 0 uses label_0, odds_0, fair_odds_0.
 * Side 1 uses label_1, odds_1, fair_odds_1.
 *
 * Returns bets array and EventInfo for centralized storage.
 */
export function marketToBetDetails(
	key: string,
	market: WireMarketSnapshot,
): { bets: [BetDetail, BetDetail]; eventInfo: EventInfo } {
	return {
		bets: [marketSideToBetDetail(key, market, 0), marketSideToBetDetail(key, market, 1)],
		eventInfo: extractEventInfo(key, market),
	};
}

/** Spread line is normalized to home team perspective (parser.py:284).
 *  Home team gets raw line; away team gets negated line. */
function spreadPointForSide(m: WireMarketSnapshot, side: 0 | 1): number | null {
	if (m.market_type !== "spread" || m.line == null) return m.line;
	const label = side === 0 ? m.label_0 : m.label_1;
	return label === m.home_team ? m.line : -m.line;
}

function marketSideToBetDetail(key: string, m: WireMarketSnapshot, side: 0 | 1): BetDetail {
	const label = side === 0 ? m.label_0 : m.label_1;
	const fairOdds = side === 0 ? m.fair_odds_0 : m.fair_odds_1;

	// Extract one-sided book_odds for this outcome (skip invalid odds ≤ 1.0)
	const bookOdds: BookOdds[] = [];
	let kalshiOdds: number | null = null;
	for (const o of m.offers) {
		const odds = side === 0 ? o.odds_0 : o.odds_1;
		if (odds > 1.0) {
			bookOdds.push({ book: o.book, odds, ts: o.ts });
			if (o.book === "kalshi") {
				kalshiOdds = odds;
			}
		}
	}

	// Find best odds among sportsbooks only (exclude exchanges)
	let bestOdds = 0;
	let bestBook = "";
	for (const bo of bookOdds) {
		if (!EXCHANGE_BOOKS.has(bo.book) && bo.odds > bestOdds) {
			bestOdds = bo.odds;
			bestBook = bo.book;
		}
	}

	// EV = (best_odds / fair_odds - 1) * 100
	const ev = fairOdds > 1.0 ? (bestOdds / fairOdds - 1) * 100 : 0;

	// Kalshi: use exchange odds as an independent "fair odds" signal
	const hasKalshi = kalshiOdds != null && kalshiOdds > 1.0;
	const kalshiFairOdds = hasKalshi ? kalshiOdds : null;
	const kalshiEv = hasKalshi && kalshiFairOdds ? (bestOdds / kalshiFairOdds - 1) * 100 : null;

	return {
		id: `${key}:${side}`,
		sport_key: m.sport,
		event_id: m.event_id,
		market_key: m.market_type,
		period: m.period ?? null,
		outcome_name: label,
		outcome_point: spreadPointForSide(m, side),
		player_name: m.player,
		best_book: bestBook,
		best_odds: bestOdds,
		book_odds: bookOdds,
		books_fair_odds: fairOdds,
		books_ev: ev,
		freshest_book_ts: m.freshest_ts,
		oldest_book_ts: deriveOldestBookTs(bookOdds, m.freshest_ts),
		freshest_ts: m.freshest_ts,
		// Kalshi fields
		kalshi_fair_odds: kalshiFairOdds,
		kalshi_ev: kalshiEv != null ? Number(kalshiEv.toFixed(2)) : null,
		kalshi_fetched_at: deriveKalshiFetchedAt(m),
		kalshi_volume: m.kalshi?.volume ?? null,
		kalshi_open_interest: m.kalshi?.open_interest ?? null,
		kalshi_yes_bid: m.kalshi?.yes_bid ?? null,
		kalshi_yes_ask: m.kalshi?.yes_ask ?? null,
		// Per-user EV fields (populated from ev_metadata after adapter)
		user_ev: null,
		user_best_book: null,
		user_best_odds: 0,
		// Pre-cached sort key and consensus quality
		commence_epoch: m.commence_time ? new Date(m.commence_time).getTime() : 0,
		n_books: m.n_books,
		std: side === 0 ? m.std_0 : m.std_1,
	};
}

// ---------------------------------------------------------------------------
// Arbitrage: Market -> expanded ArbitrageDetail objects + EventInfo
// ---------------------------------------------------------------------------

/**
 * Expand index-based arbitrages into full ArbitrageDetail objects and extract EventInfo.
 *
 * Each WireArbitrage has {i, j, pct} where i and j are indices into the
 * offers array. The arbitrage is: buy outcome_0 from offers[i] at odds_0,
 * buy outcome_1 from offers[j] at odds_1, profit = pct%.
 *
 * Returns arbitrages array and EventInfo for centralized storage.
 */
export function marketToArbitrageDetails(
	key: string,
	m: WireMarketSnapshot,
): { arbs: ArbitrageDetail[]; eventInfo: EventInfo } {
	// Spread line is normalized to home team perspective (parser.py:284).
	// label_0 is NOT guaranteed to be the home team, so check explicitly.
	const isSpread = m.market_type === "spread";
	const label0IsHome = m.label_0 === m.home_team;

	const arbs = m.arbitrages.map((arb, idx) => {
		const offerI = m.offers[arb.i];
		const offerJ = m.offers[arb.j];

		let bet1Point = m.line;
		let bet2Point = m.line;
		if (isSpread && m.line != null) {
			bet1Point = label0IsHome ? m.line : -m.line;
			bet2Point = label0IsHome ? -m.line : m.line;
		}

		const oldestTs = Math.min(offerI.ts, offerJ.ts);

		return {
			id: `${key}:arb:${idx}`,
			sport_key: m.sport,
			event_id: m.event_id,
			market_key: m.market_type,
			outcome_name: m.label_0,
			player_name: m.player,
			bet_1_team: m.label_0,
			bet_1_point: bet1Point,
			bet_1_book: offerI.book,
			bet_1_odds: offerI.odds_0,
			bet_1_ts: offerI.ts,
			bet_2_team: m.label_1,
			bet_2_point: bet2Point,
			bet_2_book: offerJ.book,
			bet_2_odds: offerJ.odds_1,
			bet_2_ts: offerJ.ts,
			profit_percentage: arb.pct,
			oldest_book_ts: oldestTs > 0 ? oldestTs : m.freshest_ts,
		};
	});

	return {
		arbs,
		eventInfo: extractEventInfo(key, m),
	};
}
