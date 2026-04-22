/**
 * Spartan Design System — Color Tokens
 *
 * Bloomberg Terminal × Apple HIG palette.
 * Accent: Bloomberg amber (#FFA028 dark, #B45309 light)
 * Surfaces: Apple system backgrounds (neutral grays, no blue tint)
 * Data colors: Apple system colors (systemBlue, systemGreen, systemRed)
 */

import { Platform } from "react-native";

const accentLight = "#B45309"; // Amber 700 — readable on white
const accentDark = "#FFA028"; // Bloomberg amber — vivid on dark

export const Colors = {
	light: {
		// ── Core ──────────────────────────────────────────────────────
		text: "#000000",
		background: "#F2F2F7",
		tint: accentLight,
		icon: "rgba(60,60,67,0.3)",
		tabIconDefault: "rgba(60,60,67,0.3)",
		tabIconSelected: accentLight,

		// ── Surfaces ──────────────────────────────────────────────────
		pageBg: "#F2F2F7", // Apple systemGroupedBackground
		cardBg: "#FFFFFF", // Apple secondarySystemGroupedBackground
		cardBorder: "#C6C6C8", // Apple systemGray4
		sectionBg: "#E5E5EA", // Apple systemGray5
		sectionBorder: "#C6C6C8", // Apple systemGray4
		interactive: "#D1D1D6", // Apple systemGray3 — pressed states

		// ── Text hierarchy ────────────────────────────────────────────
		primaryText: "#000000",
		secondaryText: "rgba(60,60,67,0.7)", // Boosted secondaryLabel for ~4.5:1 contrast on white
		tertiaryText: "rgba(60,60,67,0.5)", // Boosted tertiaryLabel for readability at 11pt

		// ── EV semantic colors ────────────────────────────────────────
		evPositiveBg: "rgba(52,199,89,0.12)",
		evPositiveText: "#34C759", // Apple systemGreen
		evNegativeBg: "rgba(255,59,48,0.12)",
		evNegativeText: "#FF3B30", // Apple systemRed
		evNeutralBg: "#E5E5EA",
		evNeutralText: "rgba(60,60,67,0.7)",

		// ── Highlight (best odds row) ─────────────────────────────────
		highlightBg: "rgba(181,83,9,0.1)",
		highlightText: accentLight,
		highlightTextSubtle: "rgba(181,83,9,0.7)",

		// ── Accent / data colors ──────────────────────────────────────
		oddsBlue: "#007AFF", // Apple systemBlue
		oddsBlueBg: "rgba(0,122,255,0.12)",
		liveRed: "#FF3B30", // Apple systemRed
		liveRedBg: "rgba(255,59,48,0.12)",
		aiSparkle: "#AF52DE", // Apple systemPurple
		aiSparkleBg: "rgba(175,82,222,0.12)",
		warningAmber: "#FFCC00", // Apple systemYellow

		// ── Settings text hierarchy ───────────────────────────────────
		sectionTitle: "#000000",
		fieldLabel: "rgba(60,60,67,0.7)",
		subsectionTitle: "rgba(60,60,67,0.5)",
		inputText: "#000000",
		inputBg: "#E5E5EA",
		inputPlaceholder: "rgba(60,60,67,0.3)",

		// ── Pills ─────────────────────────────────────────────────────
		pillBg: "transparent",
		pillBorder: "#C6C6C8",
		pillSelectedBg: "#F59E0B", // Amber 500
		pillSelectedBorder: "#F59E0B",
		pillText: "rgba(60,60,67,0.7)",
		pillSelectedText: "#000000",
		pillPurpleBg: "rgba(175,82,222,0.12)",
		pillPurpleBorder: "#AF52DE",
		pillPurpleText: "#AF52DE",

		// ── Buttons ───────────────────────────────────────────────────
		buttonDisabledBg: "#D1D1D6",
		buttonDisabledText: "rgba(60,60,67,0.3)",
		ctaSubtleBg: "rgba(181,83,9,0.12)",
		ctaSubtleText: accentLight,

		// ── Tabs (unified amber) ──────────────────────────────────────
		marketTabActive: accentLight,
		arbitrageTabActive: accentLight,
		profileTabActive: accentLight,

		// ── Tier colors ───────────────────────────────────────────────
		tierGoldBg: "rgba(255,204,0,0.12)",
		tierGoldText: "#B45309",
		tierGoldAccent: "#FFCC00",
		tierDiamondBg: "rgba(0,122,255,0.12)",
		tierDiamondText: "#007AFF",
		tierDiamondAccent: "#007AFF",

		// ── Skeleton ─────────────────────────────────────────────────
		skeletonBase: "rgba(0,0,0,0.1)",
		skeletonShimmer: "rgba(0,0,0,0.06)",

		// ── Error / Warning states ───────────────────────────────────
		errorRetryBg: "rgba(254,226,226,0.4)",
		errorRetryBorder: "#fecaca",
		persistenceWarning: "#f59e0b",

		// ── Upgrade CTA ──────────────────────────────────────────────
		upgradePurple: "#7c3aed",
	},
	dark: {
		// ── Core ──────────────────────────────────────────────────────
		text: "#FFFFFF",
		background: "#121212",
		tint: accentDark,
		icon: "rgba(235,235,245,0.3)",
		tabIconDefault: "rgba(235,235,245,0.3)",
		tabIconSelected: accentDark,

		// ── Surfaces ──────────────────────────────────────────────────
		pageBg: "#121212", // Near-black base
		cardBg: "#1C1C1E", // Apple secondarySystemBackground
		cardBorder: "#48484A", // Apple systemGray2 — VISIBLE dividers
		sectionBg: "#2C2C2E", // Apple tertiarySystemBackground
		sectionBorder: "#48484A", // Unified with cardBorder
		interactive: "#3A3A3C", // Surface+3 — pressed states

		// ── Text hierarchy ────────────────────────────────────────────
		primaryText: "#FFFFFF",
		secondaryText: "rgba(235,235,245,0.6)", // Apple secondaryLabel
		tertiaryText: "rgba(235,235,245,0.3)", // Apple tertiaryLabel

		// ── EV semantic colors ────────────────────────────────────────
		evPositiveBg: "rgba(48,209,88,0.15)",
		evPositiveText: "#30D158", // Apple systemGreen
		evNegativeBg: "rgba(255,69,58,0.15)",
		evNegativeText: "#FF453A", // Apple systemRed
		evNeutralBg: "#2C2C2E",
		evNeutralText: "rgba(235,235,245,0.6)",

		// ── Highlight (best odds row) ─────────────────────────────────
		highlightBg: "rgba(255,160,40,0.15)",
		highlightText: accentDark,
		highlightTextSubtle: "rgba(255,160,40,0.7)",

		// ── Accent / data colors ──────────────────────────────────────
		oddsBlue: "#0A84FF", // Apple systemBlue (dark)
		oddsBlueBg: "rgba(10,132,255,0.15)",
		liveRed: "#FF453A", // Apple systemRed (dark)
		liveRedBg: "rgba(255,69,58,0.15)",
		aiSparkle: "#BF5AF2", // Apple systemPurple (dark)
		aiSparkleBg: "rgba(191,90,242,0.15)",
		warningAmber: "#FFD60A", // Apple systemYellow (dark)

		// ── Settings text hierarchy ───────────────────────────────────
		sectionTitle: "#FFFFFF",
		fieldLabel: "rgba(235,235,245,0.6)",
		subsectionTitle: "rgba(235,235,245,0.3)",
		inputText: "#FFFFFF",
		inputBg: "#2C2C2E",
		inputPlaceholder: "rgba(235,235,245,0.3)",

		// ── Pills ─────────────────────────────────────────────────────
		pillBg: "transparent",
		pillBorder: "#48484A",
		pillSelectedBg: accentDark,
		pillSelectedBorder: accentDark,
		pillText: "rgba(235,235,245,0.6)",
		pillSelectedText: "#000000",
		pillPurpleBg: "rgba(191,90,242,0.15)",
		pillPurpleBorder: "#BF5AF2",
		pillPurpleText: "#BF5AF2",

		// ── Buttons ───────────────────────────────────────────────────
		buttonDisabledBg: "#48484A",
		buttonDisabledText: "rgba(235,235,245,0.3)",
		ctaSubtleBg: "rgba(255,160,40,0.15)",
		ctaSubtleText: accentDark,

		// ── Tabs (unified amber) ──────────────────────────────────────
		marketTabActive: accentDark,
		arbitrageTabActive: accentDark,
		profileTabActive: accentDark,

		// ── Tier colors ───────────────────────────────────────────────
		tierGoldBg: "rgba(255,214,10,0.15)",
		tierGoldText: "#FFD60A",
		tierGoldAccent: "#FFD60A",
		tierDiamondBg: "rgba(10,132,255,0.15)",
		tierDiamondText: "#64D2FF", // Apple systemCyan
		tierDiamondAccent: "#64D2FF",

		// ── Skeleton ─────────────────────────────────────────────────
		skeletonBase: "rgba(255,255,255,0.12)",
		skeletonShimmer: "rgba(255,255,255,0.06)",

		// ── Error / Warning states ───────────────────────────────────
		errorRetryBg: "rgba(127,29,29,0.4)",
		errorRetryBorder: "#991b1b",
		persistenceWarning: "#f59e0b",

		// ── Upgrade CTA ──────────────────────────────────────────────
		upgradePurple: "#a78bfa",
	},
};

export const Fonts = Platform.select({
	ios: {
		/** iOS `UIFontDescriptorSystemDesignDefault` */
		sans: "system-ui",
		/** iOS `UIFontDescriptorSystemDesignSerif` */
		serif: "ui-serif",
		/** iOS `UIFontDescriptorSystemDesignRounded` */
		rounded: "ui-rounded",
		/** iOS `UIFontDescriptorSystemDesignMonospaced` */
		mono: "ui-monospace",
	},
	default: {
		sans: "normal",
		serif: "serif",
		rounded: "normal",
		mono: "monospace",
	},
	web: {
		sans: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif",
		serif: "Georgia, 'Times New Roman', serif",
		rounded: "'SF Pro Rounded', 'Hiragino Maru Gothic ProN', Meiryo, 'MS PGothic', sans-serif",
		mono: "SFMono-Regular, Menlo, Monaco, Consolas, 'Liberation Mono', 'Courier New', monospace",
	},
});
