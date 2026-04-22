import { KalshiLogo } from "@/components/ui/icons/KalshiLogo";
import { ThemedText } from "@/components/ui/ThemedText";
import { Radius, Spacing } from "@/constants/spacing";
import { MonoFont, Typography } from "@/constants/typography";
import { useCardTheme, useEVTheme, useSectionTheme } from "@/hooks/useBettingTheme";
import { type BetDetail } from "@/types/betting";
import { formatOdds } from "@/utils/odds";
import { Ionicons } from "@expo/vector-icons";
import React from "react";
import { StyleSheet, Text, View } from "react-native";

interface OpportunityValueAnalysisProps {
	opportunity: BetDetail;
	booksFreshness: string | null;
	kalshiFreshness: string | null;
}

export function OpportunityValueAnalysis({
	opportunity,
	booksFreshness,
	kalshiFreshness,
}: OpportunityValueAnalysisProps) {
	const { cardBg, secondaryText, tertiaryText } = useCardTheme();
	const evTheme = useEVTheme();
	const { background: sectionBg, border: sectionBorder } = useSectionTheme();
	return (
		<View style={[styles.eventCard, { backgroundColor: cardBg }]}>
			<ThemedText variant="titleSmall" style={styles.sectionTitle}>
				Value Analysis
			</ThemedText>
			<View style={styles.valueRow}>
				{opportunity.kalshi_fair_odds ? (
					<>
						<View style={[styles.valueCard, { backgroundColor: sectionBg, borderColor: sectionBorder }]}>
							<View style={styles.cardHeader}>
								<Text style={[styles.labelText, { color: tertiaryText }]}>Fair Value</Text>
								<View style={styles.freshnessRow}>
									{booksFreshness && (
										<Text style={[styles.freshnessText, { color: tertiaryText }]}>
											{booksFreshness}
										</Text>
									)}
								</View>
							</View>
							<View>
								<View style={styles.valueWithSigma}>
									<ThemedText variant="dataLarge" style={styles.valueText}>
										{formatOdds(opportunity.books_fair_odds)}
									</ThemedText>
									{opportunity.std > 0 && (
										<Text style={[styles.sigmaText, { color: secondaryText }]}>
											±{Math.round(opportunity.std)}
										</Text>
									)}
								</View>
								<Text style={[styles.subText, { color: tertiaryText }]}>
									{opportunity.n_books ?? opportunity.book_odds?.length ?? 0} Sportsbooks
								</Text>
							</View>
						</View>

						<View
							style={[
								styles.valueCard,
								{ backgroundColor: evTheme.positiveBg, borderColor: evTheme.positiveBg },
							]}
						>
							<View style={styles.cardHeader}>
								<KalshiLogo width={38} height={10} color={evTheme.positiveText} />
								<View style={styles.freshnessRow}>
									{kalshiFreshness && (
										<Text
											style={[
												styles.freshnessText,
												{ color: evTheme.positiveText, opacity: 0.7 },
											]}
										>
											{kalshiFreshness}
										</Text>
									)}
								</View>
							</View>
							<View>
								<ThemedText
									variant="dataLarge"
									style={[styles.valueText, { color: evTheme.positiveText }]}
								>
									{formatOdds(opportunity.kalshi_fair_odds)}
								</ThemedText>
								<Text style={[styles.subText, { color: evTheme.positiveText, opacity: 0.7 }]}>
									Prediction Market
								</Text>
							</View>
						</View>
					</>
				) : (
					<View style={[styles.consensusCard, { backgroundColor: sectionBg, borderColor: sectionBorder }]}>
						<View style={{ flex: 1 }}>
							<View style={styles.consensusHeader}>
								<Text style={[styles.consensusLabel, { color: tertiaryText }]}>
									Consensus Fair Value
								</Text>
							</View>
							<View style={styles.valueWithSigma}>
								<ThemedText variant="displayMedium">
									{formatOdds(opportunity.books_fair_odds)}
								</ThemedText>
								{opportunity.std > 0 && (
									<Text style={[styles.sigmaText, { color: secondaryText }]}>
										±{Math.round(opportunity.std)}
									</Text>
								)}
							</View>
							<ThemedText variant="captionMedium" color={tertiaryText} style={styles.consensusSubtext}>
								Derived from {opportunity.n_books ?? opportunity.book_odds?.length ?? 0} sportsbooks
							</ThemedText>
						</View>
						<Ionicons name="analytics-outline" size={32} color={tertiaryText} />
					</View>
				)}
			</View>
		</View>
	);
}

const styles = StyleSheet.create({
	eventCard: {
		padding: Spacing.lg,
		marginBottom: Spacing.sm,
		marginHorizontal: -Spacing.lg,
	},
	sectionTitle: {
		marginBottom: Spacing.lg,
		paddingHorizontal: Spacing.xs,
	},
	valueRow: {
		flexDirection: "row",
		gap: Spacing.md,
	},
	valueCard: {
		flex: 1,
		borderRadius: Radius.lg,
		padding: Spacing.md,
		justifyContent: "space-between",
	},
	cardHeader: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "flex-start",
	},
	labelText: {
		...Typography.labelSmall,
		fontWeight: "700",
	},
	freshnessRow: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.xs,
	},
	freshnessText: {
		...Typography.captionSmall,
	},
	valueText: {
		marginBottom: Spacing.xs,
		fontFamily: MonoFont,
	},
	subText: {
		...Typography.captionSmall,
	},
	valueWithSigma: {
		flexDirection: "row",
		alignItems: "baseline",
		gap: Spacing.sm,
	},
	sigmaText: {
		fontSize: 16,
		fontWeight: "700",
		fontFamily: MonoFont,
	},
	consensusCard: {
		width: "100%",
		flexDirection: "row",
		alignItems: "center",
		justifyContent: "space-between",
		borderRadius: Radius.lg,
		padding: Spacing.lg,
		minHeight: 80,
	},
	consensusHeader: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.sm,
		marginBottom: Spacing.xs,
	},
	consensusLabel: {
		...Typography.labelMedium,
		textTransform: "uppercase",
	},
	consensusSubtext: {
		marginTop: Spacing.xs,
	},
});
