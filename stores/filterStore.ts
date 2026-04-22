import { create } from "zustand";

import { MainMarket, PropMarket } from "@/types/betting";
import { BOOK_LABELS } from "@/types/market_enums";
import { EXCHANGE_BOOKS } from "@/utils/marketAdapter";

type MarketType = MainMarket | PropMarket;

/** Canonical books from shared/market_data.json
 * ? Should we exclude exchanges ? */
const BASE_BOOKS = Object.keys(BOOK_LABELS).sort();

export const DEFAULT_MARKETS: MarketType[] = [MainMarket.MONEYLINE, MainMarket.SPREAD, MainMarket.TOTAL];

interface FilterState {
	// Market feed book filters (confirmation-based: staged → applied on confirm)
	allAvailableBooks: string[]; // All books seen in data (for dropdown)
	appliedBooks: string[];
	stagedBooks: string[];
	toggleStagedBook: (book: string) => void;
	applyBookFilter: () => void;
	resetBookFilter: () => void;
	updateAvailableBooks: (books: string[]) => void;
	// Market feed required books (long-press: must-have books)
	appliedRequiredBooks: string[];
	stagedRequiredBooks: string[];
	toggleStagedRequiredBook: (book: string) => void;
	// Arbitrage feed book filters (confirmation-based: staged → applied on confirm)
	arbAppliedBooks: string[];
	arbStagedBooks: string[];
	toggleArbStagedBook: (book: string) => void;
	applyArbBookFilter: () => void;
	resetArbBookFilter: () => void;
	// Arb feed required books (long-press: restrict arbs to these books)
	arbAppliedRequiredBooks: string[];
	arbStagedRequiredBooks: string[];
	toggleArbStagedRequiredBook: (book: string) => void;
	// Market type filter (confirmation-based: staged → applied on confirm)
	appliedMarkets: MarketType[];
	stagedMarkets: MarketType[];
	toggleStagedMarket: (market: MarketType) => void;
	applyMarketFilter: () => void;
	resetMarketFilter: () => void;
	// Market freshness filter (confirmation-based: staged → applied on confirm)
	appliedMaxStaleOldest: number | null; // seconds, sent to server
	stagedMaxStaleOldest: number | null; // user's pending selection
	setStagedMaxStaleOldest: (v: number | null) => void;
	applyFreshnessFilter: () => void;
	resetFreshnessFilter: () => void;
	// Arb freshness filter (separate threshold from market feed)
	arbAppliedMaxStaleOldest: number | null;
	arbStagedMaxStaleOldest: number | null;
	setArbStagedMaxStaleOldest: (v: number | null) => void;
	applyArbFreshnessFilter: () => void;
	resetArbFreshnessFilter: () => void;
	// EV filter (confirmation-based: staged → applied on confirm)
	appliedMinEV: number | null; // e.g. 0.02 = 2%
	stagedMinEV: number | null;
	setStagedMinEV: (v: number | null) => void;
	applyEVFilter: () => void;
	resetEVFilter: () => void;
	// Unified market filter panel (markets + freshness + EV combined)
	applyAllMarketFilters: () => void;
	resetAllMarketFilters: () => void;
	// Hydrate all filters from saved user preferences
	initializeFromPreferences: (prefs: Record<string, any>) => void;
}

