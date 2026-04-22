import { useEffect, useRef, useState } from "react";

interface UseWebSocketFeedOptions<TMessage> {
	url: string;
	subscribeMessage: Record<string, unknown>;
	isSnapshot: (message: TMessage) => boolean;
	onMessage: (message: TMessage) => void;
	enabled: boolean;
	snapshotTimeoutMs?: number;
}

interface UseWebSocketFeedResult {
	isConnected: boolean;
	isLoading: boolean;
	error: Error | null;
	reconnect: () => void;
}

export function useWebSocketFeed<TMessage>(options: UseWebSocketFeedOptions<TMessage>): UseWebSocketFeedResult {
	const { url, subscribeMessage, isSnapshot, onMessage, enabled, snapshotTimeoutMs = 10000 } = options;

	const [isConnected, setIsConnected] = useState(false);
	const [isLoading, setIsLoading] = useState(true);
	const [error, setError] = useState<Error | null>(null);
	const wsRef = useRef<WebSocket | null>(null);
	const snapshotTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

	useEffect(() => {
		if (!enabled) {
			setIsConnected(false);
			setIsLoading(false);
			return;
		}

		let shouldReconnect = true;
		let reconnectTimeout: ReturnType<typeof setTimeout>;
		let reconnectAttempts = 0;
		const MAX_RECONNECT_DELAY = 30000;

		const clearSnapshotTimeout = () => {
			if (snapshotTimeoutRef.current) {
				clearTimeout(snapshotTimeoutRef.current);
				snapshotTimeoutRef.current = null;
			}
		};

		const scheduleSnapshotTimeout = (ws: WebSocket) => {
			clearSnapshotTimeout();
			snapshotTimeoutRef.current = setTimeout(() => {
				setError(new Error("Snapshot timed out"));
				setIsLoading(false);
				ws.close();
			}, snapshotTimeoutMs);
		};

		const handleMessage = (event: MessageEvent) => {
			try {
				const msg = JSON.parse(event.data) as TMessage;
				onMessage(msg);
				if (isSnapshot(msg)) {
					setIsLoading(false);
					clearSnapshotTimeout();
				}
			} catch {
				setError(new Error("Invalid data from server"));
				setIsLoading(false);
			}
		};

		const handleOpen = (ws: WebSocket) => {
			setIsConnected(true);
			reconnectAttempts = 0;
			ws.send(JSON.stringify(subscribeMessage));
			scheduleSnapshotTimeout(ws);
		};

		const handleClose = () => {
			setIsConnected(false);
			setIsLoading(false);
			clearSnapshotTimeout();
			if (!shouldReconnect) return;

			reconnectAttempts++;
			const delay = Math.min(1000 * Math.pow(2, reconnectAttempts), MAX_RECONNECT_DELAY);
			reconnectTimeout = setTimeout(connect, delay);
		};

		const handleError = (ws: WebSocket) => {
			setError(new Error("WebSocket connection error"));
			setIsLoading(false);
			ws.close();
		};

		const connect = () => {
			let ws: WebSocket;
			try {
				ws = new WebSocket(url);
			} catch (err) {
				setError(err instanceof Error ? err : new Error("Connection failed"));
				setIsLoading(false);
				return;
			}

			wsRef.current = ws;
			setError(null);
			setIsLoading(true);

			ws.onopen = () => handleOpen(ws);
			ws.onmessage = handleMessage;
			ws.onclose = handleClose;
			ws.onerror = () => handleError(ws);
		};

		connect();

		return () => {
			shouldReconnect = false;
			clearTimeout(reconnectTimeout);
			clearSnapshotTimeout();
			if (wsRef.current) {
				wsRef.current.close();
				wsRef.current = null;
			}
		};
	}, [enabled, url, subscribeMessage, isSnapshot, onMessage, snapshotTimeoutMs]);

	const reconnect = () => {
		if (wsRef.current) {
			wsRef.current.close();
		}
	};

	return { isConnected, isLoading, error, reconnect };
}
