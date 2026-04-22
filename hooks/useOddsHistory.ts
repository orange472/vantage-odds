import { useState, useEffect, useRef, useMemo, useCallback } from "react";
import type { HistoryTick, HistoryServerMessage, ChartDataPoint } from "@/types/history";

const API_URL = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8000";

const DEBUG = __DEV__; // Enable debug logging in development

function buildHistoryWebSocketUrl(apiUrl: string): string {
	const protocol = apiUrl.startsWith("https") ? "wss" : "ws";
	const host = apiUrl.replace(/^https?:\/\//, "");
	const url = `${protocol}://${host}/ws/history`;
	if (DEBUG) console.log("[OddsHistory] Building URL:", url);
	return url;
}

/**
 * Deduplicate and sort ticks by timestamp.
 * Uses market_key + ts + book + side as unique key.
 */
function dedupeAndSort(ticks: HistoryTick[]): HistoryTick[] {
	const seen = new Map<string, HistoryTick>();

	for (const tick of ticks) {
		const key = `${tick.market_key}:${tick.ts}:${tick.book}:${tick.side}`;
		// Keep the latest if duplicate (same ts but different data)
		if (!seen.has(key) || tick.ts >= (seen.get(key)?.ts ?? 0)) {
			seen.set(key, tick);
		}
	}

	return [...seen.values()].sort((a, b) => a.ts - b.ts);
}

/** Fixed color for the "fair" composite line — always visually distinct. */
const FAIR_COLOR = "#6366f1"; // Indigo

/** Rotating palette for sportsbooks — assigned in order of appearance. */
const BOOK_PALETTE = [
	"#1d4ed8", // Blue
	"#15803d", // Green
	"#ca8a04", // Amber
	"#dc2626", // Red
	"#7c3aed", // Violet
	"#0d9488", // Teal
	"#c026d3", // Fuchsia
	"#ea580c", // Orange
	"#0284c7", // Sky
	"#059669", // Emerald
	"#be185d", // Pink
	"#4338ca", // Indigo dark
];

export interface UseOddsHistoryOptions {
	marketKey: string;
	side: number;
	enabled?: boolean;
}

export interface UseOddsHistoryResult {
	/** All ticks for the requested side. */
	ticks: HistoryTick[];

	/** Whether we're still loading the initial snapshot. */
	isLoading: boolean;

	/** Error message if connection failed. */
	error: string | null;

	/** Unique books present in the data. */
	availableBooks: string[];

	/** Chart-ready data grouped by book. */
	chartData: Map<string, ChartDataPoint[]>;

	/** Color assignments for each book. */
	bookColors: Map<string, string>;

	/** Force reconnect (e.g., after error). */
	reconnect: () => void;
}

/**
 * Hook for fetching and streaming odds history for a single market.
 *
 * Implements gap-free sync protocol:
 * 1. Subscribe to market_key → buffer incoming ticks
 * 2. Request snapshot
 * 3. On snapshot_end → merge buffered ticks after sync_ts
 *
 * @example
 * ```tsx
 * const { ticks, isLoading, chartData, bookColors } = useOddsHistory({
 *   marketKey: "nba:spread:lakers-celtics",
 *   side: 0,
 *   enabled: activeTab === "history"
 * });
 * ```
 */
export function useOddsHistory({ marketKey, side, enabled = true }: UseOddsHistoryOptions): UseOddsHistoryResult {
	const [ticks, setTicks] = useState<HistoryTick[]>([]);
	const [isLoading, setIsLoading] = useState(true);
	const [error, setError] = useState<string | null>(null);
	const [reconnectKey, setReconnectKey] = useState(0);

	// Refs for gap-free sync
	const bufferRef = useRef<HistoryTick[]>([]);
	const syncTsRef = useRef<number | null>(null);
	const wsRef = useRef<WebSocket | null>(null);

	const reconnect = useCallback(() => {
		setReconnectKey((k) => k + 1);
		setError(null);
		setIsLoading(true);
	}, []);

	useEffect(() => {
		if (!enabled || !marketKey) {
			if (DEBUG) console.log("[OddsHistory] Skipping - enabled:", enabled, "marketKey:", marketKey);
			return;
		}

		if (DEBUG) console.log("[OddsHistory] Starting connection for marketKey:", marketKey, "side:", side);

		// Reset state
		setTicks([]);
		setIsLoading(true);
		setError(null);
		bufferRef.current = [];
		syncTsRef.current = null;

		const url = buildHistoryWebSocketUrl(API_URL);
		const ws = new WebSocket(url);
		wsRef.current = ws;

		ws.onopen = () => {
			if (DEBUG) console.log("[OddsHistory] Connected!");

			// Step 1: Subscribe first (so we don't miss ticks during snapshot)
			const subscribeMsg = { action: "subscribe", market_keys: [marketKey] };
			if (DEBUG) console.log("[OddsHistory] Sending subscribe:", subscribeMsg);
			ws.send(JSON.stringify(subscribeMsg));

			// Step 2: Request snapshot
			const snapshotMsg = { action: "snapshot", market_keys: [marketKey] };
			if (DEBUG) console.log("[OddsHistory] Sending snapshot request:", snapshotMsg);
			ws.send(JSON.stringify(snapshotMsg));
		};

		ws.onmessage = (event) => {
			try {
				const data = JSON.parse(event.data) as HistoryServerMessage;
				if (DEBUG) console.log("[OddsHistory] Message received:", data.type, data);

				switch (data.type) {
					case "tick": {
						// Filter for our side only
						if (data.side !== side) {
							if (DEBUG) console.log("[OddsHistory] Ignoring tick for other side:", data.side);
							break;
						}

						const tick: HistoryTick = {
							market_key: data.market_key,
							ts: data.ts,
							book: data.book,
							side: data.side,
							odds: data.odds,
						};

						if (syncTsRef.current === null) {
							// Still waiting for snapshot — buffer
							bufferRef.current.push(tick);
							if (DEBUG) console.log("[OddsHistory] Buffering tick (waiting for snapshot)");
						} else if (data.ts > syncTsRef.current) {
							// Live tick after sync — append
							setTicks((prev) => [...prev, tick]);
							if (DEBUG) console.log("[OddsHistory] Live tick appended");
						}
						break;
					}

					case "snapshot_start":
						syncTsRef.current = data.sync_ts;
						if (DEBUG) console.log("[OddsHistory] Snapshot started, sync_ts:", data.sync_ts);
						break;

					case "snapshot_batch": {
						// Filter for our side and add to state
						const sideTicks = data.ticks.filter((t) => t.side === side);
						if (DEBUG)
							console.log("[OddsHistory] Snapshot batch:", sideTicks.length, "ticks for side", side);
						setTicks((prev) => [...prev, ...sideTicks]);
						break;
					}

					case "snapshot_end": {
						// Merge buffered ticks after sync point
						const newTicks = bufferRef.current.filter((t) => t.ts > syncTsRef.current!);
						setTicks((prev) => {
							const merged = dedupeAndSort([...prev, ...newTicks]);
							if (DEBUG) console.log("[OddsHistory] Snapshot complete. Total ticks:", merged.length);
							return merged;
						});
						bufferRef.current = [];
						setIsLoading(false);
						break;
					}

					case "subscribed":
						if (DEBUG) console.log("[OddsHistory] Subscribed to", data.market_keys?.length, "markets");
						break;

					case "error":
						if (DEBUG) console.error("[OddsHistory] Server error:", data.message);
						setError(data.message);
						setIsLoading(false);
						break;
				}
			} catch (err) {
				if (DEBUG) console.error("[OddsHistory] Parse error:", err);
			}
		};

		ws.onerror = (error) => {
			if (DEBUG) console.error("[OddsHistory] WebSocket error:", error);
			setError("Connection error");
			setIsLoading(false);
		};

		ws.onclose = (event) => {
			if (DEBUG) console.log("[OddsHistory] Closed:", event.code, event.reason);
			wsRef.current = null;
		};

		return () => {
			if (ws.readyState === WebSocket.OPEN) {
				ws.send(
					JSON.stringify({
						action: "unsubscribe",
						market_keys: [marketKey],
					}),
				);
			}
			ws.close();
			wsRef.current = null;
		};
	}, [marketKey, side, enabled, reconnectKey]);

	// Derive available books from ticks
	const availableBooks = useMemo(() => {
		const books = new Set<string>();
		for (const tick of ticks) {
			books.add(tick.book);
		}
		// Sort with "fair" first, then alphabetically
		return [...books].sort((a, b) => {
			if (a === "fair") return -1;
			if (b === "fair") return 1;
			return a.localeCompare(b);
		});
	}, [ticks]);

	// Build chart data grouped by book
	const chartData = useMemo(() => {
		const byBook = new Map<string, ChartDataPoint[]>();

		for (const tick of ticks) {
			if (!byBook.has(tick.book)) {
				byBook.set(tick.book, []);
			}
			byBook.get(tick.book)!.push({
				x: tick.ts * 1000, // Convert to ms for JS Date
				y: tick.odds,
				book: tick.book,
			});
		}

		return byBook;
	}, [ticks]);

	// Dynamic book color assignments — palette rotates for any book
	const bookColors = useMemo(() => {
		const colors = new Map<string, string>();
		let paletteIdx = 0;
		for (const book of availableBooks) {
			if (book === "fair" || book === "__fair__") {
				colors.set(book, FAIR_COLOR);
			} else {
				colors.set(book, BOOK_PALETTE[paletteIdx % BOOK_PALETTE.length]);
				paletteIdx++;
			}
		}
		return colors;
	}, [availableBooks]);

	return {
		ticks,
		isLoading,
		error,
		availableBooks,
		chartData,
		bookColors,
		reconnect,
	};
}
