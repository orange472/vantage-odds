import { BetAvatar } from "@/components/common/BetAvatar";
import { BetCardHeader } from "@/components/common/BetCardHeader";
import { EventTime } from "@/components/common/EventTime";
import { SportIcon } from "@/components/ui/icons/SportIcon";
import { CardPadding, Radius, Spacing } from "@/constants/spacing";
import { SPORTS_CONFIG } from "@/constants/sports";
import { Typography } from "@/constants/typography";
import { useAccentTheme, useCardTheme, useEVTheme, useSectionTheme } from "@/hooks/useBettingTheme";
import { type FeedLayout } from "@/hooks/useDisplayPreferences";
import { useArbFeedStore } from "@/stores/arbFeedStore";
import { useEventInfo } from "@/stores/eventInfoStore";
import { ArbitrageDetail, MARKET_LABELS } from "@/types/betting";
import { formatBookName, toTitleCase } from "@/utils/format";
import { formatOdds, formatProbability } from "@/utils/odds";
import { formatFreshnessFromTs, getEventTimeInfo } from "@/utils/time";
import { useRecyclingState } from "@shopify/flash-list";
import * as Haptics from "expo-haptics";
import { router } from "expo-router";
import React, { memo, useCallback, useEffect, useState } from "react";
import { Pressable, StyleSheet, Text, TouchableOpacity, View } from "react-native";

interface ArbCardProps {
	opportunity: ArbitrageDetail;
	layout?: FeedLayout;
}

