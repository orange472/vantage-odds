import { useMemo } from "react";

import { ArbitrageDetail } from "@/types/betting";

interface ArbFilterParams {
	arbsMap: Map<string, ArbitrageDetail>;
	arbsVersion: number;
	searchIndex: Map<string, string>;
	sortedByProfit: string[];
	searchQuery?: string;
	filter?: (arb: ArbitrageDetail) => boolean;
	sort?: (a: ArbitrageDetail, b: ArbitrageDetail) => number;
	selectedBooks?: string[];
	requiredBooks?: string[];
	maxStaleOldest?: number | null;
}

export function useArbFeedFilters({
	arbsMap,
	arbsVersion,
	searchIndex,
	sortedByProfit,
	searchQuery,
	filter,
	sort,
	selectedBooks,
	requiredBooks,
	maxStaleOldest,
}: ArbFilterParams): ArbitrageDetail[] {
	return useMemo(() => {
		void arbsVersion;

		const query = searchQuery?.trim().toLowerCase();
		const selSet = selectedBooks && selectedBooks.length > 0 ? new Set(selectedBooks) : null;
		const reqSet = requiredBooks && requiredBooks.length > 0 ? new Set(requiredBooks) : null;
		const nowSec = Math.floor(Date.now() / 1000);

		const matched: ArbitrageDetail[] = [];
		for (const [id, arb] of arbsMap) {
			if (query) {
				const text = searchIndex.get(id) ?? "";
				if (!text.includes(query)) continue;
			}
			// Selected books: at least one leg from the selected set
			if (selSet) {
				if (!selSet.has(arb.bet_1_book) && !selSet.has(arb.bet_2_book)) continue;
			}
			// Required books:
			//   1 book  → at least one leg has it
			//   2+ books → both legs must come from the required set
			if (reqSet) {
				if (reqSet.size === 1) {
					if (!reqSet.has(arb.bet_1_book) && !reqSet.has(arb.bet_2_book)) continue;
				} else {
					if (!reqSet.has(arb.bet_1_book) || !reqSet.has(arb.bet_2_book)) continue;
				}
			}
			// Freshness: oldest leg timestamp (includes exchanges)
			if (maxStaleOldest != null && arb.oldest_book_ts > 0) {
				if (nowSec - arb.oldest_book_ts > maxStaleOldest) continue;
			}
			matched.push(arb);
		}

		// Apply custom filter
		const filtered = filter ? matched.filter(filter) : matched;

		// Sort: custom sort, or use pre-sorted index (profit descending)
		if (sort) {
			return [...filtered].sort(sort);
		}

		// Use pre-sorted index for profit ordering
		const idToArb = new Map<string, ArbitrageDetail>();
		filtered.forEach((arb) => {
			if (arb.id) idToArb.set(String(arb.id), arb);
		});

		const sorted: ArbitrageDetail[] = [];
		for (const id of sortedByProfit) {
			const arb = idToArb.get(id);
			if (arb) sorted.push(arb);
		}
		return sorted;
	}, [
		arbsMap,
		arbsVersion,
		searchIndex,
		sortedByProfit,
		searchQuery,
		filter,
		sort,
		selectedBooks,
		requiredBooks,
		maxStaleOldest,
	]);
}
