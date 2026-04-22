import { startTransition, useCallback, useEffect, useRef } from "react";

import { ArbitrageDetail, EventInfo } from "@/types/betting";
import { useEventInfoStore } from "@/stores/eventInfoStore";

interface ArbFeedBatchingParams {
	sport: string;
	batchIntervalMs: number;
	maxPendingUpdates: number;
	onBatch: (sport: string, arbs: ArbitrageDetail[]) => void;
}

export function useArbFeedBatching({ sport, batchIntervalMs, maxPendingUpdates, onBatch }: ArbFeedBatchingParams) {
	const pendingUpdatesRef = useRef<Map<string, ArbitrageDetail>>(new Map());
	const pendingEventInfosRef = useRef<Map<string, EventInfo>>(new Map());
	const flushTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
	const adaptiveIntervalRef = useRef(batchIntervalMs);

	const clear = useCallback(() => {
		pendingUpdatesRef.current.clear();
		pendingEventInfosRef.current.clear();
		if (flushTimeoutRef.current) {
			clearTimeout(flushTimeoutRef.current);
			flushTimeoutRef.current = null;
		}
	}, []);

	const flush = useCallback(() => {
		if (flushTimeoutRef.current) {
			clearTimeout(flushTimeoutRef.current);
			flushTimeoutRef.current = null;
		}
		const pending = pendingUpdatesRef.current;
		const pendingEvents = pendingEventInfosRef.current;
		if (pending.size === 0 && pendingEvents.size === 0) return;
		const batch = Array.from(pending.values());
		const eventBatch = pendingEvents.size > 0 ? Array.from(pendingEvents.values()) : null;
		pending.clear();
		pendingEvents.clear();

		// Adapt interval based on batch size to prevent backpressure collapse
		if (batch.length > 200) {
			adaptiveIntervalRef.current = Math.min(adaptiveIntervalRef.current * 1.5, 1000);
		} else if (batch.length < 50) {
			adaptiveIntervalRef.current = Math.max(batchIntervalMs, adaptiveIntervalRef.current * 0.75);
		}

		// Wrap in startTransition so React can yield to user interactions
		startTransition(() => {
			// Flush EventInfo FIRST so store is populated before arb renders
			if (eventBatch) {
				useEventInfoStore.getState().upsertEvents(eventBatch);
			}
			if (batch.length > 0) {
				onBatch(sport, batch);
			}
		});
	}, [onBatch, sport, batchIntervalMs]);

	const scheduleFlush = useCallback(() => {
		if (flushTimeoutRef.current) return;
		flushTimeoutRef.current = setTimeout(() => {
			flush();
		}, adaptiveIntervalRef.current);
	}, [flush]);

	const queue = useCallback(
		(arb: ArbitrageDetail) => {
			const id = String(arb.id);
			if (!id) return;
			pendingUpdatesRef.current.set(id, arb);
			if (pendingUpdatesRef.current.size >= maxPendingUpdates) {
				flush();
			} else {
				scheduleFlush();
			}
		},
		[flush, maxPendingUpdates, scheduleFlush],
	);

	const queueEventInfo = useCallback((eventInfo: EventInfo) => {
		pendingEventInfosRef.current.set(eventInfo.event_id, eventInfo);
	}, []);

	useEffect(() => {
		return () => {
			clear();
		};
	}, [clear]);

	return { queue, flush, clear, queueEventInfo };
}
