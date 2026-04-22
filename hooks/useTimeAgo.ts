import { useTimeTick } from "@/contexts/TimeTickContext";

type TimeGranularity = "seconds" | "minutes" | "hours" | "days";

interface UseTimeAgoOptions {
	/** Minimum granularity to display (default: "seconds") */
	minGranularity?: TimeGranularity;
}

/**
 * Hook to convert a date string to a human-readable "time ago" format.
 * Uses the global TimeTickProvider for updates instead of individual timers.
 *
 * @param dateString - ISO date string (UTC assumed if no timezone)
 * @param options - Configuration options
 * @returns Human-readable time ago string (e.g., "5s ago", "2m ago", "1h ago")
 *
 * @example
 * // Show seconds (default)
 * const freshness = useTimeAgo(timestamp);
 *
 * @example
 * // Minimum granularity of minutes (never show seconds)
 * const freshness = useTimeAgo(timestamp, { minGranularity: "minutes" });
 */
export function useTimeAgo(dateString?: string | null, options?: UseTimeAgoOptions): string {
	// Subscribe to the global tick, which causes components to recompute together
	const tick = useTimeTick();
	void tick;

	const { minGranularity = "seconds" } = options ?? {};

	if (!dateString) return "";

	const hasTimezone = /[zZ]|[+-]\d{2}:\d{2}$/.test(dateString);
	const normalizedDate = hasTimezone ? dateString : `${dateString}Z`;

	const diffMs = Date.now() - new Date(normalizedDate).getTime();
	const diffSec = Math.max(0, diffMs / 1000);

	if (diffSec < 60 && minGranularity === "seconds") {
		return `${Math.floor(diffSec)}s ago`;
	}
	if (diffSec < 3600 && ["seconds", "minutes"].includes(minGranularity)) {
		const mins = Math.max(0, Math.floor(diffSec / 60));
		return `${mins}m ago`;
	}
	if (diffSec < 86400 && ["seconds", "minutes", "hours"].includes(minGranularity)) {
		const hours = Math.max(1, Math.floor(diffSec / 3600));
		return `${hours}h ago`;
	}
	const days = Math.max(1, Math.floor(diffSec / 86400));
	return `${days}d ago`;
}
