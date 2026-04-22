/**
 * Centralized EventInfo store - single source of truth for event metadata.
 *
 * Both marketFeedStore (BetDetail) and arbFeedStore (ArbitrageDetail) reference
 * events via event_id foreign keys. This store deduplicates event metadata across
 * all feed types, reducing memory usage when the same event has multiple opportunities.
 *
 * PRUNING STRATEGY: Uses aggregate-before-rebuild to handle WebSocket disconnects.
 * When either feed rebuilds, we collect EventInfo from BOTH current feed states to
 * ensure cached data from a disconnected feed doesn't lose its EventInfo references.
 */

import { EventInfo } from "@/types/betting";
import { create } from "zustand";

// Dev-only stats to verify no-op guard effectiveness
const _eventInfoStats = { calls: 0, skipped: 0, lastLogAt: Date.now() };
const logEventInfoStats = () => {
	if (!__DEV__ || _eventInfoStats.calls === 0) return;
	const now = Date.now();
	if (now - _eventInfoStats.lastLogAt < 10000) return;
	const pct = ((_eventInfoStats.skipped / _eventInfoStats.calls) * 100).toFixed(1);
	console.log(`[EventInfo] ${_eventInfoStats.calls} calls, ${_eventInfoStats.skipped} skipped (${pct}%)`);
	_eventInfoStats.calls = 0;
	_eventInfoStats.skipped = 0;
	_eventInfoStats.lastLogAt = now;
};

/** Field-by-field comparison — returns true if all fields match. */
const isEventEqual = (a: EventInfo, b: EventInfo): boolean =>
	a.event_id === b.event_id &&
	a.event_title === b.event_title &&
	a.commence_time === b.commence_time &&
	a.home_team === b.home_team &&
	a.away_team === b.away_team &&
	a.sport_key === b.sport_key;

interface EventInfoState {
	// Map of event_id -> EventInfo (mutated in place; use `version` for change detection)
	events: Map<string, EventInfo>;

	// Upsert event info (create or update)
	upsertEvent: (eventInfo: EventInfo) => void;
	upsertEvents: (eventInfos: EventInfo[]) => void;

	// Get event info by ID
	getEvent: (eventId: string) => EventInfo | null;

	// Replace all events (for snapshot updates)
	setEvents: (eventInfos: EventInfo[]) => void;

	// Clear all events
	clear: () => void;

	// Version counter for change detection
	version: number;
}

export const useEventInfoStore = create<EventInfoState>((set, get) => ({
	events: new Map(),
	version: 0,

	upsertEvent: (eventInfo) =>
		set((state) => {
			_eventInfoStats.calls++;
			const existing = state.events.get(eventInfo.event_id);
			if (existing && isEventEqual(existing, eventInfo)) {
				_eventInfoStats.skipped++;
				logEventInfoStats();
				return state;
			}
			// Preserve commence_time from the first write to avoid flicker when
			// different sportsbooks report slightly different start times for
			// the same event across different market types.
			if (existing && existing.commence_time && eventInfo.commence_time !== existing.commence_time) {
				eventInfo = { ...eventInfo, commence_time: existing.commence_time };
			}
			state.events.set(eventInfo.event_id, eventInfo);
			logEventInfoStats();
			return { version: state.version + 1 };
		}),

	upsertEvents: (eventInfos) =>
		set((state) => {
			let changed = false;
			for (let info of eventInfos) {
				const existing = state.events.get(info.event_id);
				if (existing && isEventEqual(existing, info)) continue;
				// Preserve commence_time from first write (see upsertEvent)
				if (existing && existing.commence_time && info.commence_time !== existing.commence_time) {
					info = { ...info, commence_time: existing.commence_time };
					if (isEventEqual(existing, info)) continue;
				}
				state.events.set(info.event_id, info);
				changed = true;
			}
			if (!changed) return state;
			return { version: state.version + 1 };
		}),

	getEvent: (eventId) => {
		return get().events.get(eventId) ?? null;
	},

	setEvents: (eventInfos) => {
		const state = get();
		state.events.clear();
		for (const info of eventInfos) {
			state.events.set(info.event_id, info);
		}
		set({ version: state.version + 1 });
	},

	clear: () =>
		set((state) => {
			state.events.clear();
			return { version: state.version + 1 };
		}),
}));

/**
 * Hook to get a single event by ID.
 * Returns null if not found.
 */
export function useEventInfo(eventId: string | null): EventInfo | null {
	return useEventInfoStore((state) => (eventId ? (state.events.get(eventId) ?? null) : null));
}

/**
 * Hook to get multiple events by IDs.
 * Filters out nulls for events not found.
 */
export function useEventInfos(eventIds: (string | null)[]): (EventInfo | null)[] {
	return useEventInfoStore((state) => eventIds.map((id) => (id ? (state.events.get(id) ?? null) : null)));
}
