import { BetAvatar } from "@/components/common/BetAvatar";
import { EventTime } from "@/components/common/EventTime";
import { KalshiLogo } from "@/components/ui/icons/KalshiLogo";
import { Radius, Spacing } from "@/constants/spacing";
import { Typography } from "@/constants/typography";
import { useAccentTheme, useCardTheme, useEVTheme } from "@/hooks/useBettingTheme";
import { useEventInfo } from "@/stores/eventInfoStore";
import { MARKET_LABELS, PERIOD_LABELS, type BetDetail } from "@/types/betting";
import { formatBookName, toTitleCase } from "@/utils/format";
import type { calculateKelly } from "@/utils/kelly";
import { formatOdds } from "@/utils/odds";
import React from "react";
import { StyleSheet, Text, View } from "react-native";

type KellyResult = ReturnType<typeof calculateKelly>;

interface OpportunitySummaryCardProps {
	opportunity: BetDetail;
	bestOdds: number;
	bestBook: string;
	ev: number;
	isPositive: boolean;
	formattedDateTime: string;
	timeUntil: string;
	isLiveEvent: boolean;
	kellyResult: KellyResult | null;
	booksFreshness: string | null;
	bestBookFreshness: string | null;
	kalshiFreshness: string | null;
}

export function OpportunitySummaryCard({
	opportunity,
	bestOdds,
	bestBook,
	ev,
	isPositive,
	formattedDateTime,
	timeUntil,
	isLiveEvent,
	kellyResult,
	booksFreshness,
	bestBookFreshness,
	kalshiFreshness,
}: OpportunitySummaryCardProps) {
	const eventInfo = useEventInfo(opportunity.event_id || opportunity.id.split(":")[0]);

	const { oddsBlue } = useAccentTheme();
	const { cardBg, cardBorder, primaryText, secondaryText, tertiaryText, sectionBg } = useCardTheme();
	const evTheme = useEVTheme();

	const marketLabel = MARKET_LABELS[opportunity.market_key] || opportunity.market_key;
	const periodLabel = opportunity.period != null ? PERIOD_LABELS[opportunity.period] : null;
	const thesisMeta = periodLabel ? `${periodLabel} \u2022 ${marketLabel}` : marketLabel;

	const heroText = opportunity.player_name || toTitleCase(opportunity.outcome_name) || eventInfo?.event_title || "";

	const selectionParts: string[] = [];
	if (opportunity.player_name && opportunity.outcome_name) {
		selectionParts.push(toTitleCase(opportunity.outcome_name));
	}
	if (opportunity.outcome_point != null) {
		const prefix = !opportunity.player_name && opportunity.outcome_point > 0 ? "+" : "";
		selectionParts.push(`${prefix}${opportunity.outcome_point}`);
	}
	const selectionText = selectionParts.join(" ");

	const evFormatted = !isNaN(ev) ? `${ev > 0 ? "+" : ""}${ev.toFixed(2)}%` : "0%";
	const evColor = isPositive ? evTheme.positiveText : ev < 0 ? evTheme.negativeText : tertiaryText;
	const evBg = isPositive ? evTheme.positiveBg : ev < 0 ? evTheme.negativeBg : evTheme.neutralBg;

	const fairOdds = opportunity.books_fair_odds > 1 ? opportunity.books_fair_odds : null;
	const fairOddsFormatted = fairOdds ? formatOdds(fairOdds) : "--";
	const oddsFormatted = bestOdds > 1 ? formatOdds(bestOdds) : "--";
	const nBooks = opportunity.n_books ?? opportunity.book_odds?.length ?? 0;
	const hasStd = opportunity.std > 0;
	const stdText = hasStd ? `\u00B1${Math.round(opportunity.std)}` : "?";

	const kalshiOdds =
		opportunity.kalshi_fair_odds && opportunity.kalshi_fair_odds > 1 ? opportunity.kalshi_fair_odds : null;
	const kalshiFormatted = kalshiOdds ? formatOdds(kalshiOdds) : null;
	const kellyStakeText = isPositive && kellyResult ? `$${kellyResult.suggestedStake.toFixed(2)}` : "$0.00";
	const bestBookLabel = formatBookName(bestBook) || "Best Book";
	const fairLabel = "Fair Odds";
	const kalshiMeta = kalshiFreshness || "\u2014";
	const booksMeta = bestBookFreshness || "\u2014";
	const fairMeta = `${booksFreshness || "\u2014"}, ${nBooks} ${nBooks === 1 ? "book" : "books"}`;

	return (
		<View style={[styles.cardContainer, { backgroundColor: cardBg }]}>
			<View style={styles.eventSection}>
				<View style={styles.eventAvatarSlot}>
					<BetAvatar homeTeam={eventInfo?.home_team} size={52} />
				</View>
				<View style={styles.eventCenterBlock}>
					<Text style={[styles.eventTitleText, { color: secondaryText }]} numberOfLines={2}>
						{eventInfo?.event_title}
					</Text>
					<EventTime
						isLive={isLiveEvent}
						formattedDateTime={formattedDateTime}
						timeUntil={timeUntil}
						containerStyle={styles.eventTimeContainer}
					/>
				</View>
				<View style={styles.eventAvatarSlot}>
					<BetAvatar homeTeam={eventInfo?.away_team} size={52} />
				</View>
			</View>

			<View style={[styles.sectionDivider, { backgroundColor: cardBorder }]} />

			<View style={styles.thesisSection}>
				<View style={styles.thesisHeader}>
					<View style={[styles.evValuePill, { backgroundColor: sectionBg }]}>
						<Text style={[styles.labelSmallText, { color: secondaryText }]}>Stake:</Text>
						<Text style={[styles.evValuePillText, { color: secondaryText }]}>{kellyStakeText}</Text>
					</View>
					<View style={[styles.evValuePill, { backgroundColor: evBg }]}>
						<Text style={[styles.evValuePillText, { color: evColor }]}>{evFormatted}</Text>
					</View>
				</View>
				<Text style={styles.titleLargeText} numberOfLines={4}>
					<Text style={[styles.titleLargeText, { color: secondaryText }]}>{thesisMeta}</Text>
					<Text style={[styles.titleLargeText, { color: secondaryText }]}>{" \u2014 "}</Text>
					<Text style={[styles.titleLargeText, { color: secondaryText }]}>{heroText}</Text>
				</Text>
				{selectionText && <Text style={[styles.titleLargeText, { color: primaryText }]}>{selectionText}</Text>}
			</View>

			<View style={styles.metricsRow}>
				<View style={[styles.metricColumn, { borderColor: cardBorder }]}>
					<Text style={[styles.labelMediumText, { color: tertiaryText }]} numberOfLines={1}>
						{bestBookLabel}
					</Text>
					<Text style={[styles.dataLargeText, { color: oddsBlue }]} numberOfLines={1}>
						{oddsFormatted}
					</Text>
					<Text style={[styles.captionSmallText, { color: tertiaryText }]} numberOfLines={1}>
						{booksMeta}
					</Text>
				</View>

				<View style={[styles.metricColumn, { borderColor: cardBorder }]}>
					<Text style={[styles.labelMediumText, { color: tertiaryText }]} numberOfLines={1}>
						{fairLabel}
					</Text>
					<View style={styles.fairValueRow}>
						<Text style={[styles.dataLargeText, { color: primaryText }]} numberOfLines={1}>
							{fairOddsFormatted}
						</Text>
						<Text style={[styles.stdText, { color: tertiaryText }]} numberOfLines={1}>
							{stdText}
						</Text>
					</View>
					<Text style={[styles.captionSmallText, { color: tertiaryText }]} numberOfLines={1}>
						{fairMeta}
					</Text>
				</View>

				<View style={[styles.metricColumn, { borderColor: cardBorder }]}>
					<View style={styles.metricLabelRow}>
						<KalshiLogo />
					</View>
					<Text style={[styles.dataLargeText, { color: primaryText }]} numberOfLines={1}>
						{kalshiFormatted || "\u2014"}
					</Text>
					<Text style={[styles.captionSmallText, { color: tertiaryText }]} numberOfLines={1}>
						{kalshiMeta}
					</Text>
				</View>
			</View>
		</View>
	);
}

