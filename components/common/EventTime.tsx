import { useAccentTheme, useCardTheme } from "@/hooks/useBettingTheme";
import React, { memo } from "react";
import { StyleProp, StyleSheet, Text, TextStyle, View, ViewStyle } from "react-native";

interface EventTimeProps {
	isLive: boolean;
	/** Formatted date/time string (e.g., "Jan 17, 2:30 PM") */
	formattedDateTime: string;
	/** Time until event (e.g., "2h 30m") */
	timeUntil: string;
	/** Optional custom styles for the container */
	containerStyle?: StyleProp<ViewStyle>;
	/** Optional custom styles for the text */
	textStyle?: StyleProp<TextStyle>;
	/** Optional font size override */
	fontSize?: number;
}

/**
 * Displays event timing information - either a static "LIVE" indicator
 * with a dot to the right, or the formatted date/time with countdown.
 */
export const EventTime: React.FC<EventTimeProps> = memo(
	({ isLive, formattedDateTime, timeUntil, containerStyle, textStyle, fontSize }) => {
		const { tertiaryText } = useCardTheme();
		const { liveRed } = useAccentTheme();

		if (isLive) {
			return (
				<View style={[styles.liveContainer, containerStyle]}>
					<Text style={[styles.liveText, textStyle, { color: liveRed }]}>LIVE</Text>
					<View style={[styles.liveDot, { backgroundColor: liveRed }]} />
				</View>
			);
		}

		const textColor = tertiaryText;
		const effectiveFontSize = fontSize || 12;

		return (
			<View style={[styles.timeRow, containerStyle]}>
				<Text style={[styles.timeText, { color: textColor, fontSize: effectiveFontSize }, textStyle]}>
					{formattedDateTime}
				</Text>
				<Text style={[styles.separator, { color: textColor, fontSize: effectiveFontSize - 1 }, textStyle]}>
					•
				</Text>
				<Text style={[styles.timeText, { color: textColor, fontSize: effectiveFontSize }, textStyle]}>
					{timeUntil}
				</Text>
			</View>
		);
	},
);

EventTime.displayName = "EventTime";

const styles = StyleSheet.create({
	liveContainer: {
		flexDirection: "row",
		alignItems: "center",
		gap: 4,
	},
	liveDot: {
		width: 6,
		height: 6,
		borderRadius: 3,
	},
	liveText: {
		fontSize: 11,
		fontWeight: "800",
	},
	timeRow: {
		flexDirection: "row",
		alignItems: "center",
	},
	timeText: {
		fontWeight: "400",
	},
	separator: {
		fontWeight: "900",
		marginHorizontal: 6,
	},
});
