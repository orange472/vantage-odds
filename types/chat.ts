export type MessageKey = string;

export type MessageErrorCode = "timeout" | "network" | "api_error";

export interface ChatMessage {
	id: MessageKey;
	role: "user" | "model";
	text: string;
	created_at?: string;
	status?: "sending" | "sent" | "error" | "loading" | "canceled";
	isError?: boolean;
	errorMessage?: string;
	errorCode?: MessageErrorCode;
	retryCount?: number;
	persistenceError?: boolean;
}
