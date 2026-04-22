import { SportsbookTable } from "@/components/market/details/SportsbookTable";
import { ThemedText } from "@/components/ui/ThemedText";
import { Spacing } from "@/constants/spacing";
import { useCardTheme } from "@/hooks/useBettingTheme";
import type { BookOdds } from "@/types/betting";
import React from "react";
import { StyleSheet, View } from "react-native";

interface OpportunitySportsbookSectionProps {
	bookOdds: BookOdds[];
	bestOdds: number;
	fairOdds: number;
	bookColors?: Map<string, string>;
}

export function OpportunitySportsbookSection({
	bookOdds,
	bestOdds,
	fairOdds,
	bookColors,
}: OpportunitySportsbookSectionProps) {
	const { cardBg } = useCardTheme();
	return (
		<View style={[styles.sectionCardFullWidth, { backgroundColor: cardBg, paddingBottom: 20 }]}>
			<ThemedText variant="titleSmall" style={styles.sectionTitle}>
				All Sportsbooks
			</ThemedText>
			<SportsbookTable bookOdds={bookOdds} bestOdds={bestOdds} fairOdds={fairOdds} bookColors={bookColors} />
		</View>
	);
}

const styles = StyleSheet.create({
	sectionCardFullWidth: {
		marginHorizontal: -Spacing.lg,
		paddingTop: Spacing.xl,
		marginBottom: Spacing.sm,
	},
	sectionTitle: {
		marginBottom: Spacing.lg,
		paddingHorizontal: Spacing.xl,
		flexShrink: 0,
	},
});
