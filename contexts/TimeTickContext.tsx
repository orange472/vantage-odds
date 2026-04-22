import React, { createContext, useContext, useEffect, useState } from "react";

/**
 * Time Tick Context
 * =================
 *
 * Provides a global timer that triggers re-renders for time-ago displays.
 *
 * Usage:
 * - Wrap app with TimeTickProvider (slow interval for list views)
 * - Nest another TimeTickProvider in detail pages (fast interval for precision)
 * - React's Context naturally uses the closest provider
 *
 * @example
 * // Root layout: 15-second updates for lists
 * <TimeTickProvider intervalMs={15000}>
 *   <App />
 * </TimeTickProvider>
 *
 * // Detail page: 5-second updates for freshness precision
 * <TimeTickProvider intervalMs={5000}>
 *   <DetailContent />
 * </TimeTickProvider>
 */

interface TimeTickContextValue {
	tick: number;
}

const TimeTickContext = createContext<TimeTickContextValue | null>(null);

interface TimeTickProviderProps {
	/** Interval in milliseconds between ticks (default: 15000 = 15 seconds) */
	intervalMs?: number;
	children: React.ReactNode;
}

/**
 * Provider that creates a timer and broadcasts "ticks" to all consumers.
 * Nest providers with different intervals - the closest one wins.
 */
export function TimeTickProvider({
	intervalMs = 15000,
	children,
}: TimeTickProviderProps) {
	const [tick, setTick] = useState(0);

	useEffect(() => {
		const timer = setInterval(() => {
			setTick((value) => value + 1);
		}, intervalMs);

		return () => {
			clearInterval(timer);
		};
	}, [intervalMs]);

	return (
		<TimeTickContext.Provider value={{ tick }}>
			{children}
		</TimeTickContext.Provider>
	);
}

/**
 * Hook to subscribe to the time tick.
 * Returns the current tick count, which changes on each interval.
 */
export function useTimeTick(): number {
	const context = useContext(TimeTickContext);
	return context?.tick ?? 0;
}

// Aliases for semantic clarity (optional, same underlying provider)
export const SlowTimeTickProvider = TimeTickProvider;
export const FastTimeTickProvider = TimeTickProvider;
