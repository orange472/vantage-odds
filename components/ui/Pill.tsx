import { MIN_TOUCH_TARGET, Radius, Spacing } from "@/constants/spacing";
import { Typography } from "@/constants/typography";
import {
	useAccentTheme,
	useCardTheme,
	useHighlightTheme,
	useSectionTheme,
	useTextTheme,
} from "@/hooks/useBettingTheme";
import React from "react";
import { StyleSheet, Text, TouchableOpacity, View, type ViewStyle } from "react-native";

type PillVariant = "default" | "selected" | "purple" | "data" | "required";
type PillSize = "default" | "compact";

interface PillProps {
	/** Display text */
	label: string;
	/** Visual variant controlling color scheme */
	variant?: PillVariant;
	/** Whether the pill is currently selected (toggles default→selected) */
	selected?: boolean;
	/** Size preset: "default" (44pt touch target) or "compact" (dense, no minHeight) */
	size?: PillSize;
	/** Press handler. If omitted, renders as non-interactive View. */
	onPress?: () => void;
	/** Long-press handler (e.g. for "required" toggle in BookFilter). */
	onLongPress?: () => void;
	/** Optional icon rendered before the label */
	icon?: React.ReactNode;
	/** Additional container style overrides */
	style?: ViewStyle;
}

/**
 * Shared pill/chip component used across the app.
 *
 * Two sizes:
 *   - "default": 44pt interactive / 36pt display.
 *     Used in FilterBar, DetailTabs, preferences.
 *   - "compact": no minHeight, denser typography.
 *     Used in filter panels (UnifiedMarketFilter, BookFilter).
 *
 * Variants:
 *   - "default"  — neutral unselected state
 *   - "selected" — blue highlight (auto-resolved when selected=true + variant="default")
 *   - "purple"   — purple accent for prop market pills
 *   - "required" — gold accent for required books (BookFilter long-press)
 *   - "data"     — subtle data display pill
 */
export function Pill({
	label,
	variant = "default",
	selected = false,
	size = "default",
	onPress,
	onLongPress,
	icon,
	style,
}: PillProps) {
	const { pillBg, pillBorder, pillText, pillPurpleBg, pillPurpleBorder, pillPurpleText } = useTextTheme();
	const { cardBg, cardBorder, secondaryText } = useCardTheme();
	const { oddsBlue, oddsBlueBg, tierGoldText } = useAccentTheme();
	const { background: sectionBg } = useSectionTheme();
	const { background: highlightBg } = useHighlightTheme();

	const isCompact = size === "compact";
	const resolvedVariant = variant === "default" && selected ? "selected" : variant;

	// Compact pills use filter-panel colors (sectionBg/highlightBg);
	// default pills use the standard pill palette (pillBg/oddsBlueBg).
	const colorMap = isCompact
		? {
				default: { bg: sectionBg, border: cardBorder, text: secondaryText },
				selected: { bg: highlightBg, border: oddsBlue, text: oddsBlue },
				purple: { bg: pillPurpleBg, border: pillPurpleText, text: pillPurpleText },
				required: { bg: highlightBg, border: tierGoldText, text: tierGoldText },
				data: { bg: cardBg, border: cardBorder, text: pillText },
			}
		: {
				default: { bg: pillBg, border: pillBorder, text: pillText },
				selected: { bg: oddsBlueBg, border: oddsBlue, text: oddsBlue },
				purple: { bg: pillPurpleBg, border: pillPurpleBorder, text: pillPurpleText },
				required: { bg: highlightBg, border: tierGoldText, text: tierGoldText },
				data: { bg: cardBg, border: cardBorder, text: pillText },
			};

	const colors = colorMap[resolvedVariant];
	const isInteractive = !!onPress || !!onLongPress;

	const content = (
		<View
			style={[
				styles.container,
				{
					backgroundColor: colors.bg,
					borderColor: colors.border,
					minHeight: isCompact ? undefined : isInteractive ? MIN_TOUCH_TARGET : 36,
				},
				style,
			]}
		>
			{icon}
			<Text style={[isCompact ? styles.compactLabel : styles.label, { color: colors.text }]}>{label}</Text>
		</View>
	);

	if (!isInteractive) return content;

	return (
		<TouchableOpacity onPress={onPress} onLongPress={onLongPress} activeOpacity={0.7}>
			{content}
		</TouchableOpacity>
	);
}

const styles = StyleSheet.create({
	container: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.xs,
		paddingHorizontal: Spacing.md,
		paddingVertical: Spacing.sm,
		borderRadius: Radius.md,
		borderWidth: 1,
	},
	label: {
		...Typography.labelMedium,
	},
	compactLabel: {
		...Typography.captionMedium,
		fontWeight: "500",
	},
});
