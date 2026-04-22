import { Platform, type TextStyle } from "react-native";

/**
 * Typography scale for the Spartan design system.
 *
 * Based on Apple HIG guidelines:
 * - Minimum text size: 11px (Apple recommends 11pt minimum)
 * - All values use system fonts via Platform.select in theme.ts
 * - Weights: 400 (body), 500 (secondary labels), 600 (emphasis),
 *            700 (headings), 800 (hero data), 900 (display titles)
 * - Data variants use MonoFont for column alignment (Bloomberg style)
 */

/**
 * Monospace font family for data/odds display.
 * Uses system monospace on each platform for native feel.
 */
export const MonoFont = Platform.select({
	ios: "ui-monospace",
	default: "monospace",
	web: "SFMono-Regular, Menlo, Monaco, Consolas, monospace",
});

export const Typography = {
	// ── Display (page-level titles, hero numbers) ──────────────
	displayLarge: {
		fontSize: 28,
		fontWeight: "800",
		lineHeight: 34,
	} as TextStyle,
	displayMedium: {
		fontSize: 24,
		fontWeight: "700",
		lineHeight: 30,
	} as TextStyle,

	// ── Title (section headings, card titles) ──────────────────
	titleLarge: {
		fontSize: 22,
		fontWeight: "600",
		lineHeight: 28,
	} as TextStyle,
	titleMedium: {
		fontSize: 18,
		fontWeight: "700",
		lineHeight: 24,
	} as TextStyle,
	titleSmall: {
		fontSize: 16,
		fontWeight: "700",
		lineHeight: 22,
	} as TextStyle,
	titleXSmall: {
		fontSize: 14,
		fontWeight: "700",
		lineHeight: 18,
	} as TextStyle,

	// ── Body (readable content) ────────────────────────────────
	bodyLarge: {
		fontSize: 16,
		fontWeight: "400",
		lineHeight: 22,
	} as TextStyle,
	bodyMedium: {
		fontSize: 14,
		fontWeight: "400",
		lineHeight: 20,
	} as TextStyle,
	bodySmall: {
		fontSize: 13,
		fontWeight: "400",
		lineHeight: 18,
	} as TextStyle,

	// ── Label (buttons, pills, badges, field labels) ───────────
	labelLarge: {
		fontSize: 14,
		fontWeight: "600",
		lineHeight: 18,
	} as TextStyle,
	labelMedium: {
		fontSize: 12,
		fontWeight: "600",
		lineHeight: 16,
	} as TextStyle,
	labelSmall: {
		fontSize: 11,
		fontWeight: "600",
		lineHeight: 14,
		letterSpacing: 0.5,
		textTransform: "uppercase",
	} as TextStyle,

	// ── Caption (timestamps, hints, metadata) ──────────────────
	captionMedium: {
		fontSize: 12,
		fontWeight: "400",
		lineHeight: 16,
	} as TextStyle,
	captionSmall: {
		fontSize: 11,
		fontWeight: "400",
		lineHeight: 14,
	} as TextStyle,

	// ── Data (odds, stats, monetary amounts) — all monospace ────
	dataXLarge: {
		fontSize: 28,
		fontWeight: "800",
		lineHeight: 32,
		fontFamily: MonoFont,
	} as TextStyle,
	dataLarge: {
		fontSize: 20,
		fontWeight: "700",
		lineHeight: 24,
		fontFamily: MonoFont,
	} as TextStyle,
	dataMedium: {
		fontSize: 14,
		fontWeight: "700",
		lineHeight: 18,
		fontFamily: MonoFont,
	} as TextStyle,
	dataSmall: {
		fontSize: 12,
		fontWeight: "700",
		lineHeight: 14,
		fontFamily: MonoFont,
	} as TextStyle,
} as const;

export type TypographyVariant = keyof typeof Typography;

/**
 * Letter spacing presets for labels and data text.
 */
export const LetterSpacing = {
	/** 0.2 — tight, used in data labels */
	tight: 0.2,
	/** 0.5 — normal uppercase labels (matches labelSmall) */
	normal: 0.5,
	/** 1.0 — wide, used in section subtitles */
	wide: 1,
} as const;
