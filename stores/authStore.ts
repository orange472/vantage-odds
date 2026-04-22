import { Session, User } from "@supabase/supabase-js";
import { create } from "zustand";

import { supabase } from "@/lib/supabase";

export type UserTier = "standard" | "gold" | "diamond";

export function tierHasFeature(tier: UserTier | undefined, feature: "live" | "arbitrage" | "ai"): boolean {
	if (!tier) return false;
	switch (feature) {
		case "live":
		case "arbitrage":
			return tier === "gold" || tier === "diamond";
		case "ai":
			return tier === "diamond";
	}
}

export interface Profile {
	id: string;
	email: string;
	username: string | null;
	tier: UserTier;
	email_bets: boolean;
	preferences: Record<string, any>;
}

interface AuthState {
	session: Session | null;
	user: User | null;
	profile: Profile | null;
	isLoading: boolean;
	initialized: boolean;

	// Actions
	initialize: () => Promise<() => void>; // Returns cleanup function
	signOut: () => Promise<void>;
	refreshProfile: () => Promise<void>;
	setPreferences: (prefs: Partial<Record<string, any>>) => Promise<void>;
}

export const useAuthStore = create<AuthState>((set, get) => ({
	session: null,
	user: null,
	profile: null,
	isLoading: true,
	initialized: false,

	initialize: async () => {
		if (get().initialized) return () => {};

		set({ isLoading: true });

		// 1. Get initial session
		const {
			data: { session },
		} = await supabase.auth.getSession();

		// Helper to fetch profile
		const fetchProfile = async (userId: string) => {
			try {
				const { data, error } = await supabase.from("profiles").select("*").eq("id", userId).single();

				if (!error && data) {
					set({ profile: data as Profile });
				}
			} catch (e) {
				console.error("Error fetching profile:", e);
			}
		};

		if (session?.user) {
			set({ session, user: session.user });
			await fetchProfile(session.user.id);
		} else {
			set({ session: null, user: null, profile: null });
		}
		set({ isLoading: false, initialized: true });

		// 2. Listen for changes
		const {
			data: { subscription },
		} = supabase.auth.onAuthStateChange(async (_event, newSession) => {
			const currentUser = get().user;
			const newUser = newSession?.user;

			set({ session: newSession, user: newUser ?? null });

			if (newUser && newUser.id !== currentUser?.id) {
				set({ isLoading: true });
				try {
					await fetchProfile(newUser.id);
				} finally {
					set({ isLoading: false });
				}
			} else if (!newUser) {
				set({ profile: null });
			}
		});

		return () => {
			subscription.unsubscribe();
		};
	},

	signOut: async () => {
		await supabase.auth.signOut();
		set({ session: null, user: null, profile: null });
	},

	refreshProfile: async () => {
		const { user } = get();
		if (!user) return;

		try {
			const { data, error } = await supabase.from("profiles").select("*").eq("id", user.id).single();

			if (!error && data) {
				set({ profile: data as Profile });
			}
		} catch (e) {
			console.error("Error refreshing profile:", e);
		}
	},

	setPreferences: async (prefs) => {
		const { user, profile } = get();
		if (!user || !profile) return;

		const updatedPreferences = {
			...profile.preferences,
			...prefs,
		};

		// Optimistic update — reflect change instantly in UI
		const prevProfile = profile;
		set({
			profile: {
				...profile,
				preferences: updatedPreferences,
			},
		});

		try {
			const { error } = await supabase
				.from("profiles")
				.update({ preferences: updatedPreferences })
				.eq("id", user.id);

			if (error) {
				// Revert on failure
				set({ profile: prevProfile });
			}
		} catch (e) {
			set({ profile: prevProfile });
			if (__DEV__) console.error("Error updating preferences:", e);
		}
	},
}));
