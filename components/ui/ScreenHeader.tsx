import { HitSlop, MIN_TOUCH_TARGET, Spacing } from "@/constants/spacing";
import { Typography } from "@/constants/typography";
import { useCardTheme } from "@/hooks/useBettingTheme";
import { Ionicons } from "@expo/vector-icons";
import React from "react";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";

interface ScreenHeaderProps {
	/** Primary header text */
	title: string;
	/** Small uppercase text above the title */
	subtitle?: string;
	/** Back button handler. If omitted, no back button is shown. */
	onBack?: () => void;
	/** Element rendered on the right side (e.g. TrackButton, save button) */
	trailing?: React.ReactNode;
	/** Content rendered below the header row (e.g. DetailTabs) */
	children?: React.ReactNode;
	/** Whether to show bottom border. Defaults to true. */
	showBorder?: boolean;
}

/**
 * Shared screen header with back button, title, subtitle, and trailing slot.
 *
 * Consolidates the header pattern from:
 *   - DetailHeader.tsx (market detail, arb detail)
 *   - preferences.tsx header section
 *   - tracked.tsx header section
 *
 * Back button meets Apple HIG 44pt minimum touch target.
 */
export function ScreenHeader({ title, subtitle, onBack, trailing, children, showBorder = true }: ScreenHeaderProps) {
	const { cardBorder, pageBg, primaryText, tertiaryText, secondaryText } = useCardTheme();

	return (
		<View
			style={[
				styles.wrapper,
				{ backgroundColor: pageBg, borderBottomColor: showBorder ? cardBorder : "transparent" },
			]}
		>
			<View style={styles.row}>
				{onBack ? (
					<TouchableOpacity onPress={onBack} style={styles.backButton} hitSlop={HitSlop.sm}>
						<Ionicons name="arrow-back" size={24} color={secondaryText} />
					</TouchableOpacity>
				) : null}
				<View style={styles.titleContainer}>
					{subtitle ? <Text style={[styles.subtitle, { color: tertiaryText }]}>{subtitle}</Text> : null}
					<Text style={[styles.title, { color: primaryText }]}>{title}</Text>
				</View>
				{trailing}
			</View>

			{children}
		</View>
	);
}

const styles = StyleSheet.create({
	wrapper: {
		zIndex: 10,
		paddingBottom: Spacing.sm,
		borderBottomWidth: 1,
	},
	row: {
		paddingHorizontal: Spacing.lg,
		paddingVertical: Spacing.md,
		flexDirection: "row",
		alignItems: "center",
	},
	backButton: {
		marginRight: Spacing.md,
		width: MIN_TOUCH_TARGET,
		height: MIN_TOUCH_TARGET,
		alignItems: "center",
		justifyContent: "center",
	},
	titleContainer: {
		flex: 1,
	},
	subtitle: {
		...Typography.labelSmall,
		letterSpacing: 1,
	},
	title: {
		...Typography.titleSmall,
	},
});