export const useFilterStore = create<FilterState>((set) => ({
	// Book filters (market feed - confirmation pattern)
	allAvailableBooks: BASE_BOOKS,
	appliedBooks: [],
	stagedBooks: [],
	toggleStagedBook: (book) =>
		set((state) => {
			const isSelected = state.stagedBooks.includes(book);
			const isRequired = state.stagedRequiredBooks.includes(book);
			// Short tap on any active state → fully unselect
			if (isSelected || isRequired) {
				return {
					stagedBooks: state.stagedBooks.filter((b) => b !== book),
					stagedRequiredBooks: state.stagedRequiredBooks.filter((b) => b !== book),
				};
			}
			return { stagedBooks: [...state.stagedBooks, book] };
		}),
	appliedRequiredBooks: [],
	stagedRequiredBooks: [],
	toggleStagedRequiredBook: (book) =>
		set((state) => {
			const isRequired = state.stagedRequiredBooks.includes(book);
			// Long tap on required → fully unselect
			if (isRequired) {
				return {
					stagedRequiredBooks: state.stagedRequiredBooks.filter((b) => b !== book),
					stagedBooks: state.stagedBooks.filter((b) => b !== book),
				};
			}
			// Long tap on unselected/selected → make required (also select for wire protocol)
			const stagedBooks = state.stagedBooks.includes(book) ? state.stagedBooks : [...state.stagedBooks, book];
			return {
				stagedRequiredBooks: [...state.stagedRequiredBooks, book],
				stagedBooks,
			};
		}),
	applyBookFilter: () =>
		set((state) => ({
			appliedBooks: state.stagedBooks,
			appliedRequiredBooks: state.stagedRequiredBooks,
		})),
	resetBookFilter: () =>
		set({
			appliedBooks: [],
			stagedBooks: [],
			appliedRequiredBooks: [],
			stagedRequiredBooks: [],
		}),
	updateAvailableBooks: (feedBooks) =>
		set((state) => {
			const sportsbooks = feedBooks.filter((b) => !EXCHANGE_BOOKS.has(b));
			const unknown = sportsbooks.filter((b) => !(b.toLowerCase() in BOOK_LABELS));
			if (unknown.length > 0) {
				console.warn("[BookFilter] Unknown books from feed (add to shared/market_data.json):", unknown);
			}
			const merged = Array.from(new Set([...BASE_BOOKS, ...sportsbooks])).sort();
			if (merged.length === state.allAvailableBooks.length) return state;
			return { allAvailableBooks: merged };
		}),
	// Arbitrage book filters (confirmation pattern)
	arbAppliedBooks: [],
	arbStagedBooks: [],
	toggleArbStagedBook: (book) =>
		set((state) => {
			const isSelected = state.arbStagedBooks.includes(book);
			const isRequired = state.arbStagedRequiredBooks.includes(book);
			// Short tap on any active state → fully unselect
			if (isSelected || isRequired) {
				return {
					arbStagedBooks: state.arbStagedBooks.filter((b) => b !== book),
					arbStagedRequiredBooks: state.arbStagedRequiredBooks.filter((b) => b !== book),
				};
			}
			return { arbStagedBooks: [...state.arbStagedBooks, book] };
		}),
	arbAppliedRequiredBooks: [],
	arbStagedRequiredBooks: [],
	toggleArbStagedRequiredBook: (book) =>
		set((state) => {
			const isRequired = state.arbStagedRequiredBooks.includes(book);
			// Long tap on required → fully unselect
			if (isRequired) {
				return {
					arbStagedRequiredBooks: state.arbStagedRequiredBooks.filter((b) => b !== book),
					arbStagedBooks: state.arbStagedBooks.filter((b) => b !== book),
				};
			}
			// Long tap on unselected/selected → make required (also select for wire protocol)
			const arbStagedBooks = state.arbStagedBooks.includes(book)
				? state.arbStagedBooks
				: [...state.arbStagedBooks, book];
			return {
				arbStagedRequiredBooks: [...state.arbStagedRequiredBooks, book],
				arbStagedBooks,
			};
		}),
	applyArbBookFilter: () =>
		set((state) => ({
			arbAppliedBooks: state.arbStagedBooks,
			arbAppliedRequiredBooks: state.arbStagedRequiredBooks,
		})),
	resetArbBookFilter: () =>
		set({
			arbAppliedBooks: [],
			arbStagedBooks: [],
			arbAppliedRequiredBooks: [],
			arbStagedRequiredBooks: [],
		}),
	// Market type filter
	appliedMarkets: DEFAULT_MARKETS,
	stagedMarkets: DEFAULT_MARKETS,
	toggleStagedMarket: (market) =>
		set((state) => ({
			stagedMarkets: state.stagedMarkets.includes(market)
				? state.stagedMarkets.filter((m) => m !== market)
				: [...state.stagedMarkets, market],
		})),
	applyMarketFilter: () =>
		set((state) => ({
			appliedMarkets: state.stagedMarkets,
		})),
	resetMarketFilter: () =>
		set({
			appliedMarkets: DEFAULT_MARKETS,
			stagedMarkets: DEFAULT_MARKETS,
		}),
	// Market freshness filter
	appliedMaxStaleOldest: null,
	stagedMaxStaleOldest: null,
	setStagedMaxStaleOldest: (v) => set({ stagedMaxStaleOldest: v }),
	applyFreshnessFilter: () =>
		set((state) => ({
			appliedMaxStaleOldest: state.stagedMaxStaleOldest,
		})),
	resetFreshnessFilter: () =>
		set({
			appliedMaxStaleOldest: null,
			stagedMaxStaleOldest: null,
		}),
	// Arb freshness filter
	arbAppliedMaxStaleOldest: null,
	arbStagedMaxStaleOldest: null,
	setArbStagedMaxStaleOldest: (v) => set({ arbStagedMaxStaleOldest: v }),
	applyArbFreshnessFilter: () =>
		set((state) => ({
			arbAppliedMaxStaleOldest: state.arbStagedMaxStaleOldest,
		})),
	resetArbFreshnessFilter: () =>
		set({
			arbAppliedMaxStaleOldest: null,
			arbStagedMaxStaleOldest: null,
		}),
	// EV filter (confirmation pattern) — default to 0% (show all positive EV)
	appliedMinEV: 0,
	stagedMinEV: 0,
	setStagedMinEV: (v) => set({ stagedMinEV: v }),
	applyEVFilter: () =>
		set((state) => ({
			appliedMinEV: state.stagedMinEV,
		})),
	resetEVFilter: () =>
		set({
			appliedMinEV: null,
			stagedMinEV: null,
		}),
	// Unified market filter panel (markets + freshness + EV in one apply/reset)
	applyAllMarketFilters: () =>
		set((state) => ({
			appliedMarkets: state.stagedMarkets,
			appliedMaxStaleOldest: state.stagedMaxStaleOldest,
			appliedMinEV: state.stagedMinEV,
		})),
	resetAllMarketFilters: () =>
		set({
			appliedMarkets: DEFAULT_MARKETS,
			stagedMarkets: DEFAULT_MARKETS,
			appliedMaxStaleOldest: null,
			stagedMaxStaleOldest: null,
			appliedMinEV: null,
			stagedMinEV: null,
		}),
	// Hydrate all filters from saved user preferences (sets staged = applied)
	initializeFromPreferences: (prefs) => {
		const markets = (prefs.defaultMarkets as MarketType[] | undefined) ?? DEFAULT_MARKETS;
		const books = (prefs.defaultBooks as string[] | undefined) ?? [];
		const minEV = prefs.defaultMinEV !== undefined ? prefs.defaultMinEV : 0;
		const freshness = prefs.defaultFreshness !== undefined ? prefs.defaultFreshness : null;
		const arbFreshness = prefs.defaultArbFreshness !== undefined ? prefs.defaultArbFreshness : null;
		const arbBooks = (prefs.defaultArbBooks as string[] | undefined) ?? [];
		const requiredBooks = (prefs.defaultRequiredBooks as string[] | undefined) ?? [];
		const arbRequiredBooks = (prefs.defaultArbRequiredBooks as string[] | undefined) ?? [];

		set({
			appliedMarkets: markets,
			stagedMarkets: markets,
			appliedBooks: books,
			stagedBooks: books,
			appliedRequiredBooks: requiredBooks,
			stagedRequiredBooks: requiredBooks,
			appliedMinEV: minEV,
			stagedMinEV: minEV,
			appliedMaxStaleOldest: freshness,
			stagedMaxStaleOldest: freshness,
			arbAppliedMaxStaleOldest: arbFreshness,
			arbStagedMaxStaleOldest: arbFreshness,
			arbAppliedBooks: arbBooks,
			arbStagedBooks: arbBooks,
			arbAppliedRequiredBooks: arbRequiredBooks,
			arbStagedRequiredBooks: arbRequiredBooks,
		});
	},
}));

