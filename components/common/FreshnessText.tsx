import { useRecyclingState } from "@shopify/flash-list";
import React, { memo, useEffect } from "react";
import { Text, type TextStyle } from "react-native";

import { formatTimeAgo, type TimeGranularity } from "@/utils/time";

/**
 * Live-updating "time ago" text from an ISO timestamp.
 *
 * Uses useRecyclingState so it works correctly inside FlashList
 * (auto-resets when the cell is recycled). Also safe outside FlashList
 * where it behaves like regular useState.
 *
 * Updates every second via setInterval — efficient because FlashList
 * recycles cells so only ~10-30 instances exist simultaneously.
 */
export const FreshnessText = memo(function FreshnessText({
	timestamp,
	minGranularity = "minutes",
	style,
}: {
	timestamp?: string | null;
	minGranularity?: TimeGranularity;
	style?: TextStyle | TextStyle[];
}) {
	const [label, setLabel] = useRecyclingState(
		() => (timestamp ? formatTimeAgo(timestamp, minGranularity) : ""),
		[timestamp, minGranularity],
	);

	useEffect(() => {
		if (!timestamp) return;

		// Update immediately in case recycled state is stale
		setLabel(formatTimeAgo(timestamp, minGranularity));

		const id = setInterval(() => {
			setLabel(formatTimeAgo(timestamp, minGranularity));
		}, 1000);

		return () => clearInterval(id);
	}, [timestamp, minGranularity, setLabel]);

	if (!label) return null;
	return <Text style={style}>{label}</Text>;
});
