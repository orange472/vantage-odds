// ── Freshness / "time ago" formatting ────────────────────────

export type TimeGranularity = "seconds" | "minutes" | "hours" | "days";

/**
 * Core formatter: converts elapsed seconds to a compact label.
 * Used by all three public freshness functions below.
 */
function formatDuration(elapsedSec: number, minGranularity: TimeGranularity = "seconds", suffix = " ago"): string {
	const s = Math.max(0, Math.floor(elapsedSec));
	if (s < 60 && minGranularity === "seconds") return `${s}s${suffix}`;
	if (s < 3600 && (minGranularity === "seconds" || minGranularity === "minutes"))
		return `${Math.floor(s / 60)}m${suffix}`;
	if (s < 86400 && minGranularity !== "days") return `${Math.max(1, Math.floor(s / 3600))}h${suffix}`;
	return `${Math.max(1, Math.floor(s / 86400))}d${suffix}`;
}

/**
 * From ISO date string → "3s ago", "5m ago", etc.
 * Handles timezone-naive strings by assuming UTC.
 */
export function formatTimeAgo(dateString: string, minGranularity?: TimeGranularity): string {
	const date = parseEventDate(dateString);
	if (!date) return "";
	const diffSec = (Date.now() - date.getTime()) / 1000;
	return formatDuration(diffSec, minGranularity);
}

/**
 * From elapsed milliseconds → "3s ago", "5m ago", etc.
 * Use when you already have `Date.now() - lastTimestamp`.
 */
export function formatElapsedMs(ms: number): string {
	return formatDuration(ms / 1000);
}

/**
 * From Unix timestamp (seconds) → "3s", "5m", "2h".
 * Compact format (no "ago" suffix) for inline display.
 */
export function formatFreshnessFromTs(unixSec: number): string {
	const diffSec = (Date.now() - unixSec * 1000) / 1000;
	return formatDuration(diffSec, "seconds", "");
}

// ── Event date parsing & formatting ──────────────────────────

/**
 * Parses an event date string into a Date object.
 * Handles both timezone-aware and timezone-naive strings.
 */
function parseEventDate(dateString?: string | null): Date | null {
	if (!dateString) return null;
	const hasTimezone = /[zZ]|[+-]\d{2}:\d{2}$/.test(dateString);
	const normalized = hasTimezone ? dateString : `${dateString}Z`;
	const date = new Date(normalized);
	if (isNaN(date.getTime())) {
		console.log("Invalid commence_time:", dateString);
		return null;
	}
	return date;
}

/**
 * Pre-computed event time information.
 * Use this to avoid multiple Date parses in components.
 */
export interface EventTimeInfo {
	/** Whether the event has started (commence_time <= now) */
	isLive: boolean;
	/** Human-readable time until event (e.g., "Starts in 2h 15m") */
	timeUntil: string;
	/** Formatted date/time (e.g., "Jan 28, 7:30 PM") */
	formattedDateTime: string;
}

/**
 * Computes all event time information in a single parse.
 * More efficient than calling isLive, formatTimeUntil, and formatEventDateTime separately.
 *
 * @param dateString - ISO date string
 * @returns All event time information
 */
export function getEventTimeInfo(dateString?: string | null): EventTimeInfo {
	const date = parseEventDate(dateString);
	if (!date) {
		return { isLive: false, timeUntil: "", formattedDateTime: "" };
	}

	const now = Date.now();
	const eventTime = date.getTime();
	const diffMs = eventTime - now;

	// isLive: event has started
	const isLive = diffMs <= 0;

	// timeUntil: only for future events
	let timeUntil = "";
	if (diffMs > 0) {
		const diffMins = Math.floor(diffMs / 60000);
		const diffHours = Math.floor(diffMins / 60);
		const diffDays = Math.floor(diffHours / 24);

		if (diffDays > 0) {
			timeUntil = `Starts in ${diffDays}d ${diffHours % 24}h`;
		} else if (diffHours > 0) {
			timeUntil = `Starts in ${diffHours}h ${diffMins % 60}m`;
		} else if (diffMins > 0) {
			timeUntil = `Starts in ${diffMins}m`;
		} else {
			timeUntil = "Starts soon";
		}
	}

	// formattedDateTime: localized display
	const formattedDateTime = date.toLocaleString(undefined, {
		month: "short",
		day: "numeric",
		hour: "2-digit",
		minute: "2-digit",
	});

	return { isLive, timeUntil, formattedDateTime };
}

/**
 * Formats the time until a future date into a human-readable string.
 * @param dateString - ISO date string
 * @returns String like "Starts in 2h 15m" or "Starts in 10m"
 */
export function formatTimeUntil(dateString?: string | null): string {
	const eventTime = parseEventDate(dateString);
	if (!eventTime) return "";

	const now = Date.now();
	const diffMs = eventTime.getTime() - now;

	if (diffMs <= 0) return "";

	const diffMins = Math.floor(diffMs / 60000);
	const diffHours = Math.floor(diffMins / 60);
	const diffDays = Math.floor(diffHours / 24);

	if (diffDays > 0) {
		return `Starts in ${diffDays}d ${diffHours % 24}h`;
	}
	if (diffHours > 0) {
		return `Starts in ${diffHours}h ${diffMins % 60}m`;
	}
	if (diffMins > 0) {
		return `Starts in ${diffMins}m`;
	}
	return "Starts soon";
}

/**
 * Checks if an event is currently live.
 */
export function isLive(dateString?: string | null): boolean {
	const eventTime = parseEventDate(dateString);
	if (!eventTime) return false;
	return eventTime.getTime() <= Date.now();
}

/**
 * Formats: "Jan 28, 7:30 PM"
 */
export function formatEventDateTime(dateString?: string | null): string {
	const date = parseEventDate(dateString);
	if (!date) return "";
	return date.toLocaleString(undefined, {
		month: "short",
		day: "numeric",
		hour: "2-digit",
		minute: "2-digit",
	});
}
