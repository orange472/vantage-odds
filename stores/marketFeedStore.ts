import { BetDetail } from "@/types/betting";
import { useEventInfoStore } from "@/stores/eventInfoStore";
import { create } from "zustand";

// Prefer this hook when you need access to bets to ensure updates are observed.
export const useMarketFeedBets = () => {
	const version = useMarketFeedStore((state) => state.version);
	const bets = useMarketFeedStore((state) => state.bets);
	return [version, bets] as const;
};

type SortColumn = "ev" | "odds" | "time";

interface MarketFeedState {
	sport: string | null;
	bets: Map<string, BetDetail>;
	searchIndex: Map<string, string>;
	// Sorted ID lists for built-in sort modes (ev/odds/time).
	// Only the active column is guaranteed to be up-to-date.
	// Others are [] until ensureSorted() is called.
	sortedByEv: string[];
	sortedByOdds: string[];
	sortedByTime: string[];
	/** Which sort column is actively maintained. */
	activeSortBy: SortColumn;
	version: number;
	sportsbooksKey: string | null;
	selectedOpportunityId: string | null;
	setsportsbooksKey: (key: string | null) => void;
	setSelectedOpportunityId: (id: string | null) => void;
	setActiveSortBy: (sortBy: SortColumn) => void;
	/** Lazily compute a sort column if it's empty but bets exist. */
	ensureSorted: (column: SortColumn) => void;
	setSnapshot: (sport: string, bets: BetDetail[]) => void;
	upsertBets: (sport: string, bets: BetDetail[], shouldKeep?: (bet: BetDetail) => boolean) => void;
	clear: () => void;
}

// Precomputed lowercase string used for fast substring search.
// Looks up EventInfo from central store for home/away team names.
const buildSearchText = (bet: BetDetail): string => {
	const eventId = bet.event_id || bet.id.split(":")[0];
	const eventInfo = useEventInfoStore.getState().getEvent(eventId);

	return [eventInfo?.home_team, eventInfo?.away_team, bet.outcome_name, bet.sport_key, bet.player_name]
		.map((value) => value?.toLowerCase() ?? "")
		.join(" ");
};

// ---------------------------------------------------------------------------
// Sort helpers
// ---------------------------------------------------------------------------

const SORT_FIELDS: Record<SortColumn, keyof BetDetail> = {
	ev: "user_ev",
	odds: "user_best_odds",
	time: "commence_epoch",
};

/** Compare two bet IDs by the given column's pre-cached numeric field. */
const sortByColumn = (col: SortColumn, bets: Map<string, BetDetail>, a: string, b: string): number => {
	const field = SORT_FIELDS[col];
	return ((bets.get(a)?.[field] as number) ?? 0) - ((bets.get(b)?.[field] as number) ?? 0);
};

/** Sort an ID array in-place by the given column. */
function sortIds(ids: string[], col: SortColumn, bets: Map<string, BetDetail>): string[] {
	return ids.sort((a, b) => sortByColumn(col, bets, a, b));
}

/** Read the sorted array for a given column from state. */
function getSortedArray(state: MarketFeedState, col: SortColumn): string[] {
	return col === "ev" ? state.sortedByEv : col === "odds" ? state.sortedByOdds : state.sortedByTime;
}

/** Build a Zustand partial that sets the sorted array for one column. */
function sortPartial(col: SortColumn, arr: string[]) {
	return col === "ev" ? { sortedByEv: arr } : col === "odds" ? { sortedByOdds: arr } : { sortedByTime: arr };
}

/** Build a partial with the active column's sorted array and others invalidated (empty). */
function sortedPartialWithInvalidation(active: SortColumn, arr: string[]) {
	return {
		sortedByEv: active === "ev" ? arr : [],
		sortedByOdds: active === "odds" ? arr : [],
		sortedByTime: active === "time" ? arr : [],
	};
}

// ---------------------------------------------------------------------------
// Bet update logic
// ---------------------------------------------------------------------------

const warnedMissingId = { logged: false };
const warnedCollision = new Set<string>();

const warnIfInvalidBet = (bet: BetDetail) => {
	if (!__DEV__) return;
	if (!bet.id && !warnedMissingId.logged) {
		console.warn("[marketFeedStore] Missing bet.id on update.");
		warnedMissingId.logged = true;
	}
};

const warnIfCollision = (existing: BetDetail, next: BetDetail) => {
	if (!__DEV__) return;
	if (!next.id || warnedCollision.has(next.id)) return;
	const differs =
		existing.event_id !== next.event_id ||
		existing.market_key !== next.market_key ||
		existing.outcome_name !== next.outcome_name ||
		existing.outcome_point !== next.outcome_point;
	if (differs) {
		console.warn(`[marketFeedStore] Collision: ${next.id} maps to a different bet.`);
		warnedCollision.add(next.id);
	}
};

