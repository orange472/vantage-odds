// This file is auto-generated from shared/market_data.json.
// Do not edit by hand.

export interface SportConfig {
	key: string;
	label: string;
	icon: string;
}

// Sport display configuration with icons for UI
export const SPORTS_CONFIG: SportConfig[] = [
	{ key: "NFL", label: "NFL", icon: "football" },
	{ key: "NBA", label: "NBA", icon: "basketball" },
	{ key: "NHL", label: "NHL", icon: "snow" },
	{ key: "NCAAF", label: "NCAAF", icon: "football-outline" },
	{ key: "NCAAB", label: "NCAAB", icon: "basketball-outline" },
	{ key: "MLB", label: "MLB", icon: "baseball" },
];

// Sports with AI analysis support
export const AI_SUPPORTED_SPORTS: string[] = ["NFL", "NBA"];

// Sort options for market feeds
export const SORT_OPTIONS = [
	{ key: "ev_desc", label: "Highest EV" },
	{ key: "kelly_desc", label: "Highest Kelly" },
	{ key: "time_asc", label: "Soonest" },
];