const styles = StyleSheet.create({
	cardContainer: {
		marginHorizontal: -Spacing.lg,
		paddingHorizontal: Spacing.lg,
		paddingVertical: Spacing.lg,
		marginBottom: Spacing.sm,
	},
	eventSection: {
		flexDirection: "row",
		justifyContent: "center",
		alignItems: "center",
	},
	eventAvatarSlot: {
		width: 48,
		alignItems: "center",
		justifyContent: "center",
		flexShrink: 0,
	},
	eventCenterBlock: {
		flex: 1,
		flexDirection: "column",
		justifyContent: "center",
		alignItems: "center",
		gap: Spacing.xs,
		minWidth: 0,
		marginHorizontal: Spacing.sm,
		overflow: "hidden",
	},
	eventTitleText: {
		...Typography.labelLarge,
		textAlign: "center",
		width: "100%",
	},
	eventTimeContainer: {
		maxWidth: "100%",
	},
	thesisSection: {
		marginBottom: Spacing.lg,
	},
	thesisHeader: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
		marginBottom: Spacing.sm,
	},
	thesisHeaderRight: {
		flexDirection: "row",
		gap: Spacing.xs,
	},
	sectionDivider: {
		height: StyleSheet.hairlineWidth,
		marginVertical: Spacing.lg,
	},
	metricsRow: {
		flexDirection: "row",
		flexWrap: "wrap",
		gap: Spacing.md,
	},
	metricColumn: {
		flexGrow: 1,
		flexDirection: "column",
		gap: Spacing.xxs,
		minWidth: 90,
		borderWidth: StyleSheet.hairlineWidth,
		borderRadius: Radius.md,
		paddingHorizontal: Spacing.md,
		paddingVertical: Spacing.sm,
	},
	metricLabelRow: {
		height: 16,
		justifyContent: "center",
	},
	fairValueRow: {
		flexDirection: "row",
		alignItems: "baseline",
	},
	stdText: {
		...Typography.dataMedium,
		marginLeft: Spacing.xs,
	},
	kellyRow: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
		gap: Spacing.sm,
		marginTop: Spacing.lg,
		borderRadius: Radius.md,
	},
	kellyLabel: {
		...Typography.labelMedium,
	},
	kellyPill: {
		borderRadius: Radius.sm,
		paddingHorizontal: Spacing.sm,
		paddingVertical: Spacing.xs,
	},
	kellyValue: {
		...Typography.dataMedium,
	},
	evValuePill: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.xs,
		borderRadius: Radius.sm,
		paddingHorizontal: Spacing.sm,
		paddingVertical: Spacing.xs,
		justifyContent: "center",
	},
	evValuePillText: {
		...Typography.dataMedium,
	},
	titleLargeText: {
		...Typography.titleLarge,
	},
	labelMediumText: {
		...Typography.labelMedium,
	},
	dataLargeText: {
		...Typography.dataLarge,
	},
	captionSmallText: {
		...Typography.captionSmall,
	},
	labelSmallText: {
		...Typography.labelSmall,
	},
});
