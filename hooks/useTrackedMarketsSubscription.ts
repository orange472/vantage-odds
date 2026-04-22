import { useEffect, useRef, useCallback } from "react";
import { useShallow } from "zustand/react/shallow";
import { useTrackedMarketsStore } from "@/stores/trackedMarketsStore";
import { useLiveTicksStore } from "@/stores/liveTicksStore";

const TAG = "[TrackedWS]";
const API_URL = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8000";

function buildHistoryWebSocketUrl(apiUrl: string): string {
	const protocol = apiUrl.startsWith("https") ? "wss" : "ws";
	const host = apiUrl.replace(/^https?:\/\//, "");
	return `${protocol}://${host}/ws/history`;
}

interface TickMessage {
	type: "tick";
	market_key: string;
	ts: number;
	book: string;
	side: number;
	odds: number;
}

/**
 * Persistent subscription to /ws/history for all tracked markets.
 * Mounted at app root — subscribes on track, unsubscribes on untrack.
 * Connection status is tracked in liveTicksStore for UI feedback.
 */
export function useTrackedMarketsSubscription() {
	// Shallow-compare market keys: only re-renders when keys are added/removed,
	// NOT when last_tick_at updates (which would cause infinite reconnect loop)
	const trackedMarketKeys = useTrackedMarketsStore(
		useShallow((s) => Object.values(s.markets).map((m) => m.market_key)),
	);
	const getMarketKeyToBetId = useTrackedMarketsStore((s) => s.getMarketKeyToBetId);
	const updateLastTickAt = useTrackedMarketsStore((s) => s.updateLastTickAt);
	const updateTick = useLiveTicksStore((s) => s.updateTick);
	const setConnectionStatus = useLiveTicksStore((s) => s.setConnectionStatus);
	const reconnectTrigger = useLiveTicksStore((s) => s.reconnectTrigger);

	const wsRef = useRef<WebSocket | null>(null);
	const subscribedKeysRef = useRef<Set<string>>(new Set());
	const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
	const reconnectAttemptsRef = useRef(0);
	const msgCountRef = useRef(0);

	const handleMessage = useCallback(
		(event: MessageEvent) => {
			try {
				const data = JSON.parse(event.data);
				msgCountRef.current++;

				// Log every message type, but only first 5 ticks to avoid spam
				if (data.type === "tick") {
					if (msgCountRef.current <= 5) {
						console.log(
							TAG,
							`tick #${msgCountRef.current}:`,
							data.market_key,
							data.book,
							`odds=${data.odds}`,
							`side=${data.side}`,
						);
					} else if (msgCountRef.current % 100 === 0) {
						console.log(TAG, `${msgCountRef.current} ticks received so far`);
					}

					const sideKey = `${data.market_key}:${data.side}`;
					const book = data.book === "__fair__" ? "fair" : data.book;
					updateTick(sideKey, book, data.odds, data.ts);

					const betId = getMarketKeyToBetId().get(data.market_key);
					if (betId) {
						updateLastTickAt(betId, Date.now());
					}
				} else {
					// Log ALL non-tick messages (subscribed, snapshot_start, error, etc.)
					console.log(TAG, "msg:", JSON.stringify(data));
				}
			} catch (e) {
				console.warn(TAG, "parse error:", e);
			}
		},
		[updateTick, getMarketKeyToBetId, updateLastTickAt],
	);

	const connect = useCallback(() => {
		if (trackedMarketKeys.length === 0) {
			console.log(TAG, "No tracked markets, skipping connection");
			setConnectionStatus("disconnected");
			return;
		}

		const url = buildHistoryWebSocketUrl(API_URL);
		console.log(TAG, `Connecting to ${url} (${trackedMarketKeys.length} markets)`);
		setConnectionStatus("connecting");

		const ws = new WebSocket(url);
		wsRef.current = ws;
		msgCountRef.current = 0;

		ws.onopen = () => {
			reconnectAttemptsRef.current = 0;
			setConnectionStatus("connected");

			const keysToSubscribe = trackedMarketKeys.slice(0, 20);
			const msg = {
				action: "subscribe",
				market_keys: keysToSubscribe,
			};
			console.log(TAG, `OPEN — subscribing to ${keysToSubscribe.length} keys:`, keysToSubscribe);
			ws.send(JSON.stringify(msg));
			subscribedKeysRef.current = new Set(keysToSubscribe);
		};

		ws.onmessage = handleMessage;

		ws.onclose = (e) => {
			console.log(
				TAG,
				`CLOSED code=${e.code} reason="${e.reason}" clean=${e.wasClean}`,
				`(received ${msgCountRef.current} msgs)`,
			);
			wsRef.current = null;

			if (trackedMarketKeys.length > 0) {
				reconnectAttemptsRef.current++;
				const delay = Math.min(1000 * Math.pow(2, reconnectAttemptsRef.current), 30000);
				console.log(TAG, `Will reconnect in ${delay}ms (attempt ${reconnectAttemptsRef.current})`);
				setConnectionStatus("error");
				reconnectTimeoutRef.current = setTimeout(connect, delay);
			} else {
				setConnectionStatus("disconnected");
			}
		};

		ws.onerror = () => {
			console.warn(TAG, "ERROR — backend may be offline");
			const store = useLiveTicksStore.getState();
			if (!store.hasShownError) {
				store.markErrorShown();
			}
			setConnectionStatus("error");
			ws.close();
		};
	}, [trackedMarketKeys, reconnectTrigger, handleMessage, setConnectionStatus]);

	// Initial connection and reconnect on tracked markets change or pull-to-refresh
	useEffect(() => {
		console.log(TAG, `Effect fired — ${trackedMarketKeys.length} keys, ws=${wsRef.current?.readyState ?? "null"}`);

		if (reconnectTimeoutRef.current) {
			clearTimeout(reconnectTimeoutRef.current);
			reconnectTimeoutRef.current = null;
		}

		if (trackedMarketKeys.length === 0) {
			if (wsRef.current) {
				console.log(TAG, "No tracked markets, closing WS");
				wsRef.current.close();
				wsRef.current = null;
			}
			subscribedKeysRef.current.clear();
			setConnectionStatus("disconnected");
			return;
		}

		const ws = wsRef.current;

		if (!ws || ws.readyState === WebSocket.CLOSED) {
			console.log(TAG, "No active WS, calling connect()");
			connect();
			return;
		}

		if (ws.readyState === WebSocket.OPEN) {
			const currentKeys = new Set(trackedMarketKeys);

			const toSubscribe = trackedMarketKeys.filter((k) => !subscribedKeysRef.current.has(k));
			const toUnsubscribe = [...subscribedKeysRef.current].filter((k) => !currentKeys.has(k));

			if (toSubscribe.length > 0) {
				console.log(TAG, "Incremental subscribe:", toSubscribe);
				ws.send(
					JSON.stringify({
						action: "subscribe",
						market_keys: toSubscribe,
					}),
				);
				toSubscribe.forEach((k) => subscribedKeysRef.current.add(k));
			}

			if (toUnsubscribe.length > 0) {
				console.log(TAG, "Incremental unsubscribe:", toUnsubscribe);
				ws.send(
					JSON.stringify({
						action: "unsubscribe",
						market_keys: toUnsubscribe,
					}),
				);
				toUnsubscribe.forEach((k) => subscribedKeysRef.current.delete(k));
			}
		}

		return () => {
			console.log(TAG, "Effect cleanup — closing WS");
			if (reconnectTimeoutRef.current) {
				clearTimeout(reconnectTimeoutRef.current);
			}
			if (wsRef.current) {
				wsRef.current.close();
				wsRef.current = null;
			}
		};
	}, [trackedMarketKeys, reconnectTrigger, connect, setConnectionStatus]);
}
