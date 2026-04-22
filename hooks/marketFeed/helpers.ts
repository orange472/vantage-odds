import { BetDetail } from "@/types/betting";
import type { WireMarketSnapshot } from "@/types/market";
import type { MessageData } from "@/hooks/marketFeed/types";

export function buildWebSocketUrl(apiUrl: string): string {
	const protocol = apiUrl.startsWith("https") ? "wss" : "ws";
	const host = apiUrl.replace(/^https?:\/\//, "");
	return `${protocol}://${host}/ws`;
}

export function defaultDedupeKey(bet: BetDetail): string {
	return [bet.event_id, bet.market_key, bet.outcome_name, bet.outcome_point ?? "", bet.player_name ?? ""].join("|");
}

export function getComparator(
	sortBy: "ev" | "odds" | "time" | undefined,
	direction: "asc" | "desc",
): ((a: BetDetail, b: BetDetail) => number) | null {
	const sortDirection = direction === "asc" ? 1 : -1;

	switch (sortBy) {
		case "ev":
			return (a, b) => sortDirection * ((a.user_ev ?? 0) - (b.user_ev ?? 0));
		case "odds":
			return (a, b) => sortDirection * ((a.user_best_odds ?? 0) - (b.user_best_odds ?? 0));
		case "time":
			return (a, b) => sortDirection * ((a.commence_epoch ?? 0) - (b.commence_epoch ?? 0));
		default:
			return null;
	}
}

/**
 * Reconstruct a WireMarketSnapshot from a flat update message.
 * Shared by both market feed and arb feed socket hooks.
 */
export function updateToMarket(msg: MessageData): WireMarketSnapshot {
	return {
		sport: msg.sport as string,
		event_id: msg.event_id as string,
		label_0: msg.label_0 as string,
		label_1: msg.label_1 as string,
		home_team: msg.home_team as string,
		away_team: msg.away_team as string,
		commence_time: msg.commence_time as string,
		market_type: msg.market_type as string,
		line: msg.line as number | null,
		player: msg.player as string | null,
		period: (msg.period as string) ?? null,
		fair_odds_0: msg.fair_odds_0 as number,
		fair_odds_1: msg.fair_odds_1 as number,
		freshest_ts: msg.freshest_ts as number,
		n_books: (msg.n_books as number) ?? 0,
		std_0: (msg.std_0 as number) ?? 0,
		std_1: (msg.std_1 as number) ?? 0,
		offers: msg.offers as WireMarketSnapshot["offers"],
		arbitrages: msg.arbitrages as WireMarketSnapshot["arbitrages"],
		kalshi: msg.kalshi as WireMarketSnapshot["kalshi"],
	};
}
