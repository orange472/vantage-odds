import { API_URL } from "@/constants/config";
import { supabase } from "@/lib/supabase";

interface RequestOptions extends RequestInit {
    headers?: Record<string, string>;
}

class ApiError extends Error {
    status: number;

    constructor(message: string, status: number) {
        super(message);
        this.status = status;
        this.name = "ApiError";
    }
}

/**
 * Helper to get the current access token.
 * It does NOT automatically refresh here; Supabase client handles auto-refresh
 * internally when we call getSession(). If the session is expired, getSession()
 * might return null or a valid refreshed token if autoRefreshToken is on.
 */
async function getAccessToken(): Promise<string | undefined> {
    const {
        data: { session },
    } = await supabase.auth.getSession();
    return session?.access_token;
}

/**
 * Centralized fetch wrapper that handles auth headers and token refreshing.
 */
const fetchWrapper = async (
    endpoint: string,
    options: RequestOptions = {}
) => {
    // 1. Get Token
    let token = await getAccessToken();

    // 2. Prepare Headers
    const headers: Record<string, string> = {
        "Content-Type": "application/json",
        ...options.headers,
    };

    if (token) {
        headers["Authorization"] = `Bearer ${token}`;
    }

    // 3. Perform Request
    const url = `${API_URL}${endpoint}`;
    let response = await fetch(url, { ...options, headers });

    // 4. Handle 401 (Unauthorized) -> Try Refresh
    if (response.status === 401) {
        const {
            data: { session },
            error,
        } = await supabase.auth.refreshSession();

        if (session && !error) {
            token = session.access_token;
            headers["Authorization"] = `Bearer ${token}`;
            response = await fetch(url, { ...options, headers });
        } else {
            console.warn("Token refresh failed on 401");
        }
    }

    // 5. Handle Errors
    if (!response.ok) {
        let errorMessage = "An unexpected error occurred";
        try {
            const errorData = await response.json();
            errorMessage = errorData.error || errorData.message || errorMessage;
        } catch (e) {
            errorMessage = (await response.text()) || errorMessage;
        }
        throw new ApiError(errorMessage, response.status);
    }

    return response;
};

export const apiClient = {
    get: (endpoint: string, options: RequestOptions = {}) => 
        fetchWrapper(endpoint, { ...options, method: 'GET' }),
    
    post: async <T>(endpoint: string, body: any, options: RequestOptions = {}): Promise<T> => {
        const response = await fetchWrapper(endpoint, {
             ...options, 
             method: 'POST', 
             body: JSON.stringify(body) 
        });
        return response.json();
    },

    put: async <T>(endpoint: string, body: any, options: RequestOptions = {}): Promise<T> => {
        const response = await fetchWrapper(endpoint, {
             ...options, 
             method: 'PUT', 
             body: JSON.stringify(body) 
        });
        return response.json();
    },

    delete: (endpoint: string, options: RequestOptions = {}) => 
        fetchWrapper(endpoint, { ...options, method: 'DELETE' }),
};

// --- Agent API ---

export interface AgentRequestPayload {
    message: string;
    bet_id: string;
    user_message_id?: string;
    bet_context?: {
        event_title: string;
        market_key: string;
        selection: string;
        best_odds: number;
        fair_odds: number;
        best_book: string;
        sport: string;
    };
    history?: { role: string; parts: string[] }[];
}

export interface AgentResponse {
    analysis?: string;
    error?: string;
    user_message_id?: string;
    agent_message_id?: string;
    persistence_error?: boolean;
}

/**
 * Sends a message to the AI Analyst agent.
 * @param payload - The chat context and message.
 * @param signal - Optional AbortSignal for cancellation.
 */
export const analyzeBetAgent = async (
    payload: AgentRequestPayload,
    signal?: AbortSignal
): Promise<AgentResponse> => {
    return apiClient.post<AgentResponse>("/analyze/agent", payload, { signal });
};
