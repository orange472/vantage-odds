import { DetailHeader } from "@/components/common/DetailHeader";
import { CardPadding, Radius, Spacing } from "@/constants/spacing";
import { Typography } from "@/constants/typography";
import { useAccentTheme, useCardTheme } from "@/hooks/useBettingTheme";
import { Ionicons } from "@expo/vector-icons";
import { Stack } from "expo-router";
import React from "react";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";

interface DetailEmptyStateProps {
	title: string;
	description: string;
	headerTitle: string;
	onBack: () => void;
}

export function DetailEmptyState({ title, description, headerTitle, onBack }: DetailEmptyStateProps) {
	const { sectionBg, cardBg, pageBg, primaryText, secondaryText, tertiaryText } = useCardTheme();
	const { oddsBlue } = useAccentTheme();

	return (
		<View style={{ flex: 1, backgroundColor: cardBg }}>
			<Stack.Screen options={{ headerShown: false }} />

			<DetailHeader title={headerTitle} subtitle="Not Available" onBack={onBack} />

			<View style={[styles.content, { backgroundColor: pageBg }]}>
				<View style={styles.topSpacer} />

				<View style={{ alignItems: "center", width: "100%" }}>
					<View style={[styles.iconWrap, { backgroundColor: sectionBg }]}>
						<Ionicons name="search-outline" size={48} color={tertiaryText} />
					</View>
					<Text style={[styles.title, { color: primaryText }]}>{title}</Text>
					<Text style={[styles.subtitle, { color: secondaryText }]}>{description}</Text>
					<TouchableOpacity style={[styles.button, { backgroundColor: oddsBlue }]} onPress={onBack}>
						<Ionicons name="arrow-back" size={18} color="white" />
						<Text style={styles.buttonText}>Go Back</Text>
					</TouchableOpacity>
				</View>

				<View style={styles.bottomSpacer} />
			</View>
		</View>
	);
}

const styles = StyleSheet.create({
	content: {
		flex: 1,
		// Using flex spacers for optical centering
		alignItems: "center",
		paddingHorizontal: 40,
	},
	topSpacer: {
		flex: 1,
	},
	bottomSpacer: {
		flex: 1.3,
	},
	iconWrap: {
		width: 96,
		height: 96,
		borderRadius: 48,
		justifyContent: "center",
		alignItems: "center",
		marginBottom: Spacing.xxl,
	},
	title: {
		...Typography.dataLarge,
		fontFamily: undefined,
		marginBottom: Spacing.sm,
	},
	subtitle: {
		...Typography.bodyMedium,
		textAlign: "center",
		marginBottom: Spacing.xxl,
	},
	button: {
		flexDirection: "row",
		alignItems: "center",
		paddingHorizontal: Spacing.xxl,
		paddingVertical: CardPadding.card,
		borderRadius: Radius.lg,
		gap: Spacing.sm,
	},
	buttonText: {
		...Typography.titleSmall,
		fontWeight: "600",
		color: "white",
	},
});
