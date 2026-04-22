/**
 * Spacing and radius scales for the Spartan design system.
 *
 * Based on a 4px grid, derived from current usage patterns:
 *   card padding → lg (16), card gap → md (12), page padding → lg/xl (16-20),
 *   pill padding → xs/sm (4-8), section margins → xl (20)
 */

export const Spacing = {
	/** 2px — minimal margins, tiny gaps */
	xxs: 2,
	/** 4px — tight gaps: pill internals, icon margins */
	xs: 4,
	/** 8px — standard gap between related items */
	sm: 8,
	/** 12px — card internal gap, section gaps */
	md: 12,
	/** 16px — page padding, card padding, list padding */
	lg: 16,
	/** 20px — section margins, dashboard padding */
	xl: 20,
	/** 24px — large separators */
	xxl: 24,
	/** 32px — section headings with icons */
	xxxl: 32,
} as const;

export const Radius = {
	/** 6px — small pills, tags */
	sm: 6,
	/** 8px — pills, small cards, preference pills */
	md: 8,
	/** 12px — buttons, inner cards, inputs */
	lg: 12,
	/** 20px — primary cards — Apple HIG 20pt */
	xl: 20,
	/** 9999px — circles, fully rounded pills */
	full: 9999,
} as const;

/**
 * Apple HIG minimum interactive target size (44pt).
 * All tappable elements must meet this minimum via padding or hitSlop.
 */
export const MIN_TOUCH_TARGET = 44;

/**
 * Card padding presets for different card densities.
 */
export const CardPadding = {
	/** 12px — compact cards (TrackedMarketCard, nested cards) */
	compact: 12,
	/** 14px — card layout EVBetCard/ArbCard */
	card: 14,
	/** 16px — full-width sections, detail sections */
	full: 16,
} as const;

/**
 * Pre-built hitSlop objects for interactive elements.
 * Ensures touch targets meet Apple HIG 44pt minimum.
 */
export const HitSlop = {
	/** 8pt expansion per side */
	sm: { top: 8, bottom: 8, left: 8, right: 8 },
	/** 12pt expansion per side */
	md: { top: 12, bottom: 12, left: 12, right: 12 },
	/** 16pt expansion per side */
	lg: { top: 16, bottom: 16, left: 16, right: 16 },
} as const;
