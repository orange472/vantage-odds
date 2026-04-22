/**
 * Types for the /ws/history WebSocket endpoint.
 *
 * Source of truth: backend/infra/history_socket.py
 */

// ---------------------------------------------------------------------------
// Tick data
// ---------------------------------------------------------------------------

/**
 * A single odds tick from the history stream.
 * Received in both live ticks and snapshot batches.
 */
export interface HistoryTick {
	market_key: string;
	ts: number; // Unix timestamp (seconds with decimals)
	book: string; // Sportsbook key or "fair" for fair odds
	side: number; // 0 or 1 (which outcome side)
	odds: number; // American odds (e.g., +150, -110)
}

// ---------------------------------------------------------------------------
// Client → Server messages
// ---------------------------------------------------------------------------

export interface HistorySubscribeAction {
	action: "subscribe";
	market_keys: string[];
}

export interface HistoryUnsubscribeAction {
	action: "unsubscribe";
	market_keys: string[];
}

export interface HistorySnapshotAction {
	action: "snapshot";
	market_keys: string[];
	from_ts?: number; // Default: now - lookback window
	to_ts?: number; // Default: now
}

export type HistoryClientMessage = HistorySubscribeAction | HistoryUnsubscribeAction | HistorySnapshotAction;

// ---------------------------------------------------------------------------
// Server → Client messages
// ---------------------------------------------------------------------------

export interface HistoryTickMessage {
	type: "tick";
	market_key: string;
	ts: number;
	book: string;
	side: number;
	odds: number;
}

export interface HistorySubscribedMessage {
	type: "subscribed";
	market_keys: string[];
	total: number;
	max: number;
}

export interface HistoryUnsubscribedMessage {
	type: "unsubscribed";
	market_keys: string[];
	total: number;
}

export interface HistorySnapshotStartMessage {
	type: "snapshot_start";
	sync_ts: number; // Timestamp for merging buffered ticks
}

export interface HistorySnapshotBatchMessage {
	type: "snapshot_batch";
	ticks: HistoryTick[];
	batch_index: number;
}

export interface HistorySnapshotEndMessage {
	type: "snapshot_end";
	total_ticks: number;
	batches: number;
}

export interface HistoryErrorMessage {
	type: "error";
	code: string;
	message: string;
}

export type HistoryServerMessage =
	| HistoryTickMessage
	| HistorySubscribedMessage
	| HistoryUnsubscribedMessage
	| HistorySnapshotStartMessage
	| HistorySnapshotBatchMessage
	| HistorySnapshotEndMessage
	| HistoryErrorMessage;

// ---------------------------------------------------------------------------
// Chart data structures
// ---------------------------------------------------------------------------

/** Processed tick for charting (normalized for Victory Native). */
export interface ChartDataPoint {
	x: number; // Timestamp (ms for JS Date compatibility)
	y: number; // Odds value
	book: string;
}

/** Book metadata for filtering UI. */
export interface BookInfo {
	key: string;
	label: string;
	color: string;
	enabled: boolean;
}
