import { BetAvatar } from "@/components/common/BetAvatar";
import { BetCardHeader } from "@/components/common/BetCardHeader";
import { EventTime } from "@/components/common/EventTime";
import { FreshnessText } from "@/components/common/FreshnessText";
import { OutcomePoint } from "@/components/common/OutcomePoint";
import { SwipeTrackAction } from "@/components/common/SwipeTrackAction";
import { KalshiLogo } from "@/components/ui/icons/KalshiLogo";
import { SportIcon } from "@/components/ui/icons/SportIcon";
import { HitSlop, Spacing } from "@/constants/spacing";
import { SPORTS_CONFIG } from "@/constants/sports";
import { MonoFont, Typography } from "@/constants/typography";
import { useAccentTheme, useCardTheme, useEVTheme, useIsDark, useSectionTheme } from "@/hooks/useBettingTheme";
import { type FeedLayout } from "@/hooks/useDisplayPreferences";
import { useEventInfo } from "@/stores/eventInfoStore";
import { useTrackedMarketsStore } from "@/stores/trackedMarketsStore";
import { BetDetail, MARKET_LABELS, PERIOD_LABELS } from "@/types/betting";
import { formatBookName, toTitleCase } from "@/utils/format";
import { formatOdds, formatProbability } from "@/utils/odds";
import { getEventTimeInfo } from "@/utils/time";
import * as Haptics from "expo-haptics";
import React, { memo, useCallback, useRef, useState } from "react";
import { Keyboard, Pressable, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import ReanimatedSwipeable, { type SwipeableMethods } from "react-native-gesture-handler/ReanimatedSwipeable";
import { type SharedValue } from "react-native-reanimated";

interface MarketCardProps {
	opportunity: BetDetail;
	onPress: (opportunity: BetDetail) => void;
	layout?: FeedLayout;
	updateKey?: string;
}

export const EVBetCard: React.FC<MarketCardProps> = memo(({ opportunity, onPress, layout = "compact" }) => {
	// Lookup EventInfo separately
	const eventInfo = useEventInfo(opportunity.event_id || opportunity.id.split(":")[0]);
	const isDark = useIsDark();

	// Read user-specific metrics directly from BetDetail (populated from ev_metadata)
	const ev = opportunity.user_ev ?? 0;
	const bestBook = opportunity.user_best_book ?? opportunity.best_book;
	const bestOdds = opportunity.user_best_odds || opportunity.best_odds;
	const isPositive = ev > 0;

	const hasOdds = bestOdds > 1.0;

	// Single parse for all event time info
	const { isLive: eventIsLive, timeUntil, formattedDateTime } = getEventTimeInfo(eventInfo?.commence_time ?? null);

	// Memoize press handler
	const handlePress = useCallback(() => {
		Keyboard.dismiss();
		onPress(opportunity);
	}, [onPress, opportunity]);

	// Toggle odds display between American and probability
	const [showProb, setShowProb] = useState(false);
	const toggleFormat = useCallback(() => {
		Haptics.selectionAsync();
		setShowProb((p) => !p);
	}, []);
	const fmt = showProb ? formatProbability : formatOdds;

	// Use hook-based theme colors
	const { cardBg, cardBorder, primaryText, secondaryText, tertiaryText } = useCardTheme();
	const evColors = useEVTheme();
	const { background: sectionBg } = useSectionTheme();
	const { oddsBlue, oddsBlueBg, liveRed, liveRedBg } = useAccentTheme();

	// Swipe-to-track
	const swipeableRef = useRef<SwipeableMethods>(null);
	const isTracked = useTrackedMarketsStore((s) => s.isTracked(opportunity.id));
	const trackMarket = useTrackedMarketsStore((s) => s.trackMarket);
	const untrackMarket = useTrackedMarketsStore((s) => s.untrackMarket);

	const handleSwipeWillOpen = useCallback(() => {
		Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
		if (isTracked) {
			untrackMarket(opportunity.id);
		} else {
			trackMarket(opportunity, eventInfo ?? null);
		}
		swipeableRef.current?.close();
	}, [isTracked, opportunity, eventInfo, trackMarket, untrackMarket]);

	const renderRightActions = useCallback(
		(_progress: SharedValue<number>, dragX: SharedValue<number>) => (
			<SwipeTrackAction
				dragX={dragX}
				isTracked={isTracked}
				backgroundColor={isTracked ? liveRedBg : oddsBlueBg}
				iconColor={isTracked ? liveRed : oddsBlue}
				rounded={layout === "cards"}
			/>
		),
		[oddsBlueBg, liveRedBg, isTracked, oddsBlue, liveRed, layout],
	);

	if (!hasOdds) {
		return null;
	}

	const evTextColor = isPositive ? evColors.positiveText : ev < 0 ? evColors.negativeText : evColors.neutralText;
	const evBgColor = isPositive ? evColors.positiveBg : ev < 0 ? evColors.negativeBg : evColors.neutralBg;

	// ── Card layout ─────────────────────────────────────────────
	if (layout === "cards") {
		// Number of books
		const nBooks = opportunity.n_books ?? opportunity.book_odds.length;

		// Best book freshness ISO
		const bestBookTs = opportunity.book_odds?.find((o) => o.book === bestBook)?.ts;
		const bestBookIso = bestBookTs ? new Date(bestBookTs * 1000).toISOString() : null;

		// Fair odds freshness
		const fairFreshnessIso = opportunity.oldest_book_ts
			? new Date(opportunity.oldest_book_ts * 1000).toISOString()
			: null;

		return (
			<ReanimatedSwipeable
				ref={swipeableRef}
				renderRightActions={renderRightActions}
				onSwipeableWillOpen={handleSwipeWillOpen}
				friction={2}
				rightThreshold={40}
				overshootRight={false}
			>
				<TouchableOpacity
					onPress={handlePress}
					activeOpacity={0.7}
					style={[cardStyles.card, { backgroundColor: cardBg, borderColor: cardBorder }]}
				>
					<BetCardHeader
						sportKey={opportunity.sport_key}
						marketKey={opportunity.market_key}
						period={opportunity.period}
						badge={
							<View style={[cardStyles.evPill, { backgroundColor: evBgColor }]}>
								<Text style={[cardStyles.evText, { color: evTextColor }]}>
									{hasOdds && !isNaN(ev) ? `${ev > 0 ? "+" : ""}${ev.toFixed(2)}%` : "N/A"} EV
								</Text>
							</View>
						}
					/>

					<View style={cardStyles.mainContent}>
						<View style={cardStyles.avatarContainer}>
							<BetAvatar
								playerName={opportunity.player_name}
								marketKey={opportunity.market_key}
								homeTeam={eventInfo?.home_team ?? null}
								awayTeam={eventInfo?.away_team ?? null}
								eventTitle={eventInfo?.event_title ?? ""}
								outcomeName={opportunity.outcome_name}
								size={44}
								fontSize={16}
							/>
						</View>

						<View style={cardStyles.infoContainer}>
							{opportunity.player_name && (
								<Text style={[Typography.titleSmall, { color: primaryText }]}>
									{opportunity.player_name}
								</Text>
							)}

							<Text style={[Typography.titleSmall, { color: primaryText }]}>
								{toTitleCase(opportunity.outcome_name)}
								<OutcomePoint point={opportunity.outcome_point} isDark={isDark} />
							</Text>

							<Text
								style={[Typography.bodySmall, { color: secondaryText, marginVertical: 4 }]}
								numberOfLines={2}
							>
								{eventInfo?.home_team} vs {eventInfo?.away_team}
							</Text>

							<EventTime
								isLive={eventIsLive}
								formattedDateTime={formattedDateTime}
								timeUntil={timeUntil}
							/>
						</View>
					</View>

					<View style={cardStyles.footer}>
						<Pressable onPress={toggleFormat}>
							<View style={[cardStyles.dataPill, { backgroundColor: sectionBg }]}>
								<KalshiLogo width={40} height={10} color="#21c891" />
								<Text style={[cardStyles.dataValue, { color: primaryText }]}>
									{opportunity.kalshi_fair_odds ? fmt(opportunity.kalshi_fair_odds) : "--"}
								</Text>
								{opportunity.kalshi_fair_odds ? (
									<FreshnessText
										timestamp={opportunity.kalshi_fetched_at}
										minGranularity="seconds"
										style={[cardStyles.dataFreshness, { color: tertiaryText }]}
									/>
								) : null}
							</View>
						</Pressable>

						<Pressable onPress={toggleFormat}>
							<View style={[cardStyles.dataPill, { backgroundColor: sectionBg }]}>
								<Text style={[cardStyles.dataLabel, { color: secondaryText }]}>Fair</Text>
								<Text style={[cardStyles.dataValue, { color: primaryText }]}>
									{fmt(opportunity.books_fair_odds)}
								</Text>
								{!showProb && opportunity.std > 0 && (
									<Text style={[cardStyles.dataValue, { color: secondaryText }]}>
										±{Math.round(opportunity.std)}
									</Text>
								)}
								<View style={cardStyles.row}>
									<FreshnessText
										timestamp={fairFreshnessIso}
										minGranularity="seconds"
										style={[cardStyles.dataFreshness, { color: tertiaryText }]}
									/>
									<Text style={[cardStyles.dataNumBooks, { color: tertiaryText }]}>
										, {nBooks} books
									</Text>
								</View>
							</View>
						</Pressable>

						<Pressable onPress={toggleFormat}>
							<View style={[cardStyles.dataPill, { backgroundColor: sectionBg }]}>
								<Text style={[cardStyles.dataLabel, { color: secondaryText }]}>
									{formatBookName(bestBook) || "Best"}
								</Text>
								<Text style={[cardStyles.dataValue, { color: oddsBlue }]}>
									{hasOdds ? fmt(bestOdds) : "--"}
								</Text>
								{bestBook && (
									<FreshnessText
										timestamp={bestBookIso}
										minGranularity="seconds"
										style={[cardStyles.dataFreshness, { color: tertiaryText }]}
									/>
								)}
							</View>
						</Pressable>
					</View>
				</TouchableOpacity>
			</ReanimatedSwipeable>
		);
	}

	// ── Compact layout (default) ────────────────────────────────

	// Sport label from config
	const sportLabel =
		SPORTS_CONFIG.find((s) => s.key === opportunity.sport_key)?.label || opportunity.sport_key.replace(/_/g, " ");

	// Market label with optional period prefix
	const periodPrefix =
		opportunity.period != null && PERIOD_LABELS[opportunity.period] ? `${PERIOD_LABELS[opportunity.period]} ` : "";
	const marketLabel = MARKET_LABELS[opportunity.market_key] || opportunity.market_key;

	// Build the player/selection identity string
	const selectionName = toTitleCase(opportunity.outcome_name);
	const pointSuffix =
		opportunity.outcome_point != null && opportunity.outcome_point !== 0
			? ` ${opportunity.outcome_point > 0 ? "+" : ""}${opportunity.outcome_point}`
			: "";
	const playerPrefix = opportunity.player_name ? `${opportunity.player_name} \u2014 ` : "";
	const identityText = `${playerPrefix}${selectionName}${pointSuffix}`;

	// Event time display — compact for context row
	const timeDisplay = eventIsLive ? "LIVE" : timeUntil ? timeUntil.replace("Starts in ", "") : formattedDateTime;

	// Matchup text
	const matchupText =
		eventInfo?.home_team && eventInfo?.away_team ? `${eventInfo.home_team} vs ${eventInfo.away_team}` : "";
	const contextLeft = matchupText ? `${matchupText} \u2022 ${timeDisplay}` : timeDisplay;

	// Kalshi fair odds (displayed as American like everything else)
	const hasKalshi = opportunity.kalshi_fair_odds && opportunity.kalshi_fair_odds > 1;

	// Fair odds available check
	const hasFairOdds = opportunity.books_fair_odds > 1;

	// Number of books
	const nBooks = opportunity.n_books ?? opportunity.book_odds.length;

	// Std dev display
	const stdDisplay = !showProb && opportunity.std > 0 ? `\u00B1${Math.round(opportunity.std)}` : "";

	// Freshness timestamp for the data row
	const freshnessTs = opportunity.oldest_book_ts ? new Date(opportunity.oldest_book_ts * 1000).toISOString() : null;

	return (
		<ReanimatedSwipeable
			ref={swipeableRef}
			renderRightActions={renderRightActions}
			onSwipeableWillOpen={handleSwipeWillOpen}
			friction={2}
			rightThreshold={40}
			overshootRight={false}
		>
			<TouchableOpacity
				onPress={handlePress}
				activeOpacity={0.7}
				style={[styles.card, { backgroundColor: cardBg }]}
			>
				{/* ── Row 1: Sport/Market label + EV value ── */}
				<View style={styles.topRow}>
					<View style={styles.sportLabelRow}>
						<SportIcon sport={opportunity.sport_key} size={14} color={tertiaryText} />
						<Text style={[styles.sportLabel, { color: tertiaryText }]} numberOfLines={1}>
							{sportLabel} {"\u2022"} {periodPrefix}
							{marketLabel}
						</Text>
					</View>
					<Text style={[styles.evValue, { color: evTextColor }]}>
						{hasOdds && !isNaN(ev) ? `${ev > 0 ? "+" : ""}${ev.toFixed(2)}%` : "N/A"} EV
					</Text>
				</View>

				{/* ── Rows 2-3: Identity + context | Odds + book ── */}
				<View style={styles.mainRow}>
					<View style={styles.identityCol}>
						<Text style={[styles.playerSelection, { color: primaryText }]} numberOfLines={2}>
							{identityText}
						</Text>
						<Text style={[styles.matchup, { color: secondaryText }]} numberOfLines={1}>
							{eventIsLive && <Text style={{ color: liveRed, fontWeight: "800" }}>LIVE {"\u2022"} </Text>}
							{eventIsLive ? matchupText : contextLeft}
						</Text>
					</View>
					<View style={styles.oddsCol}>
						<Pressable onPress={toggleFormat} hitSlop={HitSlop.sm}>
							<Text style={[styles.bestOdds, { color: oddsBlue }]}>{hasOdds ? fmt(bestOdds) : "--"}</Text>
						</Pressable>
						<Text style={[styles.bookName, { color: secondaryText }]} numberOfLines={1}>
							{formatBookName(bestBook)}
						</Text>
					</View>
				</View>

				{/* ── Row 4: Inline data (Kalshi, Fair, std, books) + Freshness ── */}
				<View style={styles.dataRow}>
					<View style={styles.dataPillsRow}>
						{hasKalshi && (
							<View style={styles.dataPair}>
								<KalshiLogo width={36} height={9} />
								<Pressable onPress={toggleFormat} hitSlop={HitSlop.sm}>
									<Text style={[styles.dataValueInline, { color: tertiaryText }]}>
										{fmt(opportunity.kalshi_fair_odds!)}
									</Text>
								</Pressable>
							</View>
						)}
						{hasFairOdds && (
							<View style={styles.dataPair}>
								<Text style={[styles.dataText, { color: tertiaryText }]}>Fair</Text>
								<Pressable onPress={toggleFormat} hitSlop={HitSlop.sm}>
									<Text style={[styles.dataValueInline, { color: tertiaryText }]}>
										{showProb
											? formatProbability(opportunity.books_fair_odds)
											: formatOdds(opportunity.books_fair_odds)}
									</Text>
								</Pressable>
								{stdDisplay ? (
									<Text style={[styles.dataText, { color: tertiaryText }]}>{stdDisplay}</Text>
								) : null}
								<Text style={[styles.dataText, { color: tertiaryText }]}>
									({nBooks} {nBooks === 1 ? "book" : "books"})
								</Text>
							</View>
						)}
					</View>
					<View style={styles.freshnessRow}>
						<FreshnessText
							timestamp={freshnessTs}
							minGranularity="seconds"
							style={[styles.freshness, { color: tertiaryText }]}
						/>
						{eventIsLive && <View style={[styles.liveDot, { backgroundColor: liveRed }]} />}
					</View>
				</View>
			</TouchableOpacity>
		</ReanimatedSwipeable>
	);
});

EVBetCard.displayName = "EVBetCard";

// ── Compact layout styles ───────────────────────────────────

const styles = StyleSheet.create({
	card: {
		paddingVertical: Spacing.md,
		paddingHorizontal: Spacing.lg,
		gap: Spacing.sm,
	},
	topRow: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
	},
	sportLabelRow: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.xs,
		flex: 1,
	},
	sportLabel: {
		...Typography.labelSmall,
	},
	evValue: {
		...Typography.dataMedium,
		marginLeft: Spacing.sm,
	},
	mainRow: {
		flexDirection: "row",
	},
	identityCol: {
		flex: 1,
		gap: Spacing.xxs,
		marginRight: Spacing.md,
	},
	playerSelection: {
		...Typography.titleSmall,
	},
	oddsCol: {
		alignItems: "flex-end",
		gap: Spacing.xxs,
	},
	bestOdds: {
		...Typography.dataLarge,
		textAlign: "right",
	},
	matchup: {
		...Typography.bodySmall,
	},
	bookName: {
		...Typography.captionMedium,
		textAlign: "right",
	},
	dataRow: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
	},
	dataPillsRow: {
		flex: 1,
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.md,
	},
	dataPair: {
		flexDirection: "row",
		justifyContent: "center",
		alignItems: "center",
		gap: Spacing.xs,
	},
	dataText: {
		...Typography.captionSmall,
	},
	dataValueInline: {
		...Typography.captionSmall,
		fontFamily: MonoFont,
		fontWeight: "600",
	},
	freshnessRow: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.xs,
		marginLeft: Spacing.sm,
	},
	freshness: {
		...Typography.captionSmall,
	},
	liveDot: {
		width: 6,
		height: 6,
		borderRadius: 3,
	},
});

