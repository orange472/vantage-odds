import { useEffect, useMemo } from "react";

import { BetDetail } from "@/types/betting";
import { useMarketFeedStore } from "@/stores/marketFeedStore";

import { defaultDedupeKey, getComparator } from "@/hooks/marketFeed/helpers";

interface FilterParams {
	betsMap: Map<string, BetDetail>;
	betsVersion: number;
	searchIndex: Map<string, string>;
	sortedByEv: string[];
	sortedByOdds: string[];
	sortedByTime: string[];
	searchQuery?: string;
	dedupeKey?: (bet: BetDetail) => string;
	filter?: (bet: BetDetail) => boolean;
	sort?: (a: BetDetail, b: BetDetail) => number;
	sortBy?: "ev" | "odds" | "time";
	sortDirection?: "asc" | "desc";
	onProcessTime?: (filterMs: number, sortMs: number) => void;
	// Client-side dynamic filters (server only applies these to the snapshot)
	appliedMaxStaleOldest?: number | null;
	appliedMinEV?: number | null; // EV threshold (fraction, e.g. 0.02 = 2%). 0 = positive only, null = any
	selectedBooks?: string[]; // hide outcomes with no offers from these books
	requiredBooks?: string[]; // all required books must have odds in this outcome
	tick?: number; // triggers periodic re-evaluation for freshness
}

export function useMarketFeedFilters({
	betsMap,
	betsVersion,
	searchIndex,
	sortedByEv,
	sortedByOdds,
	sortedByTime,
	searchQuery,
	dedupeKey,
	filter,
	sort,
	sortBy,
	sortDirection,
	onProcessTime,
	appliedMaxStaleOldest,
	appliedMinEV,
	selectedBooks,
	requiredBooks,
	tick,
}: FilterParams): BetDetail[] {
	// Lazily populate the sort column outside of render (useEffect, not useMemo)
	// so that the indexed-sort path is available on the next render cycle.
	const sortCol = sortBy ?? "time";
	const sortSource = { ev: sortedByEv, odds: sortedByOdds, time: sortedByTime }[sortCol];
	useEffect(() => {
		if (sortSource.length === 0 && betsMap.size > 0) {
			useMarketFeedStore.getState().ensureSorted(sortCol);
		}
	}, [sortSource, betsMap, sortCol]);

	// Only re-evaluate on tick when freshness filter is active.
	// When appliedMaxStaleOldest is null, freshnessTick stays 0 → no tick-driven re-runs.
	const freshnessTick = appliedMaxStaleOldest != null ? tick : 0;

	// Single pass: search → dedup → custom filter → sort
	const processedBets = useMemo(() => {
		// Force re-evaluation when bets mutate in-place (version is the change signal)
		void betsVersion;
		const filterStart = Date.now();

		const query = searchQuery?.trim().toLowerCase();
		const getBetKey = dedupeKey ?? defaultDedupeKey;
		const seenBetKeys = new Map<string, BetDetail>();
		const nowSec = Math.floor(Date.now() / 1000);

		// Precompute EV threshold once (user_ev is a percentage, e.g. 2.0 = 2%)
		const minEvPct = appliedMinEV != null && appliedMinEV > 0 ? appliedMinEV * 100 : null;
		const positiveOnly = appliedMinEV === 0;

		for (const [id, bet] of betsMap) {
			if (query) {
				const text = searchIndex.get(id) ?? "";
				if (!text.includes(query)) continue;
			}
			// O(1) freshness check — hide bets whose oldest book exceeds threshold
			if (appliedMaxStaleOldest != null && bet.oldest_book_ts > 0) {
				if (nowSec - bet.oldest_book_ts > appliedMaxStaleOldest) continue;
			}
			// O(k) book check — hide outcomes with no offers from selected books
			if (selectedBooks && selectedBooks.length > 0) {
				if (!bet.book_odds.some((bo) => selectedBooks.includes(bo.book))) continue;
			}
			// Required books: all must have odds in this outcome
			if (requiredBooks && requiredBooks.length > 0) {
				if (!requiredBooks.every((req) => bet.book_odds.some((bo) => bo.book === req))) continue;
			}
			// EV safety net — server sends both sides if either has positive EV
			if (minEvPct != null) {
				if (bet.user_ev == null || bet.user_ev < minEvPct) continue;
			} else if (positiveOnly) {
				if (bet.user_ev == null || bet.user_ev < 0) continue;
			}
			const betKey = getBetKey(bet);
			const existing = seenBetKeys.get(betKey);
			if (existing) {
				const existingUpdated = existing.freshest_ts ?? 0;
				const nextUpdated = bet.freshest_ts ?? 0;
				if (nextUpdated >= existingUpdated) {
					seenBetKeys.set(betKey, bet);
				}
				continue;
			}
			seenBetKeys.set(betKey, bet);
		}

		// Apply custom filter inline (no intermediate array)
		let result: BetDetail[];
		if (filter) {
			result = [];
			for (const bet of seenBetKeys.values()) {
				if (filter(bet)) result.push(bet);
			}
		} else {
			result = Array.from(seenBetKeys.values());
		}

		const filterMs = Date.now() - filterStart;

		// Sort
		const sortStart = Date.now();
		const direction = sortDirection ?? (sortBy === "time" ? "asc" : "desc");
		const comparator = sort || getComparator(sortBy, direction);
		const useIndexedSort = !sort && comparator && sortBy;

		if (useIndexedSort) {
			const source = {
				ev: sortedByEv,
				odds: sortedByOdds,
				time: sortedByTime,
			}[sortBy!];

			// If the sorted array isn't populated yet (lazy), fall through
			// to comparator-based sort. The useEffect above will trigger
			// ensureSorted and a re-render with the indexed array.
			if (source.length > 0) {
				const sorted: BetDetail[] = [];
				const idToBet = new Map<string, BetDetail>();
				for (const bet of result) {
					if (bet.id) idToBet.set(bet.id, bet);
				}

				const start = direction === "asc" ? 0 : source.length - 1;
				const end = direction === "asc" ? source.length : -1;
				const step = direction === "asc" ? 1 : -1;
				for (let i = start; i !== end; i += step) {
					const bet = idToBet.get(source[i]);
					if (!bet) continue;
					sorted.push(bet);
				}
				onProcessTime?.(filterMs, Date.now() - sortStart);
				return sorted;
			}
		}

		if (comparator) {
			result.sort(comparator);
		}

		onProcessTime?.(filterMs, Date.now() - sortStart);
		return result;
	}, [
		betsMap,
		betsVersion,
		searchQuery,
		dedupeKey,
		searchIndex,
		filter,
		sortBy,
		sortDirection,
		sort,
		sortedByEv,
		sortedByOdds,
		sortedByTime,
		onProcessTime,
		appliedMaxStaleOldest,
		appliedMinEV,
		selectedBooks,
		requiredBooks,
		freshnessTick,
	]);

	return processedBets;
}
