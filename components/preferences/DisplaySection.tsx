import { Ionicons } from "@expo/vector-icons";
import React from "react";
import { StyleSheet, Text, View, type LayoutChangeEvent } from "react-native";

import { Pill } from "@/components/ui/Pill";
import { Spacing } from "@/constants/spacing";
import { type FeedLayout } from "@/hooks/useDisplayPreferences";
import { useAccentTheme, useCardTheme, useTextTheme } from "@/hooks/useBettingTheme";

interface DisplaySectionProps {
	feedLayout: FeedLayout;
	setFeedLayout: (v: FeedLayout) => void;
	onLayout?: (e: LayoutChangeEvent) => void;
}

export function DisplaySection({ feedLayout, setFeedLayout, onLayout }: DisplaySectionProps) {
	const { cardBg } = useCardTheme();
	const { oddsBlueBg, oddsBlue } = useAccentTheme();
	const text = useTextTheme();

	return (
		<View style={[styles.card, { backgroundColor: cardBg }]} onLayout={onLayout}>
			<View style={styles.titleRow}>
				<View style={[styles.iconBox, { backgroundColor: oddsBlueBg }]}>
					<Ionicons name="grid-outline" size={16} color={oddsBlue} />
				</View>
				<Text style={[styles.title, { color: text.sectionTitle }]}>Display</Text>
			</View>

			<View style={styles.field}>
				<Text style={[styles.fieldLabel, { color: text.fieldLabel }]}>Feed Layout</Text>
				<View style={styles.pillRow}>
					<Pill
						label="Compact"
						selected={feedLayout === "compact"}
						onPress={() => setFeedLayout("compact")}
					/>
					<Pill label="Cards" selected={feedLayout === "cards"} onPress={() => setFeedLayout("cards")} />
				</View>
			</View>
		</View>
	);
}

const styles = StyleSheet.create({
	card: { gap: Spacing.lg, padding: Spacing.lg },
	titleRow: { flexDirection: "row", alignItems: "center", gap: 10 },
	iconBox: {
		width: 32,
		height: 32,
		borderRadius: 999,
		alignItems: "center",
		justifyContent: "center",
	},
	title: { fontSize: 15, fontWeight: "600" },
	field: { gap: 8 },
	fieldLabel: {
		fontSize: 11,
		fontWeight: "600",
		letterSpacing: 0.5,
		textTransform: "uppercase",
	},
	pillRow: {
		flexDirection: "row",
		gap: Spacing.sm,
	},
});