// ── Card layout styles ──────────────────────────────────────

const cardStyles = StyleSheet.create({
	card: {
		borderRadius: 16,
		borderWidth: 1,
		overflow: "hidden",
		padding: 14,
		gap: 12,
	},
	evPill: {
		flexDirection: "row",
		alignItems: "center",
		paddingHorizontal: 10,
		paddingVertical: 5,
		borderRadius: 20,
	},
	evText: {
		...Typography.dataSmall,
	},
	mainContent: {
		flexDirection: "row",
		alignItems: "flex-start",
	},
	avatarContainer: {
		marginTop: 4,
		marginRight: 10,
	},
	infoContainer: {
		flex: 1,
		marginRight: 12,
	},
	footer: {
		flexDirection: "row",
		flexWrap: "wrap",
		gap: 4,
		marginTop: 12,
	},
	dataPill: {
		flexDirection: "row",
		alignItems: "center",
		paddingHorizontal: 11,
		paddingVertical: 5,
		borderRadius: 12,
		gap: 4,
	},
	dataLabel: {
		...Typography.labelSmall,
		letterSpacing: 0.2,
	},
	dataValue: {
		...Typography.dataSmall,
	},
	dataFreshness: {
		...Typography.captionSmall,
		marginLeft: 6,
	},
	dataNumBooks: {
		...Typography.captionSmall,
	},
	row: {
		flexDirection: "row",
	},
});

export default EVBetCard;
