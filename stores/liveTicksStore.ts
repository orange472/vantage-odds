import AsyncStorage from "@react-native-async-storage/async-storage";
import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

interface TickData {
	odds: number;
	ts: number;
}

export type ConnectionStatus = "disconnected" | "connecting" | "connected" | "error";

interface LiveTicksState {
	// market_key → book → { odds, ts }
	ticks: Record<string, Record<string, TickData>>;
	// WebSocket connection status
	connectionStatus: ConnectionStatus;
	// Track if we've shown the error (to avoid spam)
	hasShownError: boolean;
	// Incremented to request WebSocket reconnection (e.g. pull-to-refresh)
	reconnectTrigger: number;

	updateTick: (marketKey: string, book: string, odds: number, ts: number) => void;
	setConnectionStatus: (status: ConnectionStatus) => void;
	markErrorShown: () => void;
	requestReconnect: () => void;
	getLatestOdds: (marketKey: string) => Record<string, TickData>;
	getFairOdds: (marketKey: string) => number | null;
	getBestOdds: (marketKey: string) => { book: string; odds: number } | null;
	computeEV: (marketKey: string) => number | null;
	clearMarket: (marketKey: string) => void;
	clearAll: () => void;
}

export const useLiveTicksStore = create<LiveTicksState>()(
	persist(
		(set, get) => ({
			ticks: {},
			connectionStatus: "disconnected" as ConnectionStatus,
			hasShownError: false,
			reconnectTrigger: 0,

			updateTick: (marketKey, book, odds, ts) => {
				set((state) => {
					const marketTicks = state.ticks[marketKey] ?? {};
					const existing = marketTicks[book];

					// Only update if newer
					if (existing && existing.ts >= ts) {
						return state;
					}

					return {
						ticks: {
							...state.ticks,
							[marketKey]: {
								...marketTicks,
								[book]: { odds, ts },
							},
						},
					};
				});
			},

			setConnectionStatus: (status) => {
				set((state) => {
					// Reset hasShownError when connecting successfully
					if (status === "connected") {
						return { connectionStatus: status, hasShownError: false };
					}
					return { connectionStatus: status };
				});
			},

			markErrorShown: () => set({ hasShownError: true }),

			requestReconnect: () => set((state) => ({ reconnectTrigger: state.reconnectTrigger + 1 })),

			getLatestOdds: (marketKey) => get().ticks[marketKey] ?? {},

			getFairOdds: (marketKey) => {
				const marketTicks = get().ticks[marketKey];
				if (!marketTicks) return null;

				const fairTick = marketTicks["fair"];
				return fairTick?.odds ?? null;
			},

			getBestOdds: (marketKey) => {
				const marketTicks = get().ticks[marketKey];
				if (!marketTicks) return null;

				let best: { book: string; odds: number } | null = null;

				for (const [book, data] of Object.entries(marketTicks)) {
					// Skip fair odds — we want best sportsbook odds
					if (book === "fair") continue;

					if (!best || data.odds > best.odds) {
						best = { book, odds: data.odds };
					}
				}

				return best;
			},

			computeEV: (marketKey) => {
				const fairOdds = get().getFairOdds(marketKey);
				const best = get().getBestOdds(marketKey);

				if (!fairOdds || !best || fairOdds <= 1) return null;

				return (best.odds / fairOdds - 1) * 100;
			},

			clearMarket: (marketKey) => {
				set((state) => {
					const { [marketKey]: _, ...rest } = state.ticks;
					return { ticks: rest };
				});
			},

			clearAll: () => set({ ticks: {} }),
		}),
		{
			name: "live-ticks",
			storage: createJSONStorage(() => AsyncStorage),
			partialize: (state) => ({ ticks: state.ticks }),
		},
	),
);