export const ArbCard: React.FC<ArbCardProps> = memo(({ opportunity, layout = "compact" }) => {
	const setSelectedArbId = useArbFeedStore((state) => state.setSelectedArbId);

	// Lookup EventInfo separately instead of merging
	const eventInfo = useEventInfo(opportunity.event_id || opportunity.id.split(":")[0]);

	const handlePress = useCallback(() => {
		setSelectedArbId(String(opportunity.id));
		router.push(`/arbitrage/${opportunity.event_id || "detail"}`);
	}, [opportunity, setSelectedArbId]);

	// Toggle odds display between American and probability
	const [showProb, setShowProb] = useState(false);
	const toggleFormat = useCallback(() => {
		Haptics.selectionAsync();
		setShowProb((p) => !p);
	}, []);
	const fmt = showProb ? formatProbability : formatOdds;

	// Theme colors
	const { cardBg, cardBorder, primaryText, secondaryText, tertiaryText, sectionBg } = useCardTheme();
	const { positiveText: profitColor, positiveBg: profitBg } = useEVTheme();
	const { oddsBlue, liveRed } = useAccentTheme();
	const { background: oddsBoxBg, border: oddsBoxBorder } = useSectionTheme();

	// Single parse for all event time info
	const { isLive: eventIsLive, timeUntil, formattedDateTime } = getEventTimeInfo(eventInfo?.commence_time ?? null);

	// Build sport + market label
	const sportLabel =
		SPORTS_CONFIG.find((s) => s.key === opportunity.sport_key)?.label || opportunity.sport_key.replace(/_/g, " ");
	const marketLabel = MARKET_LABELS[opportunity.market_key] || opportunity.market_key;

	// Build subtitle
	const eventTitle = eventInfo?.event_title ?? "";
	const displayTitle = opportunity.player_name || eventTitle;
	const timeStr = eventIsLive ? "LIVE" : timeUntil || formattedDateTime;
	const subtitle = eventTitle && timeStr ? `${eventTitle} \u2022 ${timeStr}` : eventTitle || timeStr;
	const showSubtitle = opportunity.player_name ? subtitle : timeStr;

	// Format point spread/total inline with outcome name
	const formatOutcome = (team: string, point: number | null): string => {
		const name = toTitleCase(team);
		if (point == null) return name;
		const sign = point > 0 ? "+" : "";
		return `${name} ${sign}${point}`;
	};

	// ── Card layout ─────────────────────────────────────────────
	if (layout === "cards") {
		return (
			<TouchableOpacity
				onPress={handlePress}
				activeOpacity={0.7}
				style={[cardStyles.card, { backgroundColor: cardBg, borderColor: cardBorder }]}
			>
				<BetCardHeader
					sportKey={opportunity.sport_key}
					marketKey={opportunity.market_key}
					badge={
						<View style={[cardStyles.profitPill, { backgroundColor: profitBg }]}>
							<Text style={[cardStyles.profitText, { color: profitColor }]}>
								{opportunity.profit_percentage.toFixed(2)}% Profit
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
							size={40}
							fontSize={14}
							showBothTeams={true}
						/>
					</View>
					<View style={cardStyles.infoContainer}>
						<Text style={[Typography.titleSmall, { color: primaryText }]} numberOfLines={2}>
							{displayTitle}
						</Text>
						<Text
							style={[Typography.bodySmall, { color: secondaryText, marginTop: 2, marginBottom: 4 }]}
							numberOfLines={2}
						>
							{eventInfo?.event_title}
						</Text>
						<EventTime isLive={eventIsLive} formattedDateTime={formattedDateTime} timeUntil={timeUntil} />
					</View>
				</View>

				<Pressable onPress={toggleFormat}>
					<View style={cardStyles.oddsContainer}>
						<View style={[cardStyles.oddsBox, { backgroundColor: oddsBoxBg, borderColor: oddsBoxBorder }]}>
							<Text style={[Typography.labelLarge, { color: primaryText }]} numberOfLines={1}>
								{toTitleCase(opportunity.bet_1_team)}
							</Text>
							{opportunity.bet_1_point != null && (
								<Text style={[Typography.bodySmall, { color: secondaryText }]}>
									{opportunity.bet_1_point > 0 ? "+" : ""}
									{opportunity.bet_1_point}
								</Text>
							)}
							<Text style={[cardStyles.oddsText, { color: oddsBlue }]}>
								{fmt(opportunity.bet_1_odds)}
							</Text>
							<BookFreshnessText
								book={opportunity.bet_1_book}
								timestamp={opportunity.bet_1_ts}
								style={[Typography.captionSmall, { color: tertiaryText, fontWeight: "600" }]}
							/>
						</View>

						<View style={[cardStyles.oddsBox, { backgroundColor: oddsBoxBg, borderColor: oddsBoxBorder }]}>
							<Text style={[Typography.labelLarge, { color: primaryText }]} numberOfLines={1}>
								{toTitleCase(opportunity.bet_2_team)}
							</Text>
							{opportunity.bet_2_point != null && (
								<Text style={[Typography.bodySmall, { color: secondaryText }]}>
									{opportunity.bet_2_point > 0 ? "+" : ""}
									{opportunity.bet_2_point}
								</Text>
							)}
							<Text style={[cardStyles.oddsText, { color: oddsBlue }]}>
								{fmt(opportunity.bet_2_odds)}
							</Text>
							<BookFreshnessText
								book={opportunity.bet_2_book}
								timestamp={opportunity.bet_2_ts}
								style={[Typography.captionSmall, { color: tertiaryText, fontWeight: "600" }]}
							/>
						</View>
					</View>
				</Pressable>
			</TouchableOpacity>
		);
	}

	// ── Compact layout (default) ────────────────────────────────

	return (
		<TouchableOpacity onPress={handlePress} activeOpacity={0.7} style={[styles.card, { backgroundColor: cardBg }]}>
			{/* Row 1: Sport/Market label + Profit % */}
			<View style={styles.topRow}>
				<View style={styles.sportMarketLabelRow}>
					<SportIcon sport={opportunity.sport_key} size={14} />
					<Text style={[Typography.labelSmall, { color: tertiaryText }]} numberOfLines={1}>
						{sportLabel} {"\u2022"} {marketLabel}
					</Text>
				</View>
				<Text style={[Typography.dataMedium, styles.profitCompactText, { color: profitColor }]}>
					{opportunity.profit_percentage.toFixed(2)}% Profit
				</Text>
			</View>

			{/* Row 2: Event title */}
			<Text style={[Typography.titleSmall, { color: primaryText }]} numberOfLines={2}>
				{displayTitle}
			</Text>

			{/* Row 3: Subtitle (matchup + time) with LIVE indicator */}
			{showSubtitle ? (
				<Text style={[Typography.bodySmall, { color: secondaryText }]} numberOfLines={1}>
					{eventIsLive && <Text style={{ color: liveRed, fontWeight: "800" }}>LIVE {"\u2022"} </Text>}
					{eventIsLive
						? opportunity.player_name
							? eventTitle
							: eventTitle
								? `${eventTitle}`
								: ""
						: showSubtitle}
				</Text>
			) : null}

			{/* Row 4-5: Inline bet data rows */}
			<View style={[styles.betsContainer, { backgroundColor: sectionBg }]}>
				<BetRow
					outcome={formatOutcome(opportunity.bet_1_team, opportunity.bet_1_point)}
					odds={fmt(opportunity.bet_1_odds)}
					book={opportunity.bet_1_book}
					timestamp={opportunity.bet_1_ts}
					oddsColor={oddsBlue}
					primaryText={primaryText}
					secondaryText={secondaryText}
					tertiaryText={tertiaryText}
					onToggle={toggleFormat}
				/>
				<View style={[styles.betsDivider, { backgroundColor: cardBorder }]} />
				<BetRow
					outcome={formatOutcome(opportunity.bet_2_team, opportunity.bet_2_point)}
					odds={fmt(opportunity.bet_2_odds)}
					book={opportunity.bet_2_book}
					timestamp={opportunity.bet_2_ts}
					oddsColor={oddsBlue}
					primaryText={primaryText}
					secondaryText={secondaryText}
					tertiaryText={tertiaryText}
					onToggle={toggleFormat}
				/>
			</View>
		</TouchableOpacity>
	);
});

ArbCard.displayName = "ArbCard";

// ── Inline bet row ───────────────────────────────────────────

interface BetRowProps {
	outcome: string;
	odds: string;
	book: string;
	timestamp: number;
	oddsColor: string;
	primaryText: string;
	secondaryText: string;
	tertiaryText: string;
	onToggle: () => void;
}

const BetRow = memo(function BetRow({
	outcome,
	odds,
	book,
	timestamp,
	oddsColor,
	primaryText,
	secondaryText,
	tertiaryText,
	onToggle,
}: BetRowProps) {
	return (
		<View style={styles.bookOddsRow}>
			<Text style={[Typography.labelLarge, styles.outcomeText, { color: primaryText }]} numberOfLines={2}>
				{outcome}
			</Text>
			<Pressable onPress={onToggle} hitSlop={8} style={styles.oddsCol}>
				<Text style={[Typography.dataMedium, { color: oddsColor }]}>{odds}</Text>
			</Pressable>
			<Text style={[Typography.captionMedium, styles.bookCol, { color: secondaryText }]} numberOfLines={2}>
				{formatBookName(book)}
			</Text>
			<FreshnessLabel
				timestamp={timestamp}
				style={[Typography.captionSmall, styles.freshnessCol, { color: tertiaryText }]}
			/>
		</View>
	);
});

// ── Freshness label with per-card timer ──────────────────────

const FreshnessLabel = memo(function FreshnessLabel({
	timestamp,
	style,
}: {
	timestamp: number;
	style?: import("react-native").TextStyle | import("react-native").TextStyle[];
}) {
	const [label, setLabel] = useRecyclingState(() => formatFreshnessFromTs(timestamp), [timestamp]);

	useEffect(() => {
		setLabel(formatFreshnessFromTs(timestamp));

		const id = setInterval(() => {
			setLabel(formatFreshnessFromTs(timestamp));
		}, 1000);

		return () => clearInterval(id);
	}, [timestamp, setLabel]);

	return (
		<Text style={style} numberOfLines={1}>
			{label}
		</Text>
	);
});

// ── Book + Freshness for card layout ─────────────────────────

const BookFreshnessText = memo(function BookFreshnessText({
	book,
	timestamp,
	style,
}: {
	book: string;
	timestamp: number;
	style?: import("react-native").TextStyle | import("react-native").TextStyle[];
}) {
	const [label, setLabel] = useRecyclingState(
		() => `${formatBookName(book)} (${formatFreshnessFromTs(timestamp)})`,
		[book, timestamp],
	);

	useEffect(() => {
		setLabel(`${formatBookName(book)} (${formatFreshnessFromTs(timestamp)})`);

		const id = setInterval(() => {
			setLabel(`${formatBookName(book)} (${formatFreshnessFromTs(timestamp)})`);
		}, 1000);

		return () => clearInterval(id);
	}, [book, timestamp, setLabel]);

	return (
		<Text style={style} numberOfLines={1}>
			{label}
		</Text>
	);
});

// ── Compact layout styles ───────────────────────────────────

const styles = StyleSheet.create({
	card: {
		paddingHorizontal: Spacing.lg,
		paddingVertical: Spacing.md,
		gap: Spacing.xs,
	},
	topRow: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
	},
	sportMarketLabelRow: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.xs,
	},
	profitCompactText: {
		fontWeight: "800",
	},
	betsContainer: {
		borderRadius: Radius.md,
		paddingHorizontal: Spacing.md,
		paddingVertical: Spacing.sm,
		gap: Spacing.sm,
		marginTop: Spacing.md,
	},
	betsDivider: {
		height: StyleSheet.hairlineWidth,
		marginVertical: Spacing.xxs,
	},
	bookOddsRow: {
		flexDirection: "row",
		alignItems: "flex-start",
		gap: Spacing.md,
		minHeight: 24,
		paddingVertical: Spacing.xxs,
	},
	outcomeText: {
		flex: 1,
	},
	oddsCol: {
		width: 60,
		textAlign: "right",
	},
	bookCol: {
		width: 80,
		textAlign: "right",
	},
	freshnessCol: {
		width: 30,
		textAlign: "right",
	},
});

// ── Card layout styles ──────────────────────────────────────

const cardStyles = StyleSheet.create({
	card: {
		borderRadius: 16,
		borderWidth: 1,
		overflow: "hidden",
		padding: CardPadding.card,
		gap: Spacing.md,
	},
	profitPill: {
		paddingHorizontal: 10,
		paddingVertical: 5,
		borderRadius: Radius.xl,
	},
	profitText: {
		...Typography.dataSmall,
		fontWeight: "800",
	},
	mainContent: {
		flexDirection: "row",
		alignItems: "flex-start",
	},
	avatarContainer: {
		marginTop: Spacing.xs,
		marginRight: Spacing.md,
	},
	infoContainer: {
		flex: 1,
	},
	oddsContainer: {
		flexDirection: "row",
		gap: Spacing.sm,
		marginTop: Spacing.xs,
	},
	oddsBox: {
		flex: 1,
		padding: Spacing.md,
		borderRadius: Radius.md,
		borderWidth: 1,
	},
	oddsText: {
		...Typography.dataLarge,
		marginTop: Spacing.xxs,
		marginBottom: Spacing.xxs,
	},
});

export default ArbCard;
