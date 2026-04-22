/**
 * Real-time arbitrage feed hook with WebSocket.
 * Provides snapshot + incremental updates, client-side filtering, and sorting.
 * Mirrors useMarketFeed architecture with arbFeedStore for indexed lookups.
 */

import { usePathname } from "expo-router";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useArbFeedStore } from "@/stores/arbFeedStore";
import { useAuthStore } from "@/stores/authStore";
import { useFilterStore } from "@/stores/filterStore";
import { useShallow } from "zustand/react/shallow";

import type { ArbFeedResult, UseArbFeedParams } from "@/hooks/arbFeed/types";
import { useArbFeedBatching } from "@/hooks/arbFeed/useArbFeedBatching";
import { useArbFeedFilters } from "@/hooks/arbFeed/useArbFeedFilters";
import { useArbFeedSocket } from "@/hooks/arbFeed/useArbFeedSocket";

export function useArbFeed(params: UseArbFeedParams): ArbFeedResult {
	const { sport, selectedBooks, searchQuery, filter, sort, enabled = true } = params;
	const { session } = useAuthStore();
	const appliedMaxStaleOldest = useFilterStore((s) => s.arbAppliedMaxStaleOldest);
	const appliedRequiredBooks = useFilterStore((s) => s.arbAppliedRequiredBooks);
	const pathname = usePathname();
	const isArbActive = pathname.startsWith("/arbitrage");
	const isEnabled = enabled && !!sport && isArbActive;

	const {
		arbs: arbsMap,
		version: arbsVersion,
		searchIndex,
		sortedByProfit,
	} = useArbFeedStore(
		useShallow((s) => ({
			arbs: s.arbs,
			version: s.version,
			searchIndex: s.searchIndex,
			sortedByProfit: s.sortedByProfit,
		})),
	);
	const clearArbFeed = useArbFeedStore((s) => s.clear);
	const upsertArbs = useArbFeedStore((s) => s.upsertArbs);

	const [error, setError] = useState<Error | null>(null);
	const [hasSnapshot, setHasSnapshot] = useState(false);
	const perfRef = useRef({
		windowStart: Date.now(),
		wsMessages: 0,
		snapshotSize: 0,
		snapshotMs: 0,
	});

	const logPerformance = useCallback(() => {
		if (!__DEV__) return;
		const now = Date.now();
		const perf = perfRef.current;
		if (now - perf.windowStart < 5000) return;

		console.log(`[ArbFeed] msgs=${perf.wsMessages} snapshot=${perf.snapshotSize}/${perf.snapshotMs}ms`);
		perf.windowStart = now;
		perf.wsMessages = 0;
	}, []);

	const batchIntervalMs = 250;
	const maxPendingUpdates = 5000;
	const {
		queue: queueUpdate,
		clear: clearPendingUpdates,
		queueEventInfo,
	} = useArbFeedBatching({
		sport,
		batchIntervalMs,
		maxPendingUpdates,
		onBatch: upsertArbs,
	});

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

	// Reset on sport change
	useEffect(() => {
		setHasSnapshot(false);
		clearArbFeed();
		clearPendingUpdates();
	}, [sport, clearArbFeed, clearPendingUpdates]);

	// When the feed is disabled (tab switch away from /arbitrage/*), reset the
	// loading flag so we show a spinner on return.  Don't clear the store —
	// the fresh snapshot on reconnect will replace stale data, and the
	// detail screen may still be reading from the store.
	useEffect(() => {
		if (isEnabled) return;
		setHasSnapshot(false);
		clearPendingUpdates();
	}, [isEnabled, clearPendingUpdates]);

	// Reset when freshness filter changes (triggers re-subscribe with new threshold)
	const prevFreshnessRef = useRef(appliedMaxStaleOldest);
	useEffect(() => {
		const changed = prevFreshnessRef.current !== appliedMaxStaleOldest;
		prevFreshnessRef.current = appliedMaxStaleOldest;
		if (changed) {
			setHasSnapshot(false);
			clearArbFeed();
			clearPendingUpdates();
		}
	}, [appliedMaxStaleOldest, clearArbFeed, clearPendingUpdates]);

	// Reset when book filter changes (triggers re-subscribe with new books)
	const activeBooks = useMemo(() => selectedBooks ?? [], [selectedBooks]);
	const selectedBooksKey = useMemo(() => {
		if (activeBooks.length === 0) return "all";
		return [...activeBooks].sort().join("|");
	}, [activeBooks]);
	const requiredBooksKey = useMemo(() => {
		if (appliedRequiredBooks.length === 0) return "";
		return [...appliedRequiredBooks].sort().join("|");
	}, [appliedRequiredBooks]);
	const prevBooksRef = useRef(selectedBooksKey);
	const prevRequiredBooksRef = useRef(requiredBooksKey);
	useEffect(() => {
		const booksChanged = prevBooksRef.current !== selectedBooksKey;
		const reqChanged = prevRequiredBooksRef.current !== requiredBooksKey;
		prevBooksRef.current = selectedBooksKey;
		prevRequiredBooksRef.current = requiredBooksKey;
		if (booksChanged || reqChanged) {
			setHasSnapshot(false);
			clearArbFeed();
			clearPendingUpdates();
		}
	}, [selectedBooksKey, requiredBooksKey, clearArbFeed, clearPendingUpdates]);

	const {
		isConnected,
		isLoading,
		error: wsError,
		reconnect,
	} = useArbFeedSocket({
		sport,
		selectedBooks: activeBooks.length > 0 ? activeBooks : undefined,
		requiredBooks: appliedRequiredBooks.length > 0 ? appliedRequiredBooks : undefined,
		maxStaleOldest: appliedMaxStaleOldest,
		enabled: isEnabled,
		sessionAvailable: !!session,
		setHasSnapshot,
		clearPendingUpdates,
		onArbUpdate: queueUpdate,
		onEventInfoUpdate: queueEventInfo,
		onSnapshotMetrics,
		onUpdateReceived,
	});

	useEffect(() => {
		if (!isEnabled) return setError(null);
		if (!session) return setError(new Error("Authentication required"));
		setError(wsError ?? null);
	}, [isEnabled, session, wsError]);

	const processedArbs = useArbFeedFilters({
		arbsMap,
		arbsVersion,
		searchIndex,
		sortedByProfit,
		searchQuery,
		filter,
		sort,
		selectedBooks: activeBooks,
		requiredBooks: appliedRequiredBooks,
		maxStaleOldest: appliedMaxStaleOldest,
	});

	const opportunities = useMemo(() => {
		if (!isEnabled) return [];
		if (arbsMap.size === 0 && !isConnected) return [];
		return processedArbs;
	}, [isEnabled, isConnected, arbsMap, processedArbs]);

	const refetch = async () => {
		if (isEnabled) reconnect();
	};

	const loading = isLoading || (!hasSnapshot && !!session);

	return {
		opportunities,
		isLoading: isEnabled && loading && !error,
		hasSnapshot,
		error,
		refetch,
		isConnected,
	};
}
