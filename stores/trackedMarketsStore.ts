import { create } from "zustand";
import { persist, createJSONStorage } from "zustand/middleware";
import AsyncStorage from "@react-native-async-storage/async-storage";
import type { BetDetail, EventInfo } from "@/types/betting";
import { useLiveTicksStore } from "@/stores/liveTicksStore";

/**
 * A tracked market with static display data.
 */
export interface TrackedMarket {
	bet_id: string;
	market_key: string;
	sport_key: string;
	event_id: string;
	side: number;
	added_at: number;
	last_tick_at: number;
	// Market type for display (e.g., "spread", "moneyline", "points")
	market_type: string;
	// Period (e.g., "1h", "1q") or null for full game
	period: string | null;
	// Bet identifiers
	outcome_name: string;
	outcome_point: number | null;
	player_name: string | null;
	// Event info (fallback if eventInfoStore is missing)
	home_team: string | null;
	away_team: string | null;
}

interface TrackedMarketsState {
	markets: Record<string, TrackedMarket>;
	/** Persisted EventInfo for tracked events, keyed by event_id.
	 *  Reference-counted: removed when no tracked market references the event. */
	eventInfo: Record<string, EventInfo>;

	trackMarket: (bet: BetDetail, eventInfo: EventInfo | null) => void;
	untrackMarket: (betId: string) => void;
	isTracked: (betId: string) => boolean;
	updateLastTickAt: (betId: string, ts: number) => void;
	/** Update persisted EventInfo for a tracked event (no-op if event not tracked). */
	updateTrackedEventInfo: (info: EventInfo) => void;
	getTrackedEventInfo: (eventId: string) => EventInfo | null;

	removeStaleMarkets: (thresholdMs: number) => number;
	clearAllTracked: () => void;

	getTrackedIds: () => string[];
	getTrackedMarketKeys: () => string[];
	getTrackedCount: () => number;
	getMarketKeyToBetId: () => Map<string, string>;
}

export const useTrackedMarketsStore = create<TrackedMarketsState>()(
	persist(
		(set, get) => ({
			markets: {},
			eventInfo: {},

			trackMarket: (bet, eventInfo) => {
				const now = Date.now();
				// bet.id = "${backendKey}:${side}" — extract the backend market key
				// by stripping the trailing ":0" or ":1" side suffix
				const backendKey = bet.id.substring(0, bet.id.lastIndexOf(":"));
				const tracked: TrackedMarket = {
					bet_id: bet.id,
					market_key: backendKey,
					sport_key: bet.sport_key,
					event_id: bet.event_id ?? bet.id.split(":")[0],
					side: Number(bet.id.split(":").pop()) || 0,
					added_at: now,
					last_tick_at: now,
					market_type: bet.market_key, // "moneyline", "spread", etc.
					period: bet.period ?? null,
					outcome_name: bet.outcome_name,
					outcome_point: bet.outcome_point,
					player_name: bet.player_name,
					home_team: eventInfo?.home_team ?? null,
					away_team: eventInfo?.away_team ?? null,
				};
				const eventId = tracked.event_id;
				set((state) => {
					const newState: Partial<TrackedMarketsState> = {
						markets: { ...state.markets, [bet.id]: tracked },
					};
					// Persist EventInfo if provided and not already stored
					if (eventInfo && !state.eventInfo[eventId]) {
						newState.eventInfo = { ...state.eventInfo, [eventId]: eventInfo };
					}
					return newState;
				});

				// Seed liveTicksStore with initial odds data
				const liveStore = useLiveTicksStore.getState();
				const sideKey = `${backendKey}:${tracked.side}`;

				// Seed book odds
				if (bet.book_odds) {
					for (const bo of bet.book_odds) {
						liveStore.updateTick(sideKey, bo.book, bo.odds, bo.ts);
					}
				}
				// Seed fair odds
				if (bet.books_fair_odds && bet.books_fair_odds > 1) {
					const fairTs = bet.oldest_book_ts || Date.now() / 1000;
					liveStore.updateTick(sideKey, "fair", bet.books_fair_odds, fairTs);
				}
			},

			untrackMarket: (betId) => {
				const market = get().markets[betId];
				if (!market) return;
				set((state) => {
					const { [betId]: _, ...restMarkets } = state.markets;
					const newEventInfo = { ...state.eventInfo };
					// Remove EventInfo if no remaining market references this event
					const stillReferenced = Object.values(restMarkets).some((m) => m.event_id === market.event_id);
					if (!stillReferenced) delete newEventInfo[market.event_id];
					return { markets: restMarkets, eventInfo: newEventInfo };
				});
			},

			isTracked: (betId) => betId in get().markets,

			updateLastTickAt: (betId, ts) => {
				const market = get().markets[betId];
				if (!market) return;

				set((state) => ({
					markets: {
						...state.markets,
						[betId]: { ...market, last_tick_at: ts },
					},
				}));
			},

			updateTrackedEventInfo: (info) => {
				const state = get();
				if (!(info.event_id in state.eventInfo)) return;
				set({ eventInfo: { ...state.eventInfo, [info.event_id]: info } });
			},

			getTrackedEventInfo: (eventId) => get().eventInfo[eventId] ?? null,

			removeStaleMarkets: (thresholdMs) => {
				const now = Date.now();
				const markets = get().markets;
				const staleIds = Object.entries(markets)
					.filter(([_, m]) => now - m.last_tick_at > thresholdMs)
					.map(([id]) => id);

				if (staleIds.length === 0) return 0;

				set((state) => {
					const newMarkets = { ...state.markets };
					const removedEventIds = new Set<string>();
					for (const id of staleIds) {
						removedEventIds.add(newMarkets[id].event_id);
						delete newMarkets[id];
					}
					// Clean up orphaned EventInfo
					const newEventInfo = { ...state.eventInfo };
					for (const eventId of removedEventIds) {
						const stillReferenced = Object.values(newMarkets).some((m) => m.event_id === eventId);
						if (!stillReferenced) delete newEventInfo[eventId];
					}
					return { markets: newMarkets, eventInfo: newEventInfo };
				});

				return staleIds.length;
			},

			clearAllTracked: () => set({ markets: {}, eventInfo: {} }),

			getTrackedIds: () => Object.keys(get().markets),

			getTrackedMarketKeys: () => Object.values(get().markets).map((m) => m.market_key),

			getTrackedCount: () => Object.keys(get().markets).length,

			getMarketKeyToBetId: () => {
				const map = new Map<string, string>();
				for (const market of Object.values(get().markets)) {
					map.set(market.market_key, market.bet_id);
				}
				return map;
			},
		}),
		{
			name: "tracked-markets",
			storage: createJSONStorage(() => AsyncStorage),
		},
	),
);
