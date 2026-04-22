import { BetDetail } from "@/types/betting";
import type { WireEVMetadata, WireMarketSnapshot } from "@/types/market";

export interface UseMarketFeedParams {
	sport: string;
	markets?: string[];
	propMarkets?: string[];
	useKalshi?: boolean;
	searchQuery?: string;
	selectedBooks?: string[];
	sortBy?: "ev" | "odds" | "time";
	sortDirection?: "asc" | "desc";
	dedupeKey?: (bet: BetDetail) => string;
	filter?: (bet: BetDetail) => boolean;
	sort?: (a: BetDetail, b: BetDetail) => number;
	enabled?: boolean;
}

export interface MarketFeedResult {
	opportunities: BetDetail[];
	isLoading: boolean;
	hasSnapshot: boolean;
	error: Error | null;
	refetch: () => Promise<void>;
	isConnected: boolean;
}

/**
 * WebSocket message from the backend.
 *
 * Snapshot: { type: "snapshot", feed: "bets"|"arbs", data: Record<key, MarketSnapshot> }
 * Update:   { type: "update", key: string, ...MarketSnapshot fields }
 */
export interface MessageData {
	type?: string;
	feed?: string;
	/** Snapshot payload: dict of market_key -> WireMarketSnapshot. */
	data?: Record<string, WireMarketSnapshot>;
	/** Per-market EV metadata (snapshot: keyed by market key, update: single entry). */
	ev_metadata?: Record<string, WireEVMetadata> | WireEVMetadata;
	/** Update payload: market key (present on "update" messages). */
	key?: string;
	/** Whether this update omits static fields (true after first broadcast per key). */
	delta?: boolean;
	/** Remaining MarketSnapshot fields on update messages. */
	[field: string]: unknown;
}
