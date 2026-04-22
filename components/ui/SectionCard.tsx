import { Radius, Spacing } from "@/constants/spacing";
import { useCardTheme } from "@/hooks/useBettingTheme";
import React from "react";
import { StyleSheet, View, type ViewProps } from "react-native";

interface SectionCardProps extends ViewProps {
	/** Override default card padding. */
	padding?: number;
	children: React.ReactNode;
}

/**
 * Themed card container with consistent border radius, border, and padding.
 *
 * Standardizes the card pattern used across:
 *   - EVBetCard, ArbCard (borderRadius 16, border 1, padding 14)
 *   - Preferences sections (padding 16)
 *   - Dashboard "Coming Soon" card
 *   - Tracked market detail cards
 */
export function SectionCard({ padding, style, children, ...rest }: SectionCardProps) {
	const { cardBg, cardBorder } = useCardTheme();

	return (
		<View
			style={[
				styles.card,
				{ backgroundColor: cardBg, borderColor: cardBorder, padding: padding ?? Spacing.lg },
				style,
			]}
			{...rest}
		>
			{children}
		</View>
	);
}

const styles = StyleSheet.create({
	card: {
		borderRadius: Radius.lg,
		overflow: "hidden",
	},
});
