import { useAccentTheme, useCardTheme } from "@/hooks/useBettingTheme";
import { useLiveTicksStore } from "@/stores/liveTicksStore";
import { useTrackedMarketsStore } from "@/stores/trackedMarketsStore";
import type { BetDetail, EventInfo } from "@/types/betting";
import { Ionicons } from "@expo/vector-icons";
import * as Haptics from "expo-haptics";
import React, { memo, useCallback } from "react";
import { Pressable, StyleSheet } from "react-native";

interface TrackButtonProps {
	bet: BetDetail;
	eventInfo: EventInfo | null;
	size?: "small" | "medium";
}

export const TrackButton = memo(function TrackButton({ bet, eventInfo, size = "small" }: TrackButtonProps) {
	const isTracked = useTrackedMarketsStore((s) => s.isTracked(bet.id));
	const trackMarket = useTrackedMarketsStore((s) => s.trackMarket);
	const untrackMarket = useTrackedMarketsStore((s) => s.untrackMarket);
	const clearMarket = useLiveTicksStore((s) => s.clearMarket);
	const { tertiaryText } = useCardTheme();
	const { oddsBlue } = useAccentTheme();

	const handlePress = useCallback(() => {
		Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);

		if (isTracked) {
			untrackMarket(bet.id);
			clearMarket(bet.market_key);
		} else {
			trackMarket(bet, eventInfo);
		}
	}, [isTracked, bet, eventInfo, trackMarket, untrackMarket, clearMarket]);

	const iconSize = size === "small" ? 18 : 22;
	const hitSlop = size === "small" ? 13 : 12;

	return (
		<Pressable
			onPress={handlePress}
			hitSlop={hitSlop}
			style={({ pressed }) => [styles.button, pressed && styles.pressed]}
		>
			<Ionicons name="bookmark" size={iconSize} color={isTracked ? oddsBlue : tertiaryText} />
		</Pressable>
	);
});

const styles = StyleSheet.create({
	button: { padding: 4 },
	pressed: { opacity: 0.6 },
});