/** True when staged books or required books differ from applied. */
export const selectHasPendingBooks = (s: FilterState): boolean => {
	if (s.stagedBooks.length !== s.appliedBooks.length) return true;
	const sorted1 = [...s.stagedBooks].sort();
	const sorted2 = [...s.appliedBooks].sort();
	if (sorted1.some((v, i) => v !== sorted2[i])) return true;
	if (s.stagedRequiredBooks.length !== s.appliedRequiredBooks.length) return true;
	const reqSorted1 = [...s.stagedRequiredBooks].sort();
	const reqSorted2 = [...s.appliedRequiredBooks].sort();
	return reqSorted1.some((v, i) => v !== reqSorted2[i]);
};

/** True when staged markets differ from applied (user has uncommitted changes). */
export const selectHasPendingMarkets = (s: FilterState): boolean => {
	if (s.stagedMarkets.length !== s.appliedMarkets.length) return true;
	const sorted1 = [...s.stagedMarkets].sort();
	const sorted2 = [...s.appliedMarkets].sort();
	return sorted1.some((v, i) => v !== sorted2[i]);
};

/** True when staged freshness differs from applied (user has uncommitted changes). */
export const selectHasPendingFreshness = (s: FilterState): boolean =>
	s.stagedMaxStaleOldest !== s.appliedMaxStaleOldest;

