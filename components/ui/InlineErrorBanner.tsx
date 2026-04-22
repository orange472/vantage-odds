import { Ionicons } from "@expo/vector-icons";
import React from "react";
import { StyleSheet, Text, TouchableOpacity, View, ViewStyle } from "react-native";
import { useAccentTheme, useEVTheme } from "@/hooks/useBettingTheme";

interface InlineErrorBannerProps {
	message: string;
	onRetry?: () => void;
	containerStyle?: ViewStyle;
}

export function InlineErrorBanner({ message, onRetry, containerStyle }: InlineErrorBannerProps) {
	const { liveRed, liveRedBg } = useAccentTheme();
	const { negativeText } = useEVTheme();

	return (
		<View style={[styles.container, { backgroundColor: liveRedBg, borderColor: liveRed }, containerStyle]}>
			<Ionicons name="alert-circle-outline" size={18} color={liveRed} />
			<Text style={[styles.text, { color: negativeText }]}>{message}</Text>
			{onRetry ? (
				<TouchableOpacity onPress={onRetry} style={[styles.retryButton, { backgroundColor: liveRed }]}>
					<Text style={styles.retryText}>Retry</Text>
				</TouchableOpacity>
			) : null}
		</View>
	);
}

const styles = StyleSheet.create({
	container: {
		flexDirection: "row",
		alignItems: "center",
		gap: 8,
		borderColor: undefined, // set dynamically from theme
		borderWidth: 1,
		borderRadius: 12,
		paddingHorizontal: 12,
		paddingVertical: 8,
		width: "100%",
	},
	text: {
		flex: 1,
		fontSize: 12,
	},
	retryButton: {
		paddingHorizontal: 10,
		paddingVertical: 4,
		borderRadius: 12,
	},
	retryText: {
		color: "white",
		fontSize: 12,
		fontWeight: "600",
	},
});
