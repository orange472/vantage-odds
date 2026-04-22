import { BetAvatar } from "@/components/common/BetAvatar";
import { SportIcon } from "@/components/ui/icons/SportIcon";
import { CardPadding, Radius, Spacing } from "@/constants/spacing";
import { SPORTS_CONFIG } from "@/constants/sports";
import { MonoFont, Typography } from "@/constants/typography";
import { useTimeTick } from "@/contexts/TimeTickContext";
import { useAccentTheme, useCardTheme, useEVTheme, useSectionTheme } from "@/hooks/useBettingTheme";
import { useFilterStore } from "@/stores/filterStore";
import { useLiveTicksStore } from "@/stores/liveTicksStore";
import { TrackedMarket } from "@/stores/trackedMarketsStore";
import { MARKET_LABELS, PERIOD_LABELS } from "@/types/betting";
import { formatBookName, toTitleCase } from "@/utils/format";
import { formatOdds } from "@/utils/odds";
import { formatElapsedMs } from "@/utils/time";
import { Ionicons } from "@expo/vector-icons";
import * as Haptics from "expo-haptics";
import { memo, useCallback, useMemo, useRef, useState } from "react";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";
import ReanimatedSwipeable, { type SwipeableMethods } from "react-native-gesture-handler/ReanimatedSwipeable";
import Animated, { interpolate, type SharedValue, useAnimatedStyle } from "react-native-reanimated";

interface TrackedMarketCardProps {
	market: TrackedMarket;
	onPress: () => void;
	onUntrack: () => void;
}

