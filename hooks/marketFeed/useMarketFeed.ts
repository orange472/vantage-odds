/**
 * Real-time market feed hook with WebSocket.
 * Provides a snapshot + incremental updates, client-side filtering, and sorting.
 * Integrates with the marketFeedStore for indexed lookups and derived metrics.
 */

import { usePathname } from "expo-router";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useTimeTick } from "@/contexts/TimeTickContext";
import { useAuthStore } from "@/stores/authStore";
import { useFilterStore } from "@/stores/filterStore";
import { useMarketFeedStore } from "@/stores/marketFeedStore";
import { useShallow } from "zustand/react/shallow";

import type { MarketFeedResult, UseMarketFeedParams } from "@/hooks/marketFeed/types";
import { useMarketFeedBatching } from "@/hooks/marketFeed/useMarketFeedBatching";
import { useMarketFeedFilters } from "@/hooks/marketFeed/useMarketFeedFilters";
import { useMarketFeedSocket } from "@/hooks/marketFeed/useMarketFeedSocket";

export function useMarketFeed(params: UseMarketFeedParams): MarketFeedResult {
	const {
		sport,
		markets,
		propMarkets,
		searchQuery,
		selectedBooks,
		sortBy,
		sortDirection,
		dedupeKey,
		filter,
		sort,
		enabled = true,
	} = params;
	const { session } = useAuthStore();
	const appliedMaxStaleOldest = useFilterStore((s) => s.appliedMaxStaleOldest);
	const appliedMinEV = useFilterStore((s) => s.appliedMinEV);
	const appliedRequiredBooks = useFilterStore((s) => s.appliedRequiredBooks);
	const tick = useTimeTick(); // drives periodic re-evaluation of freshness filter
	// usePathname() returns the current route globally — "/market" on the tab,
	// "/market/abc" on the detail screen, "/arbitrage" on another tab, etc.
	// This lets us keep the WS alive when pushing to a detail screen (still
	// under /market/*) while disconnecting on actual tab switches.
	const pathname = usePathname();
	const isMarketActive = pathname.startsWith("/market");
	const isEnabled = enabled && !!sport && isMarketActive;

	const {
		bets: betsMap,
		version: betsVersion,
		searchIndex,
		sortedByEv,
		sortedByOdds,
		sortedByTime,
		sportsbooksKey,
	} = useMarketFeedStore(
		useShallow((s) => ({
			bets: s.bets,
			version: s.version,
			searchIndex: s.searchIndex,
			sortedByEv: s.sortedByEv,
			sortedByOdds: s.sortedByOdds,
			sortedByTime: s.sortedByTime,
			sportsbooksKey: s.sportsbooksKey,
		})),
	);
	// Stable function refs — keep separate to avoid shallow-compare churn
	const clearMarketFeed = useMarketFeedStore((s) => s.clear);
	const upsertMarketBets = useMarketFeedStore((s) => s.upsertBets);

	const activeBooks = useMemo(() => selectedBooks ?? [], [selectedBooks]);
	const selectedBooksKey = useMemo(() => {
		if (activeBooks.length === 0) return "all";
		return [...activeBooks].sort().join("|");
	}, [activeBooks]);

	// === State ===
	const [error, setError] = useState<Error | null>(null);
	const [hasSnapshot, setHasSnapshot] = useState(false);
	const perfRef = useRef({
		windowStart: Date.now(),
		wsMessages: 0,
		batchFlushes: 0,
		betsUpserted: 0,
		snapshotSize: 0,
		snapshotMs: 0,
		filterSortMs: 0,
	});

	// Dev-only performance counters to spot heavy costs under high update rates.
	const logPerformance = useCallback(() => {
		if (!__DEV__) return;
		const now = Date.now();
		const perf = perfRef.current;
		if (now - perf.windowStart < 5000) return;

		console.log(
			`[MarketFeed] msgs=${perf.wsMessages} batches=${perf.batchFlushes} bets=${perf.betsUpserted} filterSort=${perf.filterSortMs}ms snapshot=${perf.snapshotSize}/${perf.snapshotMs}ms`,
		);
		perf.windowStart = now;
		perf.wsMessages = 0;
		perf.batchFlushes = 0;
		perf.betsUpserted = 0;
	}, []);

	const batchIntervalMs = 250;
	const maxPendingUpdates = 5000;
	const {
		queue: queueUpdate,
		clear: clearPendingUpdates,
		shouldKeepRef,
		queueEventInfo,
	} = useMarketFeedBatching({
		sport,
		batchIntervalMs,
		maxPendingUpdates,
		onBatch: upsertMarketBets,
	});

	// Sync the EV predicate into the batching hook's ref so upsertBets
	// rejects low-EV updates at O(1) per bet instead of filtering in useMemo.
	useEffect(() => {
		if (appliedMinEV != null && appliedMinEV > 0) {
			// EV_STEPS values are fractions (0.02 = 2%), user_ev is percentage (2.0 = 2%)
			const minEvPct = appliedMinEV * 100;
			shouldKeepRef.current = (bet) => bet.user_ev != null && bet.user_ev >= minEvPct;
		} else if (appliedMinEV === 0) {
			// "0%" = positive EV only — reject null and negative
			shouldKeepRef.current = (bet) => bet.user_ev != null && bet.user_ev >= 0;
		} else {
			// null = "Any" — no EV filter
			shouldKeepRef.current = undefined;
		}
	}, [appliedMinEV, shouldKeepRef]);

	const onSnapshotMetrics = useCallback(
		(count: number, ms: number) => {
			const perf = perfRef.current;
			perf.snapshotSize = count;
			perf.snapshotMs = ms;
			logPerformance();
		},
		[logPerformance],
	);

	const onUpdateReceived = useCallback(() => {
		perfRef.current.wsMessages += 1;
		logPerformance();
	}, [logPerformance]);

	const onProcessTime = useCallback((filterMs: number, sortMs: number) => {
		perfRef.current.filterSortMs = filterMs + sortMs;
	}, []);

	useEffect(() => {
		setHasSnapshot(false);
		clearMarketFeed();
		clearPendingUpdates();
	}, [sport, clearMarketFeed, clearPendingUpdates]);

	// When the feed is disabled (tab switch away from /market/*), reset the
	// loading flag so we show a spinner on return.  Don't clear the store —
	// the fresh snapshot on reconnect will replace stale data, and the
	// detail screen may still be reading from the store.
	useEffect(() => {
		if (isEnabled) return;
		setHasSnapshot(false);
		clearPendingUpdates();
	}, [isEnabled, clearPendingUpdates]);

	// Combine market type filters for server-side filtering.
	// The backend will only send markets matching these types in both
	// the snapshot and subsequent broadcasts.
	const selectedMarkets = useMemo(() => [...(markets ?? []), ...(propMarkets ?? [])], [markets, propMarkets]);

	// Stable key for server-side filter changes (market types + freshness).
	// When these change, the subscribe message changes → WebSocket reconnects.
	// We must reset hasSnapshot so the UI shows a loading state until the new
	// snapshot arrives (prevents stale data from the old subscription showing).
	const selectedMarketsKey = useMemo(() => [...selectedMarkets].sort().join(","), [selectedMarkets]);
	const requiredBooksKey = useMemo(() => {
		if (appliedRequiredBooks.length === 0) return "";
		return [...appliedRequiredBooks].sort().join("|");
	}, [appliedRequiredBooks]);
	const prevMarketsKeyRef = useRef(selectedMarketsKey);
	const prevFreshnessRef = useRef(appliedMaxStaleOldest);
	const prevMinEVRef = useRef(appliedMinEV);
	const prevBooksKeyRef = useRef(selectedBooksKey);
	const prevRequiredBooksKeyRef = useRef(requiredBooksKey);

	useEffect(() => {
		const marketsChanged = prevMarketsKeyRef.current !== selectedMarketsKey;
		const freshnessChanged = prevFreshnessRef.current !== appliedMaxStaleOldest;
		const evChanged = prevMinEVRef.current !== appliedMinEV;
		const booksChanged = prevBooksKeyRef.current !== selectedBooksKey;
		const reqBooksChanged = prevRequiredBooksKeyRef.current !== requiredBooksKey;
		prevMarketsKeyRef.current = selectedMarketsKey;
		prevFreshnessRef.current = appliedMaxStaleOldest;
		prevMinEVRef.current = appliedMinEV;
		prevBooksKeyRef.current = selectedBooksKey;
		prevRequiredBooksKeyRef.current = requiredBooksKey;

		if (marketsChanged || freshnessChanged || evChanged || booksChanged || reqBooksChanged) {
			setHasSnapshot(false);
			clearMarketFeed();
			clearPendingUpdates();
		}
	}, [
		selectedMarketsKey,
		appliedMaxStaleOldest,
		appliedMinEV,
		selectedBooksKey,
		requiredBooksKey,
		clearMarketFeed,
		clearPendingUpdates,
	]);

	const {
		isConnected,
		isLoading,
		error: wsError,
		reconnect,
	} = useMarketFeedSocket({
		sport,
		activeBooks,
		selectedBooksKey,
		requiredBooks: appliedRequiredBooks,
		selectedMarkets,
		maxStaleNewest: null,
		maxStaleOldest: appliedMaxStaleOldest,
		minEV: appliedMinEV,
		enabled: isEnabled,
		sessionAvailable: !!session,
		setHasSnapshot,
		clearPendingUpdates,
		onBetUpdate: queueUpdate,
		onEventInfoUpdate: queueEventInfo,
		onSnapshotMetrics,
		onUpdateReceived,
	});

	useEffect(() => {
		if (!isEnabled) return setError(null);
		if (!session) return setError(new Error("Authentication required"));
		setError(wsError ?? null);
	}, [isEnabled, session, wsError]);

	const processedBets = useMarketFeedFilters({
		betsMap,
		betsVersion,
		searchIndex,
		sortedByEv,
		sortedByOdds,
		sortedByTime,
		searchQuery,
		dedupeKey,
		filter,
		sort,
		sortBy,
		sortDirection,
		onProcessTime,
		appliedMaxStaleOldest,
		appliedMinEV,
		selectedBooks: activeBooks,
		requiredBooks: appliedRequiredBooks,
		tick,
	});

	const opportunities = useMemo(() => {
		if (!isEnabled) return [];
		if (betsMap.size === 0 && !isConnected) return [];
		if (sportsbooksKey && sportsbooksKey !== selectedBooksKey) return [];
		return processedBets;
	}, [isEnabled, isConnected, betsMap, sportsbooksKey, selectedBooksKey, processedBets]);

	// === Refetch (reconnect) ===
	const refetch = async () => {
		if (isEnabled) reconnect();
	};

	const handlingBooksChange = sportsbooksKey !== null && sportsbooksKey !== selectedBooksKey;
	const loading = isLoading || (!hasSnapshot && !!session) || handlingBooksChange;

	return {
		opportunities,
		isLoading: isEnabled && loading && !error,
		hasSnapshot,
		error,
		refetch,
		isConnected,
	};
}
