/**
 * Helper hooks for accessing BetDetail and ArbitrageDetail with EventInfo.
 *
 * These hooks combine bet data with event metadata from the centralized EventInfo store,
 * providing a convenient API for components that need both.
 */

import { useMarketFeedStore } from "@/stores/marketFeedStore";
import { useArbFeedStore } from "@/stores/arbFeedStore";
import { useEventInfoStore } from "@/stores/eventInfoStore";
import type { BetDetail, ArbitrageDetail, EventInfo } from "@/types/betting";

/**
 * Get a single bet with its event info merged.
 * Returns null if bet or event info not found.
 */
export function useBetWithEventInfo(betId: string) {
	const bet = useMarketFeedStore((state) => state.bets.get(betId));
	const eventInfo = useEventInfoStore((state) =>
		bet?.event_id ? state.getEvent(bet.event_id) : betId ? state.getEvent(betId.split(":")[0]) : null,
	);

	if (!bet || !eventInfo) return null;
	return { ...bet, ...eventInfo } as BetDetail & EventInfo;
}

/**
 * Get multiple bets with their event info merged.
 * Filters out any bets that don't exist or don't have event info.
 */
export function useBetsWithEventInfo(betIds: string[]) {
	const bets = useMarketFeedStore((state) => state.bets);
	const events = useEventInfoStore((state) => state.events);

	return betIds
		.map((id) => {
			const bet = bets.get(id);
			if (!bet) return null;

			const eventId = bet.event_id || id.split(":")[0];
			const eventInfo = events.get(eventId);
			if (!eventInfo) return null;

			return { ...bet, ...eventInfo } as BetDetail & EventInfo;
		})
		.filter((bet): bet is NonNullable<typeof bet> => bet !== null);
}

/**
 * Get a single arbitrage opportunity with its event info merged.
 * Returns null if arb or event info not found.
 */
export function useArbWithEventInfo(arbId: string) {
	const arb = useArbFeedStore((state) => state.arbs.get(arbId));
	const eventInfo = useEventInfoStore((state) =>
		arb?.event_id ? state.getEvent(arb.event_id) : arbId ? state.getEvent(arbId.split(":")[0]) : null,
	);

	if (!arb || !eventInfo) return null;
	return { ...arb, ...eventInfo } as ArbitrageDetail & EventInfo;
}

/**
 * Get multiple arbitrage opportunities with their event info merged.
 * Filters out any arbs that don't exist or don't have event info.
 */
export function useArbsWithEventInfo(arbIds: string[]) {
	const arbs = useArbFeedStore((state) => state.arbs);
	const events = useEventInfoStore((state) => state.events);

	return arbIds
		.map((id) => {
			const arb = arbs.get(id);
			if (!arb) return null;

			const eventId = arb.event_id || id.split(":")[0];
			const eventInfo = events.get(eventId);
			if (!eventInfo) return null;

			return { ...arb, ...eventInfo } as ArbitrageDetail & EventInfo;
		})
		.filter((arb): arb is NonNullable<typeof arb> => arb !== null);
}
