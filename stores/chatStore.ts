import { ChatMessage } from "@/types/chat";
import { create } from "zustand";

interface ChatState {
	// Map of bet_id -> messages
	chats: Record<string, ChatMessage[]>;
	// Map of bet_id -> loading state
	isLoading: Record<string, boolean>;
	// Map of bet_id -> Set of loading message IDs
	loadingMessages: Record<string, Set<string>>;

	// Actions
	setMessages: (betId: string, messages: ChatMessage[]) => void;
	addMessage: (betId: string, message: ChatMessage) => void;
	updateMessage: (betId: string, messageId: string, updates: Partial<ChatMessage>) => void;
	removeMessage: (betId: string, messageId: string) => void;
	setLoading: (betId: string, loading: boolean) => void;
	setMessageLoading: (betId: string, messageId: string, loading: boolean) => void;
	clearChat: (betId: string) => void;
	mergeMessages: (betId: string, messages: ChatMessage[]) => void;
}

export const useChatStore = create<ChatState>((set) => ({
	chats: {},
	isLoading: {},
	loadingMessages: {},

	setMessages: (betId, messages) =>
		set((state) => ({
			chats: { ...state.chats, [betId]: messages },
		})),

	addMessage: (betId, message) =>
		set((state) => ({
			chats: {
				...state.chats,
				[betId]: [...(state.chats[betId] || []), message],
			},
		})),

	updateMessage: (betId: string, messageId: string, updates: Partial<ChatMessage>) =>
		set((state) => ({
			chats: {
				...state.chats,
				[betId]: (state.chats[betId] || []).map((msg) => (msg.id === messageId ? { ...msg, ...updates } : msg)),
			},
		})),

	removeMessage: (betId, messageId) =>
		set((state) => ({
			chats: {
				...state.chats,
				[betId]: (state.chats[betId] || []).filter((msg) => msg.id !== messageId),
			},
		})),

	setLoading: (betId, loading) =>
		set((state) => ({
			isLoading: { ...state.isLoading, [betId]: loading },
		})),

	setMessageLoading: (betId, messageId, loading) =>
		set((state) => {
			const current = new Set(state.loadingMessages[betId] || []);
			if (loading) {
				current.add(messageId);
			} else {
				current.delete(messageId);
			}
			return {
				loadingMessages: { ...state.loadingMessages, [betId]: current },
			};
		}),

	clearChat: (betId) =>
		set((state) => {
			const newChats = { ...state.chats };
			delete newChats[betId];
			const newLoading = { ...state.loadingMessages };
			delete newLoading[betId];
			return { chats: newChats, loadingMessages: newLoading };
		}),

	mergeMessages: (betId, newMessages) =>
		set((state) => {
			const currentMessages = state.chats[betId] || [];
			const messageMap = new Map(currentMessages.map((m) => [m.id, m]));

			// Upsert new messages (DB/Incoming wins)
			newMessages.forEach((msg) => {
				messageMap.set(msg.id, msg);
			});

			// Convert back to array
			const merged = Array.from(messageMap.values());

			// Sort by created_at then id
			merged.sort((a, b) => {
				const timeA = a.created_at ? new Date(a.created_at).getTime() : 0;
				const timeB = b.created_at ? new Date(b.created_at).getTime() : 0;

				if (timeA !== timeB) return timeA - timeB;
				return a.id.localeCompare(b.id);
			});

			return {
				chats: { ...state.chats, [betId]: merged },
			};
		}),
}));
