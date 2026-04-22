import { useCallback, useMemo, useRef } from "react";

import { API_URL } from "@/constants/config";
import { useWebSocketFeed } from "@/hooks/useWebSocketFeed";
import { useArbFeedStore } from "@/stores/arbFeedStore";
import { useEventInfoStore } from "@/stores/eventInfoStore";
import { ArbitrageDetail, EventInfo } from "@/types/betting";
import type { WireMarketSnapshot } from "@/types/market";
import { marketToArbitrageDetails } from "@/utils/marketAdapter";

import { buildWebSocketUrl, updateToMarket } from "@/hooks/marketFeed/helpers";
import type { MessageData } from "@/hooks/arbFeed/types";

interface ArbFeedSocketParams {
	sport: string;
	selectedBooks?: string[];
	requiredBooks?: string[];
	maxStaleOldest: number | null;
	enabled: boolean;
	sessionAvailable: boolean;
	setHasSnapshot: (value: boolean) => void;
	clearPendingUpdates: () => void;
	onArbUpdate: (arb: ArbitrageDetail) => void;
	onEventInfoUpdate: (eventInfo: EventInfo) => void;
	onSnapshotMetrics: (count: number, ms: number) => void;
	onUpdateReceived: () => void;
}

export function useArbFeedSocket({
	sport,
	selectedBooks,
	requiredBooks,
	maxStaleOldest,
	enabled,
	sessionAvailable,
	setHasSnapshot,
	clearPendingUpdates,
	onArbUpdate,
	onEventInfoUpdate,
	onSnapshotMetrics,
	onUpdateReceived,
}: ArbFeedSocketParams) {
	const setArbSnapshot = useArbFeedStore((state) => state.setSnapshot);

	// Cache last-known full market state per key for delta merge
	const marketCacheRef = useRef<Map<string, WireMarketSnapshot>>(new Map());

	const wsUrl = buildWebSocketUrl(API_URL);
	const subscribeMessage = useMemo(
		() => ({
			action: "subscribe",
			feed: "arbs",
			sport,
			...(selectedBooks && selectedBooks.length > 0 ? { include_books: selectedBooks } : {}),
			...(requiredBooks && requiredBooks.length > 0 ? { must_have_books: requiredBooks } : {}),
			...(maxStaleOldest != null ? { max_stale_oldest: maxStaleOldest } : {}),
		}),
		[sport, selectedBooks, requiredBooks, maxStaleOldest],
	);

	const isSnapshot = (msg: { type?: string; feed?: string }) => msg.type === "snapshot" && msg.feed === "arbs";
	const isSnapshotCallback = useCallback(isSnapshot, []);

	const onMessage = (msg: MessageData) => {
		if (msg.type === "snapshot" && msg.feed === "arbs" && msg.data) {
			clearPendingUpdates();
			const startTime = Date.now();
			const allArbs: ArbitrageDetail[] = [];
			const eventInfos = [];
			const seenEvents = new Set<string>();
			const cache = marketCacheRef.current;
			cache.clear();

			// First pass: extract all EventInfo and populate central store
			for (const [key, market] of Object.entries(msg.data)) {
				cache.set(key, market);
				const { arbs, eventInfo } = marketToArbitrageDetails(key, market);

				// Deduplicate EventInfo by event_id
				if (!seenEvents.has(eventInfo.event_id)) {
					seenEvents.add(eventInfo.event_id);
					eventInfos.push(eventInfo);
				}

				allArbs.push(...arbs);
			}

			// Populate central EventInfo store FIRST
			useEventInfoStore.getState().upsertEvents(eventInfos);

			setHasSnapshot(true);
			setArbSnapshot(sport, allArbs);
			onSnapshotMetrics(allArbs.length, Date.now() - startTime);
		} else if (msg.type === "update" && msg.key) {
			const key = msg.key as string;
			let market: WireMarketSnapshot;

			if (msg.delta) {
				const cached = marketCacheRef.current.get(key);
				if (!cached) return;
				market = {
					...cached,
					fair_odds_0: msg.fair_odds_0 as number,
					fair_odds_1: msg.fair_odds_1 as number,
					freshest_ts: msg.freshest_ts as number,
					offers: msg.offers as WireMarketSnapshot["offers"],
					arbitrages: msg.arbitrages as WireMarketSnapshot["arbitrages"],
					kalshi: msg.kalshi as WireMarketSnapshot["kalshi"],
				};
			} else {
				market = updateToMarket(msg);
			}
			marketCacheRef.current.set(key, market);

			if (market.sport !== sport) return;
			const { arbs, eventInfo } = marketToArbitrageDetails(key, market);

			// Queue EventInfo for batched upsert (flushed alongside arbs)
			onEventInfoUpdate(eventInfo);

			// Now update arbitrages
			for (const arb of arbs) {
				onArbUpdate(arb);
			}
			onUpdateReceived();
		}
	};

	const onMessageCallback = useCallback(onMessage, [
		sport,
		clearPendingUpdates,
		setHasSnapshot,
		setArbSnapshot,
		onSnapshotMetrics,
		onArbUpdate,
		onEventInfoUpdate,
		onUpdateReceived,
	]);

	return useWebSocketFeed({
		url: wsUrl,
		subscribeMessage,
		enabled: sessionAvailable && enabled,
		isSnapshot: isSnapshotCallback,
		onMessage: onMessageCallback,
	});
}
