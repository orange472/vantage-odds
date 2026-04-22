import { Radius, Spacing } from "@/constants/spacing";
import { Typography } from "@/constants/typography";
import { useEVTheme } from "@/hooks/useBettingTheme";
import type { calculateKelly } from "@/utils/kelly";
import { Ionicons } from "@expo/vector-icons";
import React from "react";
import { StyleSheet, Text, View } from "react-native";

type KellyResult = ReturnType<typeof calculateKelly>;

const withAlpha = (hex: string, alpha: number): string => {
	if (!hex.startsWith("#") || hex.length !== 7) return hex;
	const value = Math.round(alpha * 255)
		.toString(16)
		.padStart(2, "0");
	return `${hex}${value}`;
};

interface OpportunityKellyRecommendationProps {
	kellyResult: KellyResult | null;
	isPositive: boolean;
}

export function OpportunityKellyRecommendation({ kellyResult, isPositive }: OpportunityKellyRecommendationProps) {
	const evTheme = useEVTheme();
	const warningIconBg = React.useMemo(() => withAlpha(evTheme.negativeText, 0.18), [evTheme.negativeText]);

	if (kellyResult?.isPositiveEV && isPositive) {
		return (
			<View
				style={[styles.insightCard, { backgroundColor: evTheme.positiveBg, borderColor: evTheme.positiveBg }]}
			>
				<View style={styles.labelRow}>
					<View style={[styles.kellyIconBg, { backgroundColor: evTheme.positiveBg }]}>
						<Ionicons name="calculator" size={14} color={evTheme.positiveText} />
					</View>
					<Text style={[styles.kellyLabel, { color: evTheme.positiveText }]}>Recommended Stake</Text>
				</View>
				<Text style={[styles.kellyValue, { color: evTheme.positiveText }]}>
					${kellyResult.suggestedStake.toFixed(2)}
				</Text>
				<Text style={[styles.helperText, { color: evTheme.positiveText }]}>
					Based on your bankroll and the Kelly Criterion. This is a mathematical guideline for sizing, not
					financial advice.
				</Text>
			</View>
		);
	}

	if (!isPositive) {
		return (
			<View
				style={[styles.warningCard, { backgroundColor: evTheme.negativeBg, borderColor: evTheme.negativeBg }]}
			>
				<View style={styles.labelRow}>
					<View style={[styles.warningIconBg, { backgroundColor: warningIconBg }]}>
						<Ionicons name="warning" size={14} color={evTheme.negativeText} />
					</View>
					<Text style={[styles.warningLabel, { color: evTheme.negativeText }]}>Bet Not Recommended</Text>
				</View>
				<Text style={[styles.warningText, { color: evTheme.negativeText }]}>
					This bet has a non-positive expected value based on selected sportsbooks.
				</Text>
			</View>
		);
	}

	return null;
}

const styles = StyleSheet.create({
	insightCard: {
		borderRadius: Radius.lg,
		padding: Spacing.lg,
		marginBottom: Spacing.sm,
	},
	kellyIconBg: {
		padding: Spacing.sm,
		borderRadius: Radius.md,
	},
	kellyLabel: {
		...Typography.labelSmall,
		fontWeight: "700",
	},
	kellyValue: {
		...Typography.dataXLarge,
		marginBottom: Spacing.xs,
	},
	warningCard: {
		borderRadius: Radius.lg,
		padding: Spacing.lg,
		marginBottom: Spacing.sm,
	},
	warningIconBg: {
		padding: Spacing.sm,
		borderRadius: Radius.md,
	},
	warningLabel: {
		...Typography.labelSmall,
		fontWeight: "700",
	},
	warningText: {
		...Typography.captionMedium,
		lineHeight: 15,
		opacity: 0.9,
	},
	helperText: {
		...Typography.captionSmall,
		lineHeight: 15,
		opacity: 0.7,
	},
	labelRow: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.sm,
		marginBottom: Spacing.xs,
	},
});
