import { BetAvatar } from "@/components/common/BetAvatar";
import { EventTime } from "@/components/common/EventTime";
import { FreshnessText } from "@/components/common/FreshnessText";
import { Typography } from "@/constants/typography";
import { useCardTheme, useEVTheme } from "@/hooks/useBettingTheme";
import { useEventInfo } from "@/stores/eventInfoStore";
import { ArbitrageDetail } from "@/types/betting";
import { formatBookName } from "@/utils/format";
import React from "react";
import { StyleSheet, Text, View } from "react-native";

interface ArbitrageSummaryCardProps {
	arb: ArbitrageDetail;
	marketLabel: string;
	isLive: boolean;
	formattedDateTime: string;
	timeUntil: string;
}

export function ArbitrageSummaryCard({
	arb,
	marketLabel,
	isLive,
	formattedDateTime,
	timeUntil,
}: ArbitrageSummaryCardProps) {
	const eventInfo = useEventInfo(arb.event_id || arb.id.split(":")[0]);

	const { cardBg, cardBorder, primaryText, secondaryText, tertiaryText } = useCardTheme();
	const evTheme = useEVTheme();

	const heroText = arb.player_name || eventInfo?.event_title || "";
	const pointSuffix =
		arb.bet_1_point != null && arb.bet_1_point !== 0 ? ` ${arb.bet_1_point > 0 ? "+" : ""}${arb.bet_1_point}` : "";

	const bet1Iso = new Date(arb.bet_1_ts * 1000).toISOString();
	const bet2Iso = new Date(arb.bet_2_ts * 1000).toISOString();

	return (
		<View style={[styles.cardContainer, { backgroundColor: cardBg }]}>
			{/* Event Section — avatars flanking title + time */}
			<View style={styles.eventSection}>
				<View style={styles.eventAvatarSlot}>
					<BetAvatar homeTeam={eventInfo?.home_team} size={52} />
				</View>
				<View style={styles.eventCenterBlock}>
					<Text
						style={[styles.eventTitleText, { color: secondaryText }]}
						numberOfLines={2}
						ellipsizeMode="tail"
					>
						{eventInfo?.event_title}
					</Text>
					<EventTime isLive={isLive} formattedDateTime={formattedDateTime} timeUntil={timeUntil} />
				</View>
				<View style={styles.eventAvatarSlot}>
					<BetAvatar homeTeam={eventInfo?.away_team} size={52} />
				</View>
			</View>

			<View style={[styles.sectionDivider, { backgroundColor: cardBorder }]} />

			{/* Thesis Section — market meta + selection | profit pill */}
			<View style={styles.thesisSection}>
				<View style={styles.thesisHeader}>
					<Text
						style={[styles.thesisMetaText, { color: secondaryText }]}
						numberOfLines={1}
						ellipsizeMode="tail"
					>
						{marketLabel}
					</Text>
					<View style={[styles.evValuePill, { backgroundColor: evTheme.positiveBg }]}>
						<Text style={[styles.evValuePillText, { color: evTheme.positiveText }]}>
							+{arb.profit_percentage.toFixed(2)}%
						</Text>
					</View>
				</View>
				<Text style={styles.thesisText} numberOfLines={4} ellipsizeMode="tail">
					<Text style={[styles.thesisPrimaryText, { color: primaryText }]}>{heroText}</Text>
					{pointSuffix ? (
						<Text style={{ color: secondaryText, fontWeight: "600" }}>{pointSuffix}</Text>
					) : null}
				</Text>
			</View>

			{/* Per-book freshness */}
			<View style={styles.freshnessSection}>
				<View style={styles.freshnessItem}>
					<Text style={[styles.freshnessLabel, { color: tertiaryText }]}>
						{formatBookName(arb.bet_1_book)}
					</Text>
					<FreshnessText
						timestamp={bet1Iso}
						minGranularity="seconds"
						style={[styles.freshnessValue, { color: tertiaryText }]}
					/>
				</View>
				<View style={styles.freshnessItem}>
					<Text style={[styles.freshnessLabel, { color: tertiaryText }]}>
						{formatBookName(arb.bet_2_book)}
					</Text>
					<FreshnessText
						timestamp={bet2Iso}
						minGranularity="seconds"
						style={[styles.freshnessValue, { color: tertiaryText }]}
					/>
				</View>
			</View>
		</View>
	);
}

const styles = StyleSheet.create({
	cardContainer: {
		marginHorizontal: -16,
		paddingHorizontal: 16,
		paddingVertical: 16,
		marginBottom: 8,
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
		gap: 4,
		minWidth: 0,
		marginHorizontal: 8,
		overflow: "hidden",
	},
	eventTitleText: {
		...Typography.titleXSmall,
		textAlign: "center",
		width: "100%",
	},
	sectionDivider: {
		height: StyleSheet.hairlineWidth,
		marginVertical: 16,
	},
	thesisSection: {
		marginBottom: 6,
	},
	thesisContent: {
		flexDirection: "row",
		alignItems: "flex-start",
		gap: 1,
	},
	thesisHeader: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
		marginBottom: 8,
	},
	thesisLeft: {
		flex: 1,
	},
	thesisMetaText: {
		...Typography.labelLarge,
		textTransform: "uppercase",
		letterSpacing: 0.35,
	},
	thesisText: {
		...Typography.dataLarge,
		fontFamily: undefined,
		letterSpacing: -0.3,
	},
	thesisPrimaryText: {
		...Typography.dataLarge,
		fontFamily: undefined,
		letterSpacing: -0.3,
	},
	evSection: {
		flexDirection: "column",
		alignItems: "flex-end",
		gap: 4,
		flexShrink: 0,
	},
	evValuePill: {
		flexDirection: "row",
		alignItems: "center",
		gap: 4,
		borderRadius: 6,
		paddingHorizontal: 8,
		paddingVertical: 4,
		justifyContent: "center",
	},
	evValuePillText: {
		...Typography.dataMedium,
	},
	freshnessSection: {
		flexDirection: "row",
		gap: 16,
		marginTop: 12,
	},
	freshnessItem: {
		gap: 2,
	},
	freshnessLabel: {
		...Typography.labelSmall,
	},
	freshnessValue: {
		...Typography.captionSmall,
	},
});
