import { MainMarket } from "@/types/betting";
import { BOOK_LABELS } from "@/types/market_enums";

export const GAME_LINES: MainMarket[] = [
	MainMarket.MONEYLINE,
	MainMarket.SPREAD,
	MainMarket.TOTAL,
	MainMarket.TEAM_TOTAL,
];

export const SPORT_ORDER = ["NFL", "NBA", "NHL", "MLB", "NCAAF", "NCAAB"] as const;

export const ALL_BOOKS = Object.keys(BOOK_LABELS).sort();

export const EV_PRESETS: { label: string; value: number | null }[] = [
	{ label: "Any", value: null },
	{ label: "0%", value: 0 },
	{ label: "0.5%", value: 0.005 },
	{ label: "1%", value: 0.01 },
	{ label: "2%", value: 0.02 },
	{ label: "3%", value: 0.03 },
	{ label: "5%", value: 0.05 },
	{ label: "10%", value: 0.1 },
];

export const FRESHNESS_PRESETS: {
	label: string;
	value: number | null;
}[] = [
	{ label: "15s", value: 15 },
	{ label: "30s", value: 30 },
	{ label: "1m", value: 60 },
	{ label: "5m", value: 300 },
	{ label: "15m", value: 900 },
	{ label: "30m", value: 1800 },
	{ label: "1h", value: 3600 },
	{ label: "Any", value: null },
];
