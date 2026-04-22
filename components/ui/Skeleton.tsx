import { Radius, Spacing } from "@/constants/spacing";
import { useCardTheme, useSectionTheme, useSkeletonTheme } from "@/hooks/useBettingTheme";
import React, { createContext, useContext, useEffect } from "react";
import { StyleSheet, View, type DimensionValue, type ViewStyle } from "react-native";
import Animated, {
	Easing,
	useAnimatedStyle,
	useSharedValue,
	withRepeat,
	withTiming,
	type SharedValue,
} from "react-native-reanimated";

// ---------------------------------------------------------------------------
// Shared pulse animation via context
// ---------------------------------------------------------------------------

type SharedPulse = SharedValue<number>;
const SkeletonCtx = createContext<SharedPulse | null>(null);

/** Wrap skeleton compositions in this to synchronise the pulse animation. */
export function SkeletonGroup({ children }: { children: React.ReactNode }) {
	const pulse = useSharedValue(0.3);

	useEffect(() => {
		pulse.value = withRepeat(withTiming(0.7, { duration: 1000, easing: Easing.inOut(Easing.ease) }), -1, true);
	}, [pulse]);

	return <SkeletonCtx.Provider value={pulse}>{children}</SkeletonCtx.Provider>;
}

function usePulse(): SharedPulse {
	const shared = useContext(SkeletonCtx);
	const fallback = useSharedValue(0.3);

	useEffect(() => {
		if (!shared) {
			fallback.value = withRepeat(
				withTiming(0.7, { duration: 1000, easing: Easing.inOut(Easing.ease) }),
				-1,
				true,
			);
		}
	}, [shared, fallback]);

	return shared ?? fallback;
}

// ---------------------------------------------------------------------------
// Base Skeleton element
// ---------------------------------------------------------------------------

interface SkeletonProps {
	width?: DimensionValue;
	height?: number;
	borderRadius?: number;
	style?: ViewStyle;
	/** Shorthand for equal width/height + circular borderRadius. */
	circle?: number;
}

export function Skeleton({ width = "100%", height = 14, borderRadius = Radius.sm, style, circle }: SkeletonProps) {
	const { base } = useSkeletonTheme();
	const pulse = usePulse();

	const animatedStyle = useAnimatedStyle(() => ({
		opacity: pulse.value,
	}));

	return (
		<Animated.View
			style={[
				circle
					? { width: circle, height: circle, borderRadius: circle / 2, backgroundColor: base }
					: { width, height, borderRadius, backgroundColor: base },
				animatedStyle,
				style,
			]}
		/>
	);
}

// ---------------------------------------------------------------------------
// Card skeleton compositions
// ---------------------------------------------------------------------------

export function EVBetCardSkeleton() {
	const { cardBg, cardBorder } = useCardTheme();
	const { background: sectionBg } = useSectionTheme();

	return (
		<View
			style={[
				skeletonStyles.cardSkeleton,
				{ backgroundColor: cardBg, borderRadius: 16, borderWidth: 1, borderColor: cardBorder },
			]}
		>
			{/* Header */}
			<View style={skeletonStyles.headerRow}>
				<View style={skeletonStyles.headerLeft}>
					<Skeleton circle={18} />
					<Skeleton width={50} height={10} />
					<Skeleton width={60} height={10} />
				</View>
				<Skeleton width={64} height={24} borderRadius={12} />
			</View>

			{/* Divider line */}
			<View style={[skeletonStyles.divider, { backgroundColor: cardBorder }]} />

			{/* Main content */}
			<View style={skeletonStyles.bodyRow}>
				<Skeleton circle={44} />
				<View style={skeletonStyles.textLines}>
					<Skeleton width="70%" height={16} />
					<Skeleton width="50%" height={14} />
					<Skeleton width="80%" height={12} />
					<Skeleton width="40%" height={10} />
				</View>
			</View>

			{/* Footer pills */}
			<View style={skeletonStyles.footerRow}>
				<Skeleton width={90} height={28} borderRadius={12} style={{ backgroundColor: sectionBg }} />
				<Skeleton width={90} height={28} borderRadius={12} style={{ backgroundColor: sectionBg }} />
				<Skeleton width={90} height={28} borderRadius={12} style={{ backgroundColor: sectionBg }} />
			</View>
		</View>
	);
}

export function ArbCardSkeleton() {
	const { cardBg, cardBorder } = useCardTheme();
	const { background: sectionBg, border: sectionBorder } = useSectionTheme();

	return (
		<View
			style={[
				skeletonStyles.cardSkeleton,
				{ backgroundColor: cardBg, borderRadius: 16, borderWidth: 1, borderColor: cardBorder },
			]}
		>
			{/* Header */}
			<View style={skeletonStyles.headerRow}>
				<View style={skeletonStyles.headerLeft}>
					<Skeleton circle={18} />
					<Skeleton width={50} height={10} />
					<Skeleton width={60} height={10} />
				</View>
				<Skeleton width={80} height={24} borderRadius={12} />
			</View>

			{/* Divider */}
			<View style={[skeletonStyles.divider, { backgroundColor: cardBorder }]} />

			{/* Main content */}
			<View style={skeletonStyles.bodyRow}>
				<Skeleton circle={40} />
				<View style={skeletonStyles.textLines}>
					<Skeleton width="65%" height={16} />
					<Skeleton width="80%" height={12} />
					<Skeleton width="35%" height={10} />
				</View>
			</View>

			{/* Odds boxes */}
			<View style={skeletonStyles.oddsRow}>
				<View style={[skeletonStyles.oddsBox, { backgroundColor: sectionBg, borderColor: sectionBorder }]}>
					<Skeleton width="60%" height={12} />
					<Skeleton width="40%" height={18} />
					<Skeleton width="70%" height={10} />
				</View>
				<View style={[skeletonStyles.oddsBox, { backgroundColor: sectionBg, borderColor: sectionBorder }]}>
					<Skeleton width="60%" height={12} />
					<Skeleton width="40%" height={18} />
					<Skeleton width="70%" height={10} />
				</View>
			</View>
		</View>
	);
}

