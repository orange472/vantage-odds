import { useCallback, useEffect, useMemo, useState } from "react";

import { useAuthStore } from "@/stores/authStore";
import { DEFAULT_MARKETS, useFilterStore } from "@/stores/filterStore";
import { MainMarket, PropMarket } from "@/types/betting";

type MarketType = MainMarket | PropMarket;

const KELLY_DEFAULT = 0.5;

function arraysEqual(a: string[], b: string[]): boolean {
	if (a.length !== b.length) return false;
	const sa = [...a].sort();
	const sb = [...b].sort();
	return sa.every((v, i) => v === sb[i]);
}

/**
 * Encapsulates all preferences form state: 8 fields, dirty tracking,
 * save handler, and toggle helpers. Keeps PreferencesScreen a pure layout shell.
 */
export function usePreferencesForm() {
	const { profile, setPreferences } = useAuthStore();

	const [prefMarkets, setPrefMarkets] = useState<MarketType[]>(DEFAULT_MARKETS);
	const [prefBooks, setPrefBooks] = useState<string[]>([]);
	const [prefMinEV, setPrefMinEV] = useState<number | null>(0);
	const [prefFreshness, setPrefFreshness] = useState<number | null>(null);
	const [prefArbFreshness, setPrefArbFreshness] = useState<number | null>(null);
	const [prefArbBooks, setPrefArbBooks] = useState<string[]>([]);
	const [prefRequiredBooks, setPrefRequiredBooks] = useState<string[]>([]);
	const [prefArbRequiredBooks, setPrefArbRequiredBooks] = useState<string[]>([]);
	const [prefBankroll, setPrefBankroll] = useState("");
	const [prefKelly, setPrefKelly] = useState(KELLY_DEFAULT);
	const [saving, setSaving] = useState(false);

	// Hydrate from stored profile preferences
	useEffect(() => {
		if (!profile?.preferences) return;
		const p = profile.preferences;
		setPrefMarkets(p.defaultMarkets ?? DEFAULT_MARKETS);
		setPrefBooks(p.defaultBooks ?? []);
		setPrefMinEV(p.defaultMinEV !== undefined ? p.defaultMinEV : 0);
		setPrefFreshness(p.defaultFreshness ?? null);
		setPrefArbFreshness(p.defaultArbFreshness ?? null);
		setPrefArbBooks(p.defaultArbBooks ?? []);
		setPrefRequiredBooks(p.defaultRequiredBooks ?? []);
		setPrefArbRequiredBooks(p.defaultArbRequiredBooks ?? []);
		setPrefBankroll(p.bankroll ? String(p.bankroll) : "");
		setPrefKelly(p.kellyFraction ?? KELLY_DEFAULT);
	}, [profile?.preferences]);

	const isDirty = useMemo(() => {
		if (!profile?.preferences) return false;
		const p = profile.preferences;
		return (
			!arraysEqual(prefMarkets, p.defaultMarkets ?? DEFAULT_MARKETS) ||
			!arraysEqual(prefBooks, p.defaultBooks ?? []) ||
			prefMinEV !== (p.defaultMinEV !== undefined ? p.defaultMinEV : 0) ||
			prefFreshness !== (p.defaultFreshness ?? null) ||
			prefArbFreshness !== (p.defaultArbFreshness ?? null) ||
			!arraysEqual(prefArbBooks, p.defaultArbBooks ?? []) ||
			!arraysEqual(prefRequiredBooks, p.defaultRequiredBooks ?? []) ||
			!arraysEqual(prefArbRequiredBooks, p.defaultArbRequiredBooks ?? []) ||
			prefBankroll !== (p.bankroll ? String(p.bankroll) : "") ||
			prefKelly !== (p.kellyFraction ?? KELLY_DEFAULT)
		);
	}, [
		profile?.preferences,
		prefMarkets,
		prefBooks,
		prefMinEV,
		prefFreshness,
		prefArbFreshness,
		prefArbBooks,
		prefRequiredBooks,
		prefArbRequiredBooks,
		prefBankroll,
		prefKelly,
	]);

	const handleSave = useCallback(async () => {
		setSaving(true);
		const bankrollNum = parseFloat(prefBankroll);
		await setPreferences({
			bankroll: isNaN(bankrollNum) ? null : bankrollNum,
			kellyFraction: prefKelly,
			defaultMarkets: prefMarkets,
			defaultBooks: prefBooks,
			defaultRequiredBooks: prefRequiredBooks,
			defaultMinEV: prefMinEV,
			defaultFreshness: prefFreshness,
			defaultArbFreshness: prefArbFreshness,
			defaultArbBooks: prefArbBooks,
			defaultArbRequiredBooks: prefArbRequiredBooks,
		});
		useFilterStore.getState().initializeFromPreferences({
			defaultMarkets: prefMarkets,
			defaultBooks: prefBooks,
			defaultRequiredBooks: prefRequiredBooks,
			defaultMinEV: prefMinEV,
			defaultFreshness: prefFreshness,
			defaultArbFreshness: prefArbFreshness,
			defaultArbBooks: prefArbBooks,
			defaultArbRequiredBooks: prefArbRequiredBooks,
		});
		setSaving(false);
	}, [
		prefBankroll,
		prefKelly,
		prefMarkets,
		prefBooks,
		prefRequiredBooks,
		prefMinEV,
		prefFreshness,
		prefArbFreshness,
		prefArbBooks,
		prefArbRequiredBooks,
		setPreferences,
	]);

	const toggleMarket = useCallback((m: MarketType) => {
		setPrefMarkets((prev) => (prev.includes(m) ? prev.filter((x) => x !== m) : [...prev, m]));
	}, []);

	const toggleBook = useCallback((b: string) => {
		setPrefBooks((prev) => {
			if (prev.includes(b)) {
				setPrefRequiredBooks((req) => req.filter((x) => x !== b));
				return prev.filter((x) => x !== b);
			}
			return [...prev, b];
		});
	}, []);

	const toggleArbBook = useCallback((b: string) => {
		setPrefArbBooks((prev) => {
			if (prev.includes(b)) {
				setPrefArbRequiredBooks((req) => req.filter((x) => x !== b));
				return prev.filter((x) => x !== b);
			}
			return [...prev, b];
		});
	}, []);

	const toggleRequiredBook = useCallback((b: string) => {
		setPrefRequiredBooks((prev) => {
			if (prev.includes(b)) {
				// Already required → fully unselect
				setPrefBooks((books) => books.filter((x) => x !== b));
				return prev.filter((x) => x !== b);
			}
			// Promote to required (ensure it's also in selected books)
			setPrefBooks((books) => (books.includes(b) ? books : [...books, b]));
			return [...prev, b];
		});
	}, []);

	const toggleArbRequiredBook = useCallback((b: string) => {
		setPrefArbRequiredBooks((prev) => {
			if (prev.includes(b)) {
				setPrefArbBooks((books) => books.filter((x) => x !== b));
				return prev.filter((x) => x !== b);
			}
			setPrefArbBooks((books) => (books.includes(b) ? books : [...books, b]));
			return [...prev, b];
		});
	}, []);

	return {
		// Bankroll
		prefBankroll,
		setPrefBankroll,
		prefKelly,
		setPrefKelly,
		// Market Feed
		prefMarkets,
		setPrefMarkets,
		toggleMarket,
		prefBooks,
		setPrefBooks,
		toggleBook,
		prefRequiredBooks,
		toggleRequiredBook,
		prefMinEV,
		setPrefMinEV,
		prefFreshness,
		setPrefFreshness,
		// Arb Feed
		prefArbFreshness,
		setPrefArbFreshness,
		prefArbBooks,
		setPrefArbBooks,
		toggleArbBook,
		prefArbRequiredBooks,
		toggleArbRequiredBook,
		// Meta
		isDirty,
		saving,
		handleSave,
	};
}
