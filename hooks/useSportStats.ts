import { apiClient } from "@/services/api";
import { useCallback, useEffect, useState } from "react";

export interface SportStat {
	sport_key: string;
	ev_plus_count: number;
	best_ev_pct: number;
	total_markets: number;
	arb_count: number;
}

export function useSportStats() {
	const [stats, setStats] = useState<SportStat[]>([]);
	const [isLoading, setIsLoading] = useState(true);
	const [error, setError] = useState<string | null>(null);

	const refetch = useCallback(async () => {
		try {
			setIsLoading(true);
			setError(null);
			const response = await apiClient.get("/stats/sports");
			const data: SportStat[] = await response.json();
			setStats(data);
		} catch (err) {
			if (__DEV__) console.warn("useSportStats fetch error:", err);
			setError(err instanceof Error ? err.message : "Failed to load stats");
		} finally {
			setIsLoading(false);
		}
	}, []);

	useEffect(() => {
		refetch();
	}, [refetch]);

	return { stats, isLoading, error, refetch };
}