export const TrackedMarketCard = memo(function TrackedMarketCard({
	market,
	onPress,
	onUntrack,
}: TrackedMarketCardProps) {
	const { primaryText, secondaryText, tertiaryText } = useCardTheme();
	const { background: sectionBg } = useSectionTheme();
	const { oddsBlue, liveRed } = useAccentTheme();
	const evColors = useEVTheme();
	void useTimeTick(); // Subscribe to periodic re-renders for freshness

	// Side-aware key: ticks are stored as `${market_key}:${side}`
	const tickKey = `${market.market_key}:${market.side}`;
	const marketTicks = useLiveTicksStore((s) => s.ticks[tickKey]);
	const appliedBooks = useFilterStore((s) => s.appliedBooks);

	// Derive best odds, fair odds, and EV from ticks (respecting user's book filter)
	const { fairOdds, bestBook, bestOdds, ev } = useMemo(() => {
		if (!marketTicks) {
			return { fairOdds: null, bestBook: null, bestOdds: null, ev: null };
		}

		const fair = marketTicks["fair"]?.odds ?? null;
		const hasFilter = appliedBooks.length > 0;
		const bookSet = hasFilter ? new Set(appliedBooks) : null;

		let best: { book: string; odds: number } | null = null;
		for (const [book, data] of Object.entries(marketTicks)) {
			if (book === "fair") continue;
			if (bookSet && !bookSet.has(book)) continue;
			if (!best || data.odds > best.odds) {
				best = { book, odds: data.odds };
			}
		}

		const evValue = fair && best && fair > 1 ? (best.odds / fair - 1) * 100 : null;

		return {
			fairOdds: fair,
			bestBook: best?.book ?? null,
			bestOdds: best?.odds ?? null,
			ev: evValue,
		};
	}, [marketTicks, appliedBooks]);

	// Format freshness - only show if we have live tick data
	const hasLiveData = marketTicks && Object.keys(marketTicks).length > 0;
	const staleness = Date.now() - market.last_tick_at;
	const isStale = hasLiveData && staleness > 24 * 60 * 60 * 1000; // 24 hours
	const freshnessText = hasLiveData ? formatElapsedMs(staleness) : "—";

	const evText = ev !== null ? `${ev > 0 ? "+" : ""}${ev.toFixed(1)}%` : "—";
	const isPositive = ev !== null && ev > 0;

	const evBgColor = isPositive
		? evColors.positiveBg
		: ev !== null && ev < 0
			? evColors.negativeBg
			: evColors.neutralBg;

	const evTextColor = isPositive
		? evColors.positiveText
		: ev !== null && ev < 0
			? evColors.negativeText
			: evColors.neutralText;

	// Toggle between EV and Fair display in the right pill
	const [showFair, setShowFair] = useState(false);
	const togglePill = useCallback(() => {
		Haptics.selectionAsync();
		setShowFair((v) => !v);
	}, []);

	// Format outcome point with +/- sign
	const formattedPoint = useMemo(() => {
		if (market.outcome_point === null || market.outcome_point === 0) return "";
		const sign = market.outcome_point > 0 ? "+" : "";
		return ` ${sign}${market.outcome_point}`;
	}, [market.outcome_point]);

	// Get market type label
	const marketTypeLabel = MARKET_LABELS[market.market_type] || market.market_type;
	const periodLabel = market.period ? PERIOD_LABELS[market.period] : null;

	// Get sport label
	const sportLabel =
		SPORTS_CONFIG.find((s) => s.key === market.sport_key)?.label || market.sport_key.replace(/_/g, " ");

	const swipeableRef = useRef<SwipeableMethods>(null);
	const justSwipedRef = useRef(false);

	const handleSwipeWillOpen = useCallback(() => {
		Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning);
		onUntrack();
		swipeableRef.current?.close();
	}, [onUntrack]);

	const handleSwipeableClose = useCallback(() => {
		justSwipedRef.current = true;
		setTimeout(() => {
			justSwipedRef.current = false;
		}, 300);
	}, []);

	const handlePress = useCallback(() => {
		if (justSwipedRef.current) return;
		onPress();
	}, [onPress]);

	const renderRightActions = useCallback(
		(_progress: SharedValue<number>, dragX: SharedValue<number>) => (
			<SwipeDeleteAction dragX={dragX} backgroundColor={liveRed} />
		),
		[liveRed],
	);

	return (
		<ReanimatedSwipeable
			ref={swipeableRef}
			renderRightActions={renderRightActions}
			onSwipeableWillOpen={handleSwipeWillOpen}
			onSwipeableClose={handleSwipeableClose}
			friction={2}
			rightThreshold={40}
			overshootRight={false}
		>
			<TouchableOpacity
				onPress={handlePress}
				activeOpacity={0.7}
				style={[styles.card, { backgroundColor: sectionBg, opacity: isStale ? 0.6 : 1 }]}
			>
				{/* Header: sport icon + key, market type, fair odds pill, EV pill */}
				<View style={styles.headerRow}>
					<View style={styles.headerLeft}>
						<SportIcon sport={market.sport_key} size={14} color={tertiaryText} />
						<Text style={[styles.sportLabel, { color: tertiaryText }]} numberOfLines={1}>
							{sportLabel}
						</Text>
						<Text style={[styles.labelDot, { color: tertiaryText }]}>•</Text>
						<Text style={[styles.marketType, { color: tertiaryText }]} numberOfLines={1}>
							{periodLabel && `${periodLabel} `}
							{marketTypeLabel}
						</Text>
					</View>
					<View style={styles.headerRight}>
						{hasLiveData ? (
							<>
								{bestBook && bestOdds !== null && (
									<View style={[styles.dataPill, { backgroundColor: sectionBg }]}>
										<Text style={[styles.dataPillLabel, { color: tertiaryText }]}>
											{formatBookName(bestBook)}
										</Text>
										<Text style={[styles.dataPillValue, { color: oddsBlue }]}>
											{formatOdds(bestOdds)}
										</Text>
									</View>
								)}
								<TouchableOpacity
									onPress={togglePill}
									activeOpacity={0.7}
									style={[styles.dataPill, { backgroundColor: showFair ? sectionBg : evBgColor }]}
								>
									{showFair ? (
										<>
											<Text style={[styles.dataPillLabel, { color: secondaryText }]}>Fair</Text>
											<Text style={[styles.dataPillValue, { color: secondaryText }]}>
												{fairOdds ? formatOdds(fairOdds) : "—"}
											</Text>
										</>
									) : (
										<Text style={[styles.dataPillValue, { color: evTextColor }]}>{evText} EV</Text>
									)}
								</TouchableOpacity>
							</>
						) : (
							<Text style={[styles.noDataText, { color: tertiaryText }]}>No live data</Text>
						)}
					</View>
				</View>

				{/* Body: Avatar + Content (EVBetCard-style but compact) */}
				<View style={styles.body}>
					<View style={styles.avatarContainer}>
						<BetAvatar
							playerName={market.player_name}
							marketKey={market.market_type}
							homeTeam={market.home_team}
							awayTeam={market.away_team}
							outcomeName={market.outcome_name}
							size={36}
							fontSize={12}
						/>
					</View>

					<View style={styles.content}>
						{/* Player name if present */}
						{market.player_name && (
							<Text style={[styles.playerName, { color: primaryText }]} numberOfLines={1}>
								{market.player_name}
							</Text>
						)}

						{/* Outcome line with point */}
						<Text style={[styles.outcomeLine, { color: primaryText }]} numberOfLines={2}>
							{toTitleCase(market.outcome_name)}
							{formattedPoint && (
								<Text style={{ color: secondaryText, fontWeight: "600" }}>{formattedPoint}</Text>
							)}
						</Text>

						{/* Matchup */}
						{market.home_team && market.away_team && (
							<Text style={[styles.matchup, { color: secondaryText }]} numberOfLines={1}>
								{market.home_team} vs {market.away_team}
							</Text>
						)}
					</View>

					{/* Freshness timer at bottom right */}
					<Text style={[styles.freshness, { color: tertiaryText }]}>
						{isStale ? "Stale • " : ""}
						{freshnessText}
					</Text>
				</View>
			</TouchableOpacity>
		</ReanimatedSwipeable>
	);
});

