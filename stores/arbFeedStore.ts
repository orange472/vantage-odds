import { ArbitrageDetail } from "@/types/betting";
import { useEventInfoStore } from "@/stores/eventInfoStore";
import { create } from "zustand";

interface ArbFeedState {
	sport: string | null;
	arbs: Map<string, ArbitrageDetail>;
	searchIndex: Map<string, string>;
	sortedByProfit: string[];
	version: number;
	selectedArbId: string | null;
	setSelectedArbId: (id: string | null) => void;
	setSnapshot: (sport: string, arbs: ArbitrageDetail[]) => void;
	upsertArbs: (sport: string, arbs: ArbitrageDetail[]) => void;
	clear: () => void;
}

const buildSearchText = (arb: ArbitrageDetail): string => {
	const eventId = arb.event_id || arb.id.split(":")[0];
	const eventInfo = useEventInfoStore.getState().getEvent(eventId);

	return [
		eventInfo?.home_team,
		eventInfo?.away_team,
		arb.outcome_name,
		arb.sport_key,
		arb.player_name,
		arb.bet_1_team,
		arb.bet_2_team,
	]
		.map((v) => v?.toLowerCase() ?? "")
		.join(" ");
};

const removeFromSorted = (list: string[], id: string) => {
	const index = list.indexOf(id);
	if (index >= 0) list.splice(index, 1);
};

const insertSortedByProfit = (list: string[], arbs: Map<string, ArbitrageDetail>, id: string) => {
	const target = arbs.get(id);
	if (!target) return;
	const targetValue = target.profit_percentage;

	// Descending order: highest profit first
	let left = 0;
	let right = list.length;
	while (left < right) {
		const mid = Math.floor((left + right) / 2);
		const midArb = arbs.get(list[mid]);
		const midValue = midArb ? midArb.profit_percentage : 0;
		if (midValue >= targetValue) {
			left = mid + 1;
		} else {
			right = mid;
		}
	}
	list.splice(left, 0, id);
};

const applyArbUpdate = (state: ArbFeedState, arb: ArbitrageDetail): boolean => {
	const id = String(arb.id);
	if (!id) return false;

	const existing = state.arbs.get(id);
	if (existing) {
		removeFromSorted(state.sortedByProfit, id);
	}

	state.arbs.set(id, arb);
	state.searchIndex.set(id, buildSearchText(arb));
	insertSortedByProfit(state.sortedByProfit, state.arbs, id);
	return true;
};

export const useArbFeedStore = create<ArbFeedState>((set, get) => ({
	sport: null,
	arbs: new Map(),
	searchIndex: new Map(),
	sortedByProfit: [],
	version: 0,
	selectedArbId: null,
	setSelectedArbId: (id) => set({ selectedArbId: id }),
	setSnapshot: (sport, arbs) => {
		const map = new Map<string, ArbitrageDetail>();
		const searchIndex = new Map<string, string>();
		const sortable: ArbitrageDetail[] = [];

		arbs.forEach((arb) => {
			const id = String(arb.id);
			if (!id) return;
			map.set(id, arb);
			searchIndex.set(id, buildSearchText(arb));
			sortable.push(arb);
		});

		sortable.sort((a, b) => b.profit_percentage - a.profit_percentage);

		set({
			sport,
			arbs: map,
			searchIndex,
			sortedByProfit: sortable.map((a) => String(a.id)),
			version: get().version + 1,
		});
	},
	upsertArbs: (sport, arbs) =>
		set((state) => {
			if (state.sport && state.sport !== sport) return state;
			let updated = false;
			arbs.forEach((arb) => {
				if (applyArbUpdate(state, arb)) updated = true;
			});
			if (!updated) return state;

			return {
				sport,
				version: state.version + 1,
			};
		}),
	clear: () =>
		set((state) => ({
			sport: null,
			arbs: new Map(),
			searchIndex: new Map(),
			sortedByProfit: [],
			selectedArbId: null,
			version: state.version + 1,
		})),
}));
