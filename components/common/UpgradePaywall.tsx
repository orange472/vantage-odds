import { Radius, Spacing } from "@/constants/spacing";
import { Typography } from "@/constants/typography";
import { useAccentTheme, useCardTheme } from "@/hooks/useBettingTheme";
import { Ionicons } from "@expo/vector-icons";
import React from "react";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";

interface UpgradePaywallProps {
	onUpgrade?: () => void;
}

export function UpgradePaywall({ onUpgrade }: UpgradePaywallProps) {
	const { cardBg, cardBorder, primaryText, secondaryText, tertiaryText } = useCardTheme();
	const { aiSparkle, aiSparkleBg, upgradePurple } = useAccentTheme();

	return (
		<View style={[styles.container, { backgroundColor: cardBg, borderColor: cardBorder }]}>
			<View style={[styles.iconCircle, { backgroundColor: aiSparkleBg }]}>
				<Ionicons name="sparkles" size={32} color={aiSparkle} />
			</View>

			<Text style={[styles.title, { color: primaryText }]}>Unlock AI Analyst</Text>

			<Text style={[styles.description, { color: secondaryText }]}>
				Upgrade to Spartan Diamond to access real-time AI analysis, detailed insights, and personalized betting
				strategy.
			</Text>

			<TouchableOpacity onPress={onUpgrade} style={[styles.upgradeButton, { backgroundColor: upgradePurple }]}>
				<Text style={styles.upgradeButtonText}>Upgrade to Diamond</Text>
			</TouchableOpacity>

			<TouchableOpacity style={styles.restoreButton}>
				<Text style={[styles.restoreText, { color: tertiaryText }]}>Restore Purchases</Text>
			</TouchableOpacity>
		</View>
	);
}

const styles = StyleSheet.create({
	container: {
		flex: 1,
		justifyContent: "center",
		alignItems: "center",
		padding: Spacing.xxl,
		borderRadius: 16,
		borderWidth: 1,
	},
	iconCircle: {
		padding: Spacing.lg,
		borderRadius: Radius.full,
		marginBottom: Spacing.lg,
	},
	title: {
		...Typography.dataLarge,
		fontFamily: undefined,
		marginBottom: Spacing.sm,
		textAlign: "center",
	},
	description: {
		...Typography.bodyMedium,
		textAlign: "center",
		marginBottom: Spacing.xxl,
		lineHeight: 22,
	},
	upgradeButton: {
		paddingHorizontal: Spacing.xxxl,
		paddingVertical: Spacing.md,
		borderRadius: Radius.lg,
		width: "100%",
	},
	upgradeButtonText: {
		...Typography.titleSmall,
		color: "#fff",
		textAlign: "center",
	},
	restoreButton: {
		marginTop: Spacing.lg,
	},
	restoreText: {
		...Typography.bodyMedium,
		fontWeight: "500",
	},
});