// ── Extracted swipe action component (fixes Rules of Hooks violation) ──

function SwipeDeleteAction({ dragX, backgroundColor }: { dragX: SharedValue<number>; backgroundColor: string }) {
	const animStyle = useAnimatedStyle(() => ({
		opacity: interpolate(dragX.value, [0, -40], [0, 1], "clamp"),
		transform: [{ scale: interpolate(dragX.value, [0, -40], [0.5, 1], "clamp") }],
	}));
	return (
		<Animated.View style={[styles.untrackAction, { backgroundColor }, animStyle]}>
			<Ionicons name="trash-outline" size={18} color="white" />
		</Animated.View>
	);
}

const styles = StyleSheet.create({
	card: {
		padding: CardPadding.compact,
		gap: Spacing.sm,
		borderRadius: Radius.lg,
	},
	headerRow: {
		flexDirection: "row",
		alignItems: "center",
		justifyContent: "space-between",
		flexWrap: "wrap",
		gap: 6,
	},
	headerLeft: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.xs,
		flexShrink: 1,
	},
	headerRight: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.xs,
	},
	sportLabel: {
		...Typography.labelSmall,
	},
	labelDot: {
		...Typography.captionSmall,
	},
	marketType: {
		...Typography.labelSmall,
		flexShrink: 1,
	},
	dataPill: {
		flexDirection: "row",
		alignItems: "center",
		paddingHorizontal: 6,
		paddingVertical: 3,
		borderRadius: Radius.full,
		gap: 3,
	},
	dataPillLabel: {
		...Typography.captionSmall,
		fontWeight: "700",
	},
	dataPillValue: {
		...Typography.captionSmall,
		fontWeight: "700",
		fontFamily: MonoFont,
	},
	noDataText: {
		...Typography.captionSmall,
		fontWeight: "500",
	},
	body: {
		flexDirection: "row",
		alignItems: "flex-start",
	},
	avatarContainer: {
		marginRight: Spacing.sm,
	},
	content: {
		flex: 1,
		gap: Spacing.xs,
		marginRight: Spacing.xs,
	},
	playerName: {
		...Typography.bodySmall,
		fontWeight: "600",
	},
	outcomeLine: {
		...Typography.captionMedium,
		fontWeight: "500",
	},
	matchup: {
		...Typography.captionMedium,
	},
	freshness: {
		...Typography.captionSmall,
		alignSelf: "flex-end",
	},
	untrackAction: {
		justifyContent: "center",
		alignItems: "center",
		width: 50,
		marginLeft: 8,
		borderRadius: Radius.lg,
	},
});
