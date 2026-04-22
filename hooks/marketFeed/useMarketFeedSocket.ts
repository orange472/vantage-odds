import { useCallback, useMemo, useRef } from "react";

import { API_URL } from "@/constants/config";
import { useWebSocketFeed } from "@/hooks/useWebSocketFeed";
import { useMarketFeedStore } from "@/stores/marketFeedStore";
import { useEventInfoStore } from "@/stores/eventInfoStore";
import { marketToBetDetails } from "@/utils/marketAdapter";
import type { BetDetail, EventInfo } from "@/types/betting";
import type { WireEVMetadata, WireMarketSnapshot } from "@/types/market";

import { buildWebSocketUrl, updateToMarket } from "@/hooks/marketFeed/helpers";
import { MessageData } from "@/hooks/marketFeed/types";

interface MarketFeedSocketParams {
	sport: string;
	activeBooks: string[];
	selectedBooksKey: string;
	requiredBooks: string[];
	/** Market types to request from the server (e.g. ["moneyline", "spread"]). Empty = all. */
	selectedMarkets: string[];
	/** Server-side freshness thresholds (seconds). null = no filter. */
	maxStaleNewest: number | null;
	maxStaleOldest: number | null;
	/** Minimum EV threshold for server-side filtering (e.g. 0.02 = 2%). null = no filter. */
	minEV: number | null;
	enabled: boolean;
	sessionAvailable: boolean;
	setHasSnapshot: (value: boolean) => void;
	clearPendingUpdates: () => void;
	onBetUpdate: (bet: BetDetail) => void;
	onEventInfoUpdate: (eventInfo: EventInfo) => void;
	onSnapshotMetrics: (count: number, ms: number) => void;
	onUpdateReceived: () => void;
}

/**
 * Apply server-sent EV metadata onto a BetDetail in-place.
 *
 * Also resolves user_best_odds by looking up the book in book_odds.
 * This avoids an O(K) find() per sort comparison later.
 */
function applyEvMetadata(bet: BetDetail, evMeta: WireEVMetadata | undefined, side: 0 | 1): void {
	if (!evMeta) return;
	const ev = side === 0 ? evMeta.ev0 : evMeta.ev1;
	const book = side === 0 ? evMeta.book0 : evMeta.book1;
	// Server sends fractional EV (0.05 = 5%). Convert to percentage for display.
	bet.user_ev = ev != null ? Number((ev * 100).toFixed(2)) : null;
	bet.user_best_book = book;
	// Resolve user_best_odds from book_odds for O(1) sort access
	if (book) {
		const entry = bet.book_odds?.find((o) => o.book === book);
		bet.user_best_odds = entry?.odds ?? 0;
	} else {
		bet.user_best_odds = 0;
	}
}

/** Pure predicate — stable reference safe to pass as a prop. */
const isBetsSnapshot = (msg: { type?: string; feed?: string }) => msg.type === "snapshot" && msg.feed === "bets";

/** Merge a delta update's dynamic fields onto a cached full market snapshot. */
function mergeDelta(cached: WireMarketSnapshot, msg: MessageData): WireMarketSnapshot {
	return {
		...cached,
		fair_odds_0: msg.fair_odds_0 as number,
		fair_odds_1: msg.fair_odds_1 as number,
		freshest_ts: msg.freshest_ts as number,
		n_books: (msg.n_books as number) ?? cached.n_books,
		std_0: (msg.std_0 as number) ?? cached.std_0,
		std_1: (msg.std_1 as number) ?? cached.std_1,
		offers: msg.offers as WireMarketSnapshot["offers"],
		arbitrages: msg.arbitrages as WireMarketSnapshot["arbitrages"],
		kalshi: msg.kalshi as WireMarketSnapshot["kalshi"],
	};
}

