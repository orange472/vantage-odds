import { useAuthStore } from "@/stores/authStore";

// ── Display preference types ─────────────────────────────────

export type FeedLayout = "compact" | "cards";

export interface DisplayPreferences {
	feedLayout: FeedLayout;
}

const DEFAULTS: DisplayPreferences = {
	feedLayout: "compact",
};

// ── Hook ─────────────────────────────────────────────────────

/**
 * Reads display-related preferences from the auth store.
 * Extensible for future settings like font size and contrast.
 */
export function useDisplayPreferences(): DisplayPreferences {
	return useAuthStore((s) => {
		const p = s.profile?.preferences;
		return {
			feedLayout: (p?.feedLayout as FeedLayout) ?? DEFAULTS.feedLayout,
		};
	});
}

/** Convenience shortcut for the most common use case. */
export function useFeedLayout(): FeedLayout {
	return useAuthStore((s) => (s.profile?.preferences?.feedLayout as FeedLayout) ?? DEFAULTS.feedLayout);
}
