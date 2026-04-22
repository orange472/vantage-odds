import { BookPillGrid } from "@/components/common/BookPillGrid";
import { useAccentTheme, useCardTheme, useSectionTheme } from "@/hooks/useBettingTheme";
import { selectHasPendingArbBooks, selectHasPendingBooks, useFilterStore } from "@/stores/filterStore";
import { Ionicons } from "@expo/vector-icons";
import React, { useState } from "react";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";

interface BookFilterProps {
	availableBooks?: string[];
	feed?: "market" | "arb";
}

/** Collapsible hint legend with chevron indicator. */
function HintToggle({
	tapHint,
	requireHint,
	tapColor,
	requireColor,
	textColor,
}: {
	tapHint: string;
	requireHint: string;
	tapColor: string;
	requireColor: string;
	textColor: string;
}) {
	const [open, setOpen] = useState(false);
	return (
		<View>
			<TouchableOpacity onPress={() => setOpen((v) => !v)} activeOpacity={0.7} style={styles.hintToggle}>
				<Text style={{ fontSize: 12, fontWeight: "400", letterSpacing: 0.1, color: textColor }}>Hint</Text>
				<Ionicons name={open ? "chevron-up" : "chevron-down"} size={14} color={textColor} />
			</TouchableOpacity>
			{open && (
				<View style={styles.legend}>
					<View style={styles.legendRow}>
						<View style={[styles.legendDot, { backgroundColor: tapColor }]} />
						<Text style={[styles.legendText, { fontSize: 11, lineHeight: 15 }, { color: textColor }]}>{tapHint}</Text>
					</View>
					<View style={styles.legendRow}>
						<View style={[styles.legendDot, { backgroundColor: requireColor }]} />
						<Text style={[styles.legendText, { fontSize: 11, lineHeight: 15 }, { color: textColor }]}>{requireHint}</Text>
					</View>
				</View>
			)}
		</View>
	);
}

/**
 * Sportsbook filter component with compact pill design.
 * Both feeds use the staged/applied confirmation pattern with Reset/Apply buttons.
 *
 * Uses `allAvailableBooks` from the filter store by default so that server-side
 * book filtering doesn't shrink the dropdown to only the user's current selection.
 * The `availableBooks` prop can override this for cases that need custom lists.
 */
export function BookFilter({ availableBooks: availableBooksProp, feed = "market" }: BookFilterProps) {
	const store = useFilterStore();
	const storeBooks = useFilterStore((s) => s.allAvailableBooks);
	const availableBooks = availableBooksProp ?? storeBooks;
	const { cardBorder, tertiaryText, secondaryText } = useCardTheme();
	const { oddsBlue, tierGoldText: requiredColor } = useAccentTheme();
	const { background: sectionBg } = useSectionTheme();

	// Select state based on feed
	const selectedBooks = feed === "arb" ? store.arbStagedBooks : store.stagedBooks;
	const requiredBooks = feed === "arb" ? store.arbStagedRequiredBooks : store.stagedRequiredBooks;
	const toggleBook = feed === "arb" ? store.toggleArbStagedBook : store.toggleStagedBook;
	const toggleRequired = feed === "arb" ? store.toggleArbStagedRequiredBook : store.toggleStagedRequiredBook;
	const resetBooks = feed === "arb" ? store.resetArbBookFilter : store.resetBookFilter;
	const applyBooks = feed === "arb" ? store.applyArbBookFilter : store.applyBookFilter;
	const hasPending = useFilterStore(feed === "arb" ? selectHasPendingArbBooks : selectHasPendingBooks);

	const tapHint =
		feed === "arb"
			? "Tap to filter. Only arbs with at least one selected book are shown."
			: "Tap to filter. Only markets with at least one selected book are shown.";
	const requireHint =
		feed === "arb"
			? "Long press to require. Only arbs between all required books are shown."
			: "Long press to require. Only markets with every required book are shown.";

	return (
		<View style={styles.container}>
			{/* Header */}
			<View style={styles.header}>
				<Text style={{ fontSize: 12, fontWeight: "500", letterSpacing: 0.1, color: tertiaryText }}>Sportsbooks</Text>
			</View>

			{/* Books - Compact Pills */}
			{availableBooks.length > 0 ? (
				<View style={styles.bodyContainer}>
					<BookPillGrid
						books={availableBooks}
						selectedBooks={selectedBooks}
						requiredBooks={requiredBooks}
						onToggle={toggleBook}
						onToggleRequired={toggleRequired}
					/>

					{/* Collapsible hint legend */}
					<HintToggle
						tapHint={tapHint}
						requireHint={requireHint}
						tapColor={oddsBlue}
						requireColor={requiredColor}
						textColor={tertiaryText}
					/>
				</View>
			) : (
				<Text style={{ fontSize: 12, fontStyle: "italic", color: tertiaryText }}>No sportsbooks available.</Text>
			)}

			{/* Action buttons */}
			<View style={[styles.divider, { backgroundColor: cardBorder }]} />
			<View style={styles.actions}>
				<TouchableOpacity
					onPress={resetBooks}
					activeOpacity={0.7}
					style={[styles.actionBtn, { backgroundColor: sectionBg, borderColor: cardBorder }]}
				>
					<Text style={[{ fontSize: 13, fontWeight: "500" }, { color: secondaryText }]}>Reset</Text>
				</TouchableOpacity>

				<TouchableOpacity
					onPress={applyBooks}
					activeOpacity={0.7}
					disabled={!hasPending}
					style={[
						styles.actionBtn,
						{
							backgroundColor: hasPending ? oddsBlue : sectionBg,
							borderColor: hasPending ? oddsBlue : cardBorder,
							opacity: hasPending ? 1 : 0.5,
						},
					]}
				>
					<Text
						style={[
							{ fontSize: 13, fontWeight: "500" },
							{ color: hasPending ? "#fff" : secondaryText, fontWeight: hasPending ? "700" : "500" },
						]}
					>
						Apply
					</Text>
				</TouchableOpacity>
			</View>
		</View>
	);
}

const styles = StyleSheet.create({
	container: {
		gap: 10,
	},
	header: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
	},
	bodyContainer: {
		flexDirection: "column",
		gap: 12,
	},
	hintToggle: {
		flexDirection: "row",
		alignItems: "center",
		alignSelf: "flex-start",
		gap: 4,
	},
	legend: {
		gap: 4,
		marginTop: 6,
	},
	legendRow: {
		flexDirection: "row",
		alignItems: "flex-start",
		gap: 6,
	},
	legendDot: {
		width: 7,
		height: 7,
		borderRadius: 3.5,
		marginTop: 4,
	},
	legendText: {
		flex: 1,
	},
	divider: {
		height: 1,
		marginVertical: 8,
	},
	actions: {
		flexDirection: "row",
		justifyContent: "flex-end",
		gap: 8,
	},
	actionBtn: {
		paddingHorizontal: 16,
		paddingVertical: 8,
		borderRadius: 8,
		borderWidth: 1,
	},
});
