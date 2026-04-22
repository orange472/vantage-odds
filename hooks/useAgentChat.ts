import { supabase } from "@/lib/supabase";
import { analyzeBetAgent } from "@/services/api";
import { useAuthStore } from "@/stores/authStore";
import { useChatStore } from "@/stores/chatStore";
import { ChatMessage, MessageErrorCode } from "@/types/chat";
import { useCallback, useEffect, useMemo, useRef } from "react";
import { useShallow } from "zustand/react/shallow";

// ── Constants ─────────────────────────────────────────────
const FETCH_TIMEOUT_MS = 65_000;
const MAX_RETRIES = 3;
const MAX_BACKOFF_MS = 10_000;

/**
 * Generates a unique client-side ID (UUID v4 style).
 * Used for optimistic UI updates before server confirmation.
 */
export const generateId = (): string => {
	if (typeof crypto !== "undefined" && crypto.randomUUID) {
		return crypto.randomUUID();
	}
	return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, function (c) {
		const r = (Math.random() * 16) | 0;
		const v = c === "x" ? r : (r & 0x3) | 0x8;
		return v.toString(16);
	});
};

/**
 * Composes multiple AbortSignals into one.
 * Polyfill for AbortSignal.any() which isn't available in Hermes.
 */
const composeAbortSignals = (
	...signals: AbortSignal[]
): {
	signal: AbortSignal;
	cleanup: () => void;
} => {
	const controller = new AbortController();

	// If any input signal is already aborted, abort immediately
	for (const sig of signals) {
		if (sig.aborted) {
			controller.abort(sig.reason);
			return { signal: controller.signal, cleanup: () => {} };
		}
	}

	const onAbort = () => controller.abort();
	for (const sig of signals) {
		sig.addEventListener("abort", onAbort, { once: true });
	}

	const cleanup = () => {
		for (const sig of signals) {
			sig.removeEventListener("abort", onAbort);
		}
	};

	return { signal: controller.signal, cleanup };
};

/**
 * Wraps a fetch-based call with a timeout.
 * Composes the user's abort signal with a timeout signal.
 */
const fetchWithTimeout = <T>(
	fn: (signal: AbortSignal) => Promise<T>,
	userSignal: AbortSignal,
	timeoutMs: number = FETCH_TIMEOUT_MS,
): Promise<T> => {
	const timeoutController = new AbortController();
	const timer = setTimeout(() => timeoutController.abort(new Error("timeout")), timeoutMs);

	const { signal: composedSignal, cleanup } = composeAbortSignals(userSignal, timeoutController.signal);

	return fn(composedSignal).finally(() => {
		clearTimeout(timer);
		cleanup();
	});
};

/**
 * Classifies an error into a user-friendly code.
 */
const classifyError = (
	error: any,
): {
	errorCode: MessageErrorCode;
	errorMessage: string;
} => {
	if (error?.message === "timeout") {
		return {
			errorCode: "timeout",
			errorMessage: "Request timed out. Try a simpler question.",
		};
	}
	if (error?.name === "TypeError" || error?.message?.includes("network")) {
		return {
			errorCode: "network",
			errorMessage: "Network error. Check your connection.",
		};
	}
	return {
		errorCode: "api_error",
		errorMessage: error?.message || "Something went wrong.",
	};
};

/**
 * Return interface for the useAgentChat hook.
 */
export interface UseAgentChatReturn {
	/** List of chat messages for the current bet. */
	messages: ChatMessage[];
	/** Whether the agent is currently processing a request. */
	isLoading: boolean;
	/** Sends a new message to the agent. */
	sendMessage: (text: string) => Promise<void>;
	/** Retries a failed message with exponential backoff. */
	retryMessage: (messageId: string) => Promise<void>;
	/** Regenerates the last agent response based on context. */
	regenerateResponse: () => Promise<void>;
	/** Clears the local chat history for this bet. */
	clearChat: () => void;
	/** Deletes a message (and its response if applicable) locally. */
	removeMessage: (messageId: string) => void;
	/** Cancels the in-flight request. */
	cancelRequest: () => void;
}

