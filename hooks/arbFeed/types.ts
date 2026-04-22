import { ArbitrageDetail } from "@/types/betting";

export type { MessageData } from "@/hooks/marketFeed/types";

export interface UseArbFeedParams {
	sport: string;
	selectedBooks?: string[];
	searchQuery?: string;
	filter?: (arb: ArbitrageDetail) => boolean;
	sort?: (a: ArbitrageDetail, b: ArbitrageDetail) => number;
	enabled?: boolean;
}

export interface ArbFeedResult {
	opportunities: ArbitrageDetail[];
	isLoading: boolean;
	hasSnapshot: boolean;
	error: Error | null;
	refetch: () => Promise<void>;
	isConnected: boolean;
}