/** True when staged arb books or required books differ from applied. */
export const selectHasPendingArbBooks = (s: FilterState): boolean => {
	if (s.arbStagedBooks.length !== s.arbAppliedBooks.length) return true;
	const sorted1 = [...s.arbStagedBooks].sort();
	const sorted2 = [...s.arbAppliedBooks].sort();
	if (sorted1.some((v, i) => v !== sorted2[i])) return true;
	if (s.arbStagedRequiredBooks.length !== s.arbAppliedRequiredBooks.length) return true;
	const reqSorted1 = [...s.arbStagedRequiredBooks].sort();
	const reqSorted2 = [...s.arbAppliedRequiredBooks].sort();
	return reqSorted1.some((v, i) => v !== reqSorted2[i]);
};

/** True when staged arb freshness differs from applied (user has uncommitted changes). */
export const selectHasPendingArbFreshness = (s: FilterState): boolean =>
	s.arbStagedMaxStaleOldest !== s.arbAppliedMaxStaleOldest;

/** True when staged EV differs from applied (user has uncommitted changes). */
export const selectHasPendingEV = (s: FilterState): boolean => s.stagedMinEV !== s.appliedMinEV;

/** True when any of markets/freshness/EV has pending changes (unified panel). */
export const selectHasPendingAnyMarketFilter = (s: FilterState): boolean =>
	selectHasPendingMarkets(s) || selectHasPendingFreshness(s) || selectHasPendingEV(s);

/** True when any market-panel filter is actively applied (non-default). */
export const selectHasActiveMarketFilters = (s: FilterState): boolean => {
	const marketsChanged =
		s.appliedMarkets.length !== DEFAULT_MARKETS.length ||
		![...s.appliedMarkets].sort().every((v, i) => v === [...DEFAULT_MARKETS].sort()[i]);
	return marketsChanged || s.appliedMaxStaleOldest !== null || (s.appliedMinEV !== null && s.appliedMinEV !== 0);
};