/**
 * Hook to manage Agent Chat interactions for a specific Bet.
 * Handles optimistic updates, atomic persistence via backend,
 * and connection management.
 */
export const useAgentChat = (betId: string, betContext?: any): UseAgentChatReturn => {
	// ── Stable store selectors (useShallow) ─────────────────
	const {
		chats,
		isLoadingMap,
		setLoading,
		updateMessage,
		mergeMessages,
		setMessageLoading,
		removeMessage: storeRemoveMessage,
		clearChat: storeClearChat,
	} = useChatStore(
		useShallow((s) => ({
			chats: s.chats,
			isLoadingMap: s.isLoading,
			setLoading: s.setLoading,
			updateMessage: s.updateMessage,
			mergeMessages: s.mergeMessages,
			setMessageLoading: s.setMessageLoading,
			removeMessage: s.removeMessage,
			clearChat: s.clearChat,
		})),
	);

	const { session } = useAuthStore();
	const userId = session?.user?.id;

	// ── Request management (single ref, not Map) ────────────
	const abortControllerRef = useRef<AbortController | null>(null);

	/** Prevents duplicate history fetching for the same bet. */
	const hasLoadedHistory = useRef<Set<string>>(new Set());

	// ── Derived State ───────────────────────────────────────
	const messages = chats[betId] || [];
	const isLoading = isLoadingMap[betId] || false;

	// Memoize context to detect changes stably
	const chatContext = useMemo(() => {
		if (!betId || !betContext || !userId) return null;
		return { betId, betContext, userId };
	}, [betId, betContext, userId]);

	// ── History loading (NO mergeMessages in deps) ──────────
	useEffect(() => {
		if (!chatContext) return;
		const { betId: bId, userId: uId } = chatContext;

		if (hasLoadedHistory.current.has(bId)) return;
		hasLoadedHistory.current.add(bId);

		const fetchHistory = async () => {
			const { data, error } = await supabase
				.from("chat_messages")
				.select("*")
				.eq("bet_id", bId)
				.eq("user_id", uId)
				.order("created_at", { ascending: true });

			if (data && !error) {
				const formatted: ChatMessage[] = data.map((row: any) => ({
					id: row.id,
					role: row.role as "user" | "model",
					text: row.content,
					created_at: row.created_at,
					status: "sent" as const,
					isError: row.is_error || false,
				}));
				// Read mergeMessages imperatively to avoid dep
				useChatStore.getState().mergeMessages(bId, formatted);
			}
		};

		fetchHistory();
	}, [chatContext]);
	// NOTE: mergeMessages intentionally excluded — called
	// imperatively via getState() to avoid infinite loop

	// ── Cleanup on unmount ──────────────────────────────────
	useEffect(() => {
		return () => {
			abortControllerRef.current?.abort();
			abortControllerRef.current = null;
		};
	}, []);

	// ── Core: performAgentLoop ──────────────────────────────
	const performAgentLoop = useCallback(
		async ({
			userText,
			userMessageId,
			agentMessageId,
			historySnapshot,
			contextSnapshot,
			signal,
		}: {
			userText: string;
			userMessageId: string;
			agentMessageId: string;
			historySnapshot: ChatMessage[];
			contextSnapshot: { betId: string; userId: string; betContext: any };
			signal: AbortSignal;
		}) => {
			const { betId: currentBetId, betContext: currentContext } = contextSnapshot;

			try {
				// Pre-flight check
				if (signal.aborted) return;

				// Prepare payload
				const history = historySnapshot.map((m) => ({
					role: m.role,
					parts: [m.text],
				}));

				// Call agent with timeout
				const response = await fetchWithTimeout(
					(composedSignal) =>
						analyzeBetAgent(
							{
								message: userText,
								bet_id: currentBetId,
								user_message_id: userMessageId,
								bet_context: currentContext,
								history,
							},
							composedSignal,
						),
					signal,
					FETCH_TIMEOUT_MS,
				);

				if (response.error) {
					throw new Error(response.error);
				}

				// Post-await cancellation check
				if (signal.aborted) return;

				// Success
				const replyText = response.analysis || "I could not generate a response. Please try again.";
				const finalAgentId = response.agent_message_id || agentMessageId;
				const persistenceError = response.persistence_error || false;

				updateMessage(currentBetId, userMessageId, {
					status: "sent",
					isError: false,
					persistenceError,
				});

				// Swap placeholder if backend assigned a different ID
				if (finalAgentId !== agentMessageId) {
					storeRemoveMessage(currentBetId, agentMessageId);
				}

				mergeMessages(currentBetId, [
					{
						id: finalAgentId,
						role: "model",
						text: replyText,
						created_at: new Date().toISOString(),
						status: "sent",
						isError: false,
						persistenceError,
					},
				]);
			} catch (error: any) {
				// Handle abort/cancel
				if (error?.name === "AbortError" || signal.aborted) {
					updateMessage(currentBetId, agentMessageId, {
						status: "canceled",
						text: "Request canceled",
					});
					return;
				}

				if (__DEV__) {
					console.warn("[useAgentChat] Loop failed:", error);
				}

				// Classify and store error details
				const { errorCode, errorMessage } = classifyError(error);
				const msg = useChatStore.getState().chats[currentBetId]?.find((m) => m.id === userMessageId);

				updateMessage(currentBetId, userMessageId, {
					status: "error",
					isError: true,
					errorMessage,
					errorCode,
					retryCount: msg?.retryCount || 0,
				});

				// Remove the "Thinking..." placeholder
				storeRemoveMessage(currentBetId, agentMessageId);
			} finally {
				// CRITICAL: Always clear loading, even after abort
				setLoading(currentBetId, false);
				setMessageLoading(currentBetId, userMessageId, false);
			}
		},
		[updateMessage, mergeMessages, storeRemoveMessage, setLoading, setMessageLoading],
	);

	// ── Core: startRequest ──────────────────────────────────
	const startRequest = useCallback(
		(userText: string, userMessageId: string, existingAgentId?: string) => {
			if (!chatContext) return;
			const { betId: bId } = chatContext;

			// Cancel any previous in-flight request
			abortControllerRef.current?.abort();
			const controller = new AbortController();
			abortControllerRef.current = controller;

			setLoading(bId, true);
			setMessageLoading(bId, userMessageId, true);

			// Snapshot history (only settled messages)
			const historySnapshot = (chats[bId] || []).filter((m) => m.status === "sent" || !m.status);
			const contextSnapshot = { ...chatContext };

			// Optimistic UI
			const agentMessageId = existingAgentId || generateId();
			const now = new Date().toISOString();

			mergeMessages(bId, [
				{
					id: userMessageId,
					role: "user",
					text: userText,
					created_at: now,
					status: "sending",
				},
				{
					id: agentMessageId,
					role: "model",
					text: "Thinking...",
					created_at: new Date(new Date(now).getTime() + 1).toISOString(),
					status: "loading",
				},
			]);

			// Fire and forget (error handling inside performAgentLoop)
			performAgentLoop({
				userText,
				userMessageId,
				agentMessageId,
				historySnapshot,
				contextSnapshot,
				signal: controller.signal,
			});
		},
		[chatContext, chats, setLoading, setMessageLoading, mergeMessages, performAgentLoop],
	);

	// ── Public: sendMessage ─────────────────────────────────
	const sendMessage = useCallback(
		async (text: string) => {
			if (!chatContext) return;
			startRequest(text, generateId());
		},
		[chatContext, startRequest],
	);

	// ── Public: retryMessage (with exponential backoff) ─────
	const retryMessage = useCallback(
		async (failedMessageId: string) => {
			if (!chatContext) return;
			const currentMessages = useChatStore.getState().chats[betId] || [];
			const targetMsg = currentMessages.find((m) => m.id === failedMessageId);
			if (!targetMsg) return;

			let userMsgToRetry = targetMsg;

			// If retrying an agent error, find the preceding user message
			if (targetMsg.role === "model") {
				const msgIndex = currentMessages.findIndex((m) => m.id === failedMessageId);
				const prevUserMsg = currentMessages
					.slice(0, msgIndex)
					.reverse()
					.find((m) => m.role === "user");

				if (!prevUserMsg) return;
				userMsgToRetry = prevUserMsg;

				// Clean up the failed error bubble
				storeRemoveMessage(betId, failedMessageId);
			}

			// Enforce max retries
			const retryCount = (userMsgToRetry.retryCount || 0) + 1;
			if (retryCount > MAX_RETRIES) return;

			// Update retry count on the message
			updateMessage(betId, userMsgToRetry.id, { retryCount });

			// Exponential backoff
			const delay = Math.min(1000 * Math.pow(2, retryCount - 1), MAX_BACKOFF_MS);
			await new Promise((r) => setTimeout(r, delay));

			// Guard: message may have been deleted during backoff
			const postBackoff = useChatStore.getState().chats[betId] || [];
			if (!postBackoff.find((m) => m.id === userMsgToRetry.id)) return;

			// Determine if this is the latest message pair
			const latestMessages = useChatStore.getState().chats[betId] || [];
			const isLast =
				latestMessages.length === 0 ||
				latestMessages[latestMessages.length - 1].id === userMsgToRetry.id ||
				(targetMsg.role === "model" && latestMessages[latestMessages.length - 1].id === failedMessageId);

			if (isLast) {
				startRequest(userMsgToRetry.text, userMsgToRetry.id);
			} else {
				storeRemoveMessage(betId, userMsgToRetry.id);
				startRequest(userMsgToRetry.text, generateId());
			}
		},
		[chatContext, betId, storeRemoveMessage, updateMessage, startRequest],
	);

	// ── Public: regenerateResponse ──────────────────────────
	const regenerateResponse = useCallback(async () => {
		if (!chatContext) return;
		const currentMessages = useChatStore.getState().chats[betId] || [];
		const lastUserMsg = [...currentMessages].reverse().find((m) => m.role === "user" && !m.isError);
		if (!lastUserMsg) return;

		startRequest(lastUserMsg.text, lastUserMsg.id);
	}, [chatContext, betId, startRequest]);

	// ── Public: removeMessage ───────────────────────────────
	const removeMessage = useCallback(
		(messageId: string) => {
			const currentMessages = useChatStore.getState().chats[betId] || [];
			const msgIndex = currentMessages.findIndex((m) => m.id === messageId);
			if (msgIndex === -1) return;

			const msg = currentMessages[msgIndex];

			// Cascade delete: User -> following Agent response
			if (msg.role === "user") {
				const nextMsg = currentMessages[msgIndex + 1];
				if (nextMsg && nextMsg.role === "model") {
					storeRemoveMessage(betId, nextMsg.id);
				}
			}

			storeRemoveMessage(betId, messageId);
		},
		[betId, storeRemoveMessage],
	);

	// ── Public: clearChat ───────────────────────────────────
	const clearChat = useCallback(() => {
		abortControllerRef.current?.abort();
		abortControllerRef.current = null;
		hasLoadedHistory.current.delete(betId);
		storeClearChat(betId);
	}, [betId, storeClearChat]);

	// ── Public: cancelRequest ───────────────────────────────
	const cancelRequest = useCallback(() => {
		abortControllerRef.current?.abort();
		abortControllerRef.current = null;
	}, []);

	return {
		messages,
		isLoading,
		sendMessage,
		retryMessage,
		regenerateResponse,
		clearChat,
		removeMessage,
		cancelRequest,
	};
};
