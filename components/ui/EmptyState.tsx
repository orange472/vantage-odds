import { Spacing } from "@/constants/spacing";
import { Typography } from "@/constants/typography";
import { useCardTheme } from "@/hooks/useBettingTheme";
import { Ionicons } from "@expo/vector-icons";
import React from "react";
import { StyleSheet, Text, View, type ViewStyle } from "react-native";

interface EmptyStateProps {
	/** Ionicons icon name */
	icon?: keyof typeof Ionicons.glyphMap;
	/** Primary message */
	title: string;
	/** Optional secondary description */
	description?: string;
	/** Override icon size (default 28) */
	iconSize?: number;
	/** Additional container styles */
	style?: ViewStyle;
}

/**
 * Shared empty state component for lists and sections.
 *
 * Replaces duplicated empty states in:
 *   - MarketList ("No opportunities found")
 *   - ArbitrageList ("No arbitrage opportunities found")
 *   - TrackedMarketsSection ("No tracked markets")
 *   - OddsHistoryChart ("No data available")
 *   - Dashboard "Coming Soon" placeholder
 */
export function EmptyState({ icon = "search-outline", title, description, iconSize = 28, style }: EmptyStateProps) {
	const { secondaryText, tertiaryText } = useCardTheme();

	return (
		<View style={[styles.container, style]}>
			<Ionicons name={icon} size={iconSize} color={tertiaryText} />
			<Text style={[styles.title, { color: secondaryText }]}>{title}</Text>
			{description ? <Text style={[styles.description, { color: tertiaryText }]}>{description}</Text> : null}
		</View>
	);
}

const styles = StyleSheet.create({
	container: {
		alignItems: "center",
		justifyContent: "center",
		paddingVertical: Spacing.xxxl,
		paddingHorizontal: Spacing.lg,
		gap: Spacing.sm,
	},
	title: {
		...Typography.labelLarge,
	},
	description: {
		...Typography.captionMedium,
		textAlign: "center",
		maxWidth: 280,
	},
});