export function EVBetCardCompactSkeleton() {
	return (
		<View style={compactSkeletonStyles.evCard}>
			<View style={compactSkeletonStyles.row}>
				<View style={compactSkeletonStyles.left}>
					<Skeleton circle={14} />
					<Skeleton width={50} height={10} />
					<Skeleton width={60} height={10} />
				</View>
				<Skeleton width={64} height={16} borderRadius={4} />
			</View>
			<View style={compactSkeletonStyles.row}>
				<Skeleton width="65%" height={16} />
				<Skeleton width={48} height={20} borderRadius={4} />
			</View>
			<View style={compactSkeletonStyles.row}>
				<Skeleton width="55%" height={12} />
				<Skeleton width={40} height={12} />
			</View>
			<View style={[compactSkeletonStyles.row, { marginTop: 4 }]}>
				<Skeleton width="45%" height={10} />
				<Skeleton width={24} height={10} />
			</View>
		</View>
	);
}

export function ArbCardCompactSkeleton() {
	const { cardBorder } = useCardTheme();
	const { background: sectionBg } = useSectionTheme();

	return (
		<View style={compactSkeletonStyles.arbCard}>
			<View style={compactSkeletonStyles.row}>
				<View style={compactSkeletonStyles.left}>
					<Skeleton circle={14} />
					<Skeleton width={50} height={10} />
					<Skeleton width={60} height={10} />
				</View>
				<Skeleton width={80} height={16} borderRadius={4} />
			</View>
			<Skeleton width="70%" height={16} />
			<Skeleton width="50%" height={12} />
			<View style={[compactSkeletonStyles.betsContainer, { backgroundColor: sectionBg }]}>
				<View style={compactSkeletonStyles.betRow}>
					<Skeleton width="40%" height={14} style={{ flex: 1 }} />
					<Skeleton width={40} height={14} />
					<Skeleton width={60} height={12} />
					<Skeleton width={24} height={10} />
				</View>
				<View style={{ height: StyleSheet.hairlineWidth, backgroundColor: cardBorder }} />
				<View style={compactSkeletonStyles.betRow}>
					<Skeleton width="40%" height={14} style={{ flex: 1 }} />
					<Skeleton width={40} height={14} />
					<Skeleton width={60} height={12} />
					<Skeleton width={24} height={10} />
				</View>
			</View>
		</View>
	);
}

export function TrackedMarketCardSkeleton() {
	const { cardBg } = useCardTheme();
	const { background: sectionBg } = useSectionTheme();

	return (
		<View style={[skeletonStyles.trackedCard, { backgroundColor: cardBg }]}>
			{/* Header */}
			<View style={skeletonStyles.headerRow}>
				<View style={skeletonStyles.headerLeft}>
					<Skeleton circle={14} />
					<Skeleton width={40} height={8} />
					<Skeleton width={50} height={8} />
				</View>
				<View style={{ flexDirection: "row", gap: 4 }}>
					<Skeleton width={60} height={20} borderRadius={6} style={{ backgroundColor: sectionBg }} />
					<Skeleton width={56} height={20} borderRadius={6} />
				</View>
			</View>

			{/* Body */}
			<View style={skeletonStyles.bodyRow}>
				<Skeleton circle={36} />
				<View style={[skeletonStyles.textLines, { gap: 4 }]}>
					<Skeleton width="55%" height={13} />
					<Skeleton width="40%" height={12} />
					<Skeleton width="65%" height={11} />
				</View>
				<Skeleton width={28} height={10} style={{ alignSelf: "flex-end" }} />
			</View>
		</View>
	);
}

// ---------------------------------------------------------------------------
// Styles
// ---------------------------------------------------------------------------

const skeletonStyles = StyleSheet.create({
	cardSkeleton: {
		padding: Spacing.lg,
		gap: Spacing.sm,
	},
	trackedCard: {
		padding: Spacing.md,
		gap: Spacing.sm,
	},
	headerRow: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
	},
	headerLeft: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.sm,
	},
	divider: {
		height: 1,
	},
	bodyRow: {
		flexDirection: "row",
		alignItems: "flex-start",
		gap: Spacing.md,
	},
	textLines: {
		flex: 1,
		gap: Spacing.sm,
	},
	footerRow: {
		flexDirection: "row",
		gap: Spacing.xs,
		marginTop: Spacing.xs,
	},
	oddsRow: {
		flexDirection: "row",
		gap: Spacing.sm,
	},
	oddsBox: {
		flex: 1,
		padding: Spacing.md,
		borderRadius: Radius.md,
		gap: Spacing.sm,
	},
});

const compactSkeletonStyles = StyleSheet.create({
	evCard: {
		paddingVertical: Spacing.md,
		paddingHorizontal: Spacing.lg,
		gap: Spacing.sm,
	},
	arbCard: {
		paddingVertical: Spacing.md,
		paddingHorizontal: Spacing.lg,
		gap: Spacing.xs,
	},
	row: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
	},
	left: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.sm,
	},
	betsContainer: {
		borderRadius: Radius.md,
		paddingHorizontal: Spacing.md,
		paddingVertical: Spacing.sm,
		gap: Spacing.sm,
		marginTop: Spacing.sm,
	},
	betRow: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.md,
		minHeight: 24,
		paddingVertical: Spacing.xxs,
	},
});
