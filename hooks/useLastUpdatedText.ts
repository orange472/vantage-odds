import { useMemo } from "react";

import { useTimeTick } from "@/contexts/TimeTickContext";

export function useLastUpdatedText(timestamp?: string | null): string {
	const tick = useTimeTick();

	return useMemo(() => {
		void tick;

		if (!timestamp) return "";
		const date = new Date(timestamp);
		if (isNaN(date.getTime())) return "";

		const diffMs = Date.now() - date.getTime();
		const diffMins = Math.floor(diffMs / 60000);

		if (diffMins < 1) return "Just now";
		return `${diffMins} min ago`;
	}, [timestamp, tick]);
}
