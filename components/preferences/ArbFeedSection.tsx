import { Ionicons } from "@expo/vector-icons";
import React from "react";
import { StyleSheet, Text, TouchableOpacity, View, type LayoutChangeEvent } from "react-native";

import { BookPillGrid } from "@/components/common/BookPillGrid";
import { ALL_BOOKS, FRESHNESS_PRESETS } from "@/components/preferences/constants";
import { Pill } from "@/components/ui/Pill";
import { Spacing } from "@/constants/spacing";
import { Typography } from "@/constants/typography";
import { useAccentTheme, useCardTheme, useTextTheme } from "@/hooks/useBettingTheme";

interface ArbFeedSectionProps {
	freshness: number | null;
	setFreshness: (v: number | null) => void;
	books: string[];
	setBooks: React.Dispatch<React.SetStateAction<string[]>>;
	toggleBook: (b: string) => void;
	requiredBooks: string[];
	toggleRequiredBook: (b: string) => void;
	onLayout?: (e: LayoutChangeEvent) => void;
}

export function ArbFeedSection({
	freshness,
	setFreshness,
	books,
	setBooks,
	toggleBook,
	requiredBooks,
	toggleRequiredBook,
	onLayout,
}: ArbFeedSectionProps) {
	const { cardBg } = useCardTheme();
	const { aiSparkle, aiSparkleBg, oddsBlue } = useAccentTheme();
	const text = useTextTheme();

	return (
		<View style={[styles.card, { backgroundColor: cardBg }]} onLayout={onLayout}>
			<View style={styles.titleRow}>
				<View style={[styles.iconBox, { backgroundColor: aiSparkleBg }]}>
					<Ionicons name="infinite" size={16} color={aiSparkle} />
				</View>
				<Text style={{ fontSize: 15, fontWeight: "600", color: text.sectionTitle }}>Arb Feed</Text>
			</View>

			{/* Freshness */}
			<View style={styles.field}>
				<Text style={[Typography.labelSmall, { color: text.fieldLabel }]}>Freshness</Text>
				<View style={styles.pillRow}>
					{FRESHNESS_PRESETS.map((p) => (
						<Pill
							key={p.label}
							size="compact"
							label={p.label}
							selected={freshness === p.value}
							onPress={() => setFreshness(p.value)}
						/>
					))}
				</View>
			</View>

			{/* Sportsbooks */}
			<View style={styles.field}>
				<View style={styles.fieldHeader}>
					<Text style={[Typography.labelSmall, { color: text.fieldLabel }]}>Sportsbooks</Text>
					{books.length > 0 ? (
						<TouchableOpacity onPress={() => setBooks([])}>
							<Text style={[Typography.labelMedium, { color: oddsBlue }]}>Clear ({books.length})</Text>
						</TouchableOpacity>
					) : (
						<Text style={[Typography.labelMedium, { color: text.subsectionTitle }]}>All shown</Text>
					)}
				</View>
				<BookPillGrid
					books={ALL_BOOKS}
					selectedBooks={books}
					requiredBooks={requiredBooks}
					onToggle={toggleBook}
					onToggleRequired={toggleRequiredBook}
				/>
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
	field: { gap: 8 },
	fieldHeader: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
	},
	pillRow: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
});
