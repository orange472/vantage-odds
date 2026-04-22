/**
 * Betting-specific theme hooks.
 * These hooks provide grouped color objects for betting components,
 * leveraging the centralized theme from constants/theme.ts.
 */

import { Colors } from "@/constants/theme";
import { useColorScheme } from "@/hooks/useColorScheme";

type ThemeColors = typeof Colors.light & typeof Colors.dark;

/**
 * Get the current theme colors based on color scheme.
 */
export function useThemeColors(): ThemeColors {
	const colorScheme = useColorScheme() ?? "light";
	return Colors[colorScheme];
}

/**
 * Card container colors (background, border, text hierarchy).
 */
export function useCardTheme() {
	const colors = useThemeColors();
	return {
		cardBg: colors.cardBg,
		cardBorder: colors.cardBorder,
		pageBg: colors.pageBg,
		primaryText: colors.primaryText,
		secondaryText: colors.secondaryText,
		tertiaryText: colors.tertiaryText,
		interactive: colors.interactive,
		sectionBg: colors.sectionBg,
	};
}

/**
 * EV indicator colors (positive, negative, neutral).
 * Also used for profit indicators in arbitrage cards.
 */
export function useEVTheme() {
	const colors = useThemeColors();
	return {
		positiveBg: colors.evPositiveBg,
		positiveText: colors.evPositiveText,
		negativeBg: colors.evNegativeBg,
		negativeText: colors.evNegativeText,
		neutralBg: colors.evNeutralBg,
		neutralText: colors.evNeutralText,
	};
}

/**
 * Section/inner container colors (odds boxes, fair value cards).
 */
export function useSectionTheme() {
	const colors = useThemeColors();
	return {
		background: colors.sectionBg,
		border: colors.sectionBorder,
	};
}

/**
 * Highlight colors for best odds and primary actions.
 */
export function useHighlightTheme() {
	const colors = useThemeColors();
	return {
		background: colors.highlightBg,
		text: colors.highlightText,
		textSubtle: colors.highlightTextSubtle,
	};
}

/**
 * Check if current theme is dark mode.
 */
export function useIsDark(): boolean {
	const colorScheme = useColorScheme();
	return colorScheme === "dark";
}

/**
 * Text hierarchy and input colors for settings/preferences pages.
 */
export function useTextTheme() {
	const colors = useThemeColors();
	return {
		sectionTitle: colors.sectionTitle,
		fieldLabel: colors.fieldLabel,
		subsectionTitle: colors.subsectionTitle,
		inputText: colors.inputText,
		inputBg: colors.inputBg,
		inputPlaceholder: colors.inputPlaceholder,
		pillBg: colors.pillBg,
		pillBorder: colors.pillBorder,
		pillSelectedBg: colors.pillSelectedBg,
		pillSelectedBorder: colors.pillSelectedBorder,
		pillText: colors.pillText,
		pillSelectedText: colors.pillSelectedText,
		pillPurpleBg: colors.pillPurpleBg,
		pillPurpleBorder: colors.pillPurpleBorder,
		pillPurpleText: colors.pillPurpleText,
		buttonDisabledBg: colors.buttonDisabledBg,
		buttonDisabledText: colors.buttonDisabledText,
	};
}

/**
 * Accent colors for odds, live indicators, and CTAs.
 */
export function useAccentTheme() {
	const colors = useThemeColors();
	return {
		oddsBlue: colors.oddsBlue,
		oddsBlueBg: colors.oddsBlueBg,
		liveRed: colors.liveRed,
		liveRedBg: colors.liveRedBg,
		aiSparkle: colors.aiSparkle,
		aiSparkleBg: colors.aiSparkleBg,
		warningAmber: colors.warningAmber,
		// Tab-specific active colors
		marketTabActive: colors.marketTabActive,
		arbitrageTabActive: colors.arbitrageTabActive,
		profileTabActive: colors.profileTabActive,
		// Tier colors
		tierGoldBg: colors.tierGoldBg,
		tierGoldText: colors.tierGoldText,
		tierGoldAccent: colors.tierGoldAccent,
		tierDiamondBg: colors.tierDiamondBg,
		tierDiamondText: colors.tierDiamondText,
		tierDiamondAccent: colors.tierDiamondAccent,
		// CTA button
		ctaSubtleBg: colors.ctaSubtleBg,
		ctaSubtleText: colors.ctaSubtleText,
		// Error / warning states
		errorRetryBg: colors.errorRetryBg,
		errorRetryBorder: colors.errorRetryBorder,
		persistenceWarning: colors.persistenceWarning,
		// Upgrade CTA
		upgradePurple: colors.upgradePurple,
	};
}

/**
 * Skeleton loading state colors.
 */
export function useSkeletonTheme() {
	const colors = useThemeColors();
	return {
		base: colors.skeletonBase,
		shimmer: colors.skeletonShimmer,
	};
}