export function useMarketFeedSocket({
	sport,
	activeBooks,
	selectedBooksKey,
	requiredBooks,
	selectedMarkets,
	maxStaleNewest,
	maxStaleOldest,
	minEV,
	enabled,
	sessionAvailable,
	setHasSnapshot,
	clearPendingUpdates,
	onBetUpdate,
	onEventInfoUpdate,
	onSnapshotMetrics,
	onUpdateReceived,
}: MarketFeedSocketParams) {
	const setMarketSnapshot = useMarketFeedStore((state) => state.setSnapshot);
	const setSportsbooksKey = useMarketFeedStore((state) => state.setsportsbooksKey);

	// Cache last-known full market state per key for delta merge
	const marketCacheRef = useRef<Map<string, WireMarketSnapshot>>(new Map());

	const wsUrl = buildWebSocketUrl(API_URL);
	// Stable key for selectedMarkets to avoid unnecessary reconnections
	const marketsKey = useMemo(() => [...selectedMarkets].sort().join(","), [selectedMarkets]);
	const booksKey = useMemo(() => [...activeBooks].sort().join(","), [activeBooks]);
	const requiredBooksKey = useMemo(() => [...requiredBooks].sort().join(","), [requiredBooks]);
	const subscribeMessage = useMemo(
		() => ({
			action: "subscribe",
			feed: "bets",
			sport,
			...(selectedMarkets.length > 0 ? { markets: selectedMarkets } : {}),
			...(activeBooks.length > 0 ? { include_books: activeBooks } : {}),
			...(requiredBooks.length > 0 ? { must_have_books: requiredBooks } : {}),
			...(maxStaleOldest != null ? { max_stale_oldest: maxStaleOldest } : {}),
			...(minEV != null ? { min_ev: minEV } : {}),
		}),
		// eslint-disable-next-line react-hooks/exhaustive-deps
		[sport, marketsKey, booksKey, requiredBooksKey, maxStaleOldest, minEV],
	);

	const onMessage = (msg: MessageData) => {
		if (msg.type === "snapshot" && msg.feed === "bets" && msg.data) {
			// Snapshot: data is Record<market_key, WireMarketSnapshot>
			// ev_metadata is Record<market_key, WireEVMetadata>
			clearPendingUpdates();
			const startTime = Date.now();
			const allBets: BetDetail[] = [];
			const eventInfos = [];
			const seenEvents = new Set<string>();
			const cache = marketCacheRef.current;
			cache.clear();

			const evMetadataMap = msg.ev_metadata as Record<string, WireEVMetadata> | undefined;

			for (const [key, market] of Object.entries(msg.data)) {
				cache.set(key, market);
				const { bets, eventInfo } = marketToBetDetails(key, market);

				// Deduplicate EventInfo by event_id
				if (!seenEvents.has(eventInfo.event_id)) {
					seenEvents.add(eventInfo.event_id);
					eventInfos.push(eventInfo);
				}

				// Apply server-sent EV metadata directly onto BetDetail
				const evMeta = evMetadataMap?.[key];
				applyEvMetadata(bets[0], evMeta, 0);
				applyEvMetadata(bets[1], evMeta, 1);

				allBets.push(bets[0], bets[1]);
			}

			// Populate central EventInfo store
			useEventInfoStore.getState().setEvents(eventInfos);

			// Filter out negative-EV sides before storing — server sends both
			// sides of a market if either has positive EV.
			let snapshotBets = allBets;
			if (minEV != null) {
				const minEvPct = minEV > 0 ? minEV * 100 : 0;
				snapshotBets = allBets.filter((b) => b.user_ev != null && b.user_ev >= minEvPct);
			}

			setHasSnapshot(true);
			setMarketSnapshot(sport, snapshotBets);
			setSportsbooksKey(selectedBooksKey);
			onSnapshotMetrics(allBets.length, Date.now() - startTime);
		} else if (msg.type === "update" && msg.key) {
			const key = msg.key as string;
			let market: WireMarketSnapshot;

			if (msg.delta) {
				const cached = marketCacheRef.current.get(key);
				if (!cached) return; // No cache yet; wait for snapshot
				market = mergeDelta(cached, msg);
			} else {
				// Full update (first broadcast for this key)
				// Guard: skip if market type not in our filter (safety net)
				if (
					selectedMarkets.length > 0 &&
					msg.market_type &&
					!selectedMarkets.includes(msg.market_type as string)
				) {
					return;
				}
				market = updateToMarket(msg);
			}
			marketCacheRef.current.set(key, market);

			if (market.sport !== sport) return;
			const { bets, eventInfo } = marketToBetDetails(key, market);

			// Queue EventInfo for batched upsert (flushed alongside bets)
			onEventInfoUpdate(eventInfo);

			// Apply server-sent EV metadata directly onto BetDetail
			const evMeta = msg.ev_metadata as WireEVMetadata | undefined;
			applyEvMetadata(bets[0], evMeta, 0);
			applyEvMetadata(bets[1], evMeta, 1);

			onBetUpdate(bets[0]);
			onBetUpdate(bets[1]);
			onUpdateReceived();
		}
	};

	const onMessageCallback = useCallback(onMessage, [
		sport,
		selectedBooksKey,
		selectedMarkets,
		clearPendingUpdates,
		setHasSnapshot,
		setMarketSnapshot,
		setSportsbooksKey,
		onSnapshotMetrics,
		onBetUpdate,
		onEventInfoUpdate,
		onUpdateReceived,
	]);

	return useWebSocketFeed({
		url: wsUrl,
		subscribeMessage,
		enabled: sessionAvailable && enabled,
		isSnapshot: isBetsSnapshot,
		onMessage: onMessageCallback,
	});
}