/**
 * Apply a single bet update to the store's Map and search index.
 *
 * Sorted arrays are NOT touched here — they are rebuilt in batch after all
 * updates in upsertBets().
 *
 * @returns true if this is a NEW bet (not an update to an existing one)
 */
const applyBetUpdate = (state: MarketFeedState, bet: BetDetail): boolean => {
	warnIfInvalidBet(bet);
	if (!bet.id) return false;
	const existing = state.bets.get(bet.id);
	if (existing) {
		warnIfCollision(existing, bet);
	}

	state.bets.set(bet.id, bet);
	// Only build search text for NEW bets — team names and player names
	// don't change between updates, only odds/EV do. This eliminates
	// ~2K cross-store getEvent() lookups per batch flush.
	if (!existing) {
		state.searchIndex.set(bet.id, buildSearchText(bet));
	}
	return !existing;
};

export const useMarketFeedStore = create<MarketFeedState>((set, get) => ({
	sport: null,
	bets: new Map(),
	searchIndex: new Map(),
	sortedByEv: [],
	sortedByOdds: [],
	sortedByTime: [],
	activeSortBy: "ev",
	version: 0,
	sportsbooksKey: null,
	selectedOpportunityId: null,
	setsportsbooksKey: (key) => set({ sportsbooksKey: key }),
	setSelectedOpportunityId: (id) => set({ selectedOpportunityId: id }),
	setActiveSortBy: (sortBy) => {
		const state = get();
		if (state.activeSortBy === sortBy) return;
		const sorted = getSortedArray(state, sortBy);
		if (sorted.length === 0 && state.bets.size > 0) {
			const newSorted = sortIds([...state.bets.keys()], sortBy, state.bets);
			set({ activeSortBy: sortBy, ...sortPartial(sortBy, newSorted) });
		} else {
			set({ activeSortBy: sortBy });
		}
	},
	ensureSorted: (column) => {
		const state = get();
		if (getSortedArray(state, column).length > 0 || state.bets.size === 0) return;
		const newSorted = sortIds([...state.bets.keys()], column, state.bets);
		set(sortPartial(column, newSorted));
	},
	setSnapshot: (sport, bets) => {
		// Phase A (synchronous): build bets Map — immediately available for
		// iteration/rendering. Search and sort deferred to next frame.
		const map = new Map<string, BetDetail>();
		const ids: string[] = [];
		bets.forEach((bet) => {
			warnIfInvalidBet(bet);
			if (!bet.id) return;
			map.set(bet.id, bet);
			ids.push(bet.id);
		});

		set({
			sport,
			bets: map,
			searchIndex: new Map(),
			sortedByEv: [],
			sortedByOdds: [],
			sortedByTime: [],
			version: get().version + 1,
		});

		// Phase B (deferred): build searchIndex + sort active column.
		// Runs on the next frame so the first render isn't blocked.
		// FlatList keyExtractor ensures stable items between renders.
		setTimeout(() => {
			const state = get();
			// Guard: if sport changed or store was cleared between frames, bail
			if (state.sport !== sport || state.bets !== map) return;

			const searchIndex = new Map<string, string>();
			for (const [id, bet] of map) {
				searchIndex.set(id, buildSearchText(bet));
			}

			const active = state.activeSortBy;
			const activeSorted = sortIds([...ids], active, map);

			set({
				searchIndex,
				...sortedPartialWithInvalidation(active, activeSorted),
				version: state.version + 1,
			});
		}, 0);
	},
	upsertBets: (sport, bets, shouldKeep) =>
		set((state) => {
			if (state.sport && state.sport !== sport) return state;
			const active = state.activeSortBy;
			const activeArr = getSortedArray(state, active);
			let hasUpdates = false;
			bets.forEach((bet) => {
				if (!bet.id) return;
				// O(1) predicate check (used for EV filtering at upsert time)
				if (shouldKeep && !shouldKeep(bet)) {
					// Reject: remove from Map if it existed (e.g. EV dropped below threshold)
					if (state.bets.has(bet.id)) {
						state.bets.delete(bet.id);
						state.searchIndex.delete(bet.id);
						const idx = activeArr.indexOf(bet.id);
						if (idx !== -1) activeArr.splice(idx, 1);
						hasUpdates = true;
					}
					return;
				}
				const isNew = applyBetUpdate(state, bet);
				hasUpdates = true;
				if (isNew) activeArr.push(bet.id);
			});
			if (!hasUpdates) return state;

			// Re-sort only the active column. V8's TimSort is O(n) on
			// nearly-sorted arrays — only a few elements are out of order.
			sortIds(activeArr, active, state.bets);

			return {
				...sortedPartialWithInvalidation(active, activeArr),
				version: state.version + 1,
			};
		}),
	clear: () =>
		set((state) => ({
			sport: null,
			bets: new Map(),
			searchIndex: new Map(),
			sortedByEv: [],
			sortedByOdds: [],
			sortedByTime: [],
			selectedOpportunityId: null,
			sportsbooksKey: null,
			version: state.version + 1,
		})),
}));
