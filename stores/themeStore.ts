import { create } from "zustand";

interface ThemeState {
	theme: "system";
}

export const useThemeStore = create<ThemeState>()(() => ({
	theme: "system",
}));
