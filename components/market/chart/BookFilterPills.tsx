import { useCardTheme } from "@/hooks/useBettingTheme";
import { memo, useCallback } from "react";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";

/** Pretty labels for book keys. */
const BOOK_LABELS: Record<string, string> = {
	fair: "Fair",
	fanduel: "FanDuel",
	draftkings: "DraftKings",
	betmgm: "BetMGM",
	caesars: "Caesars",
	pointsbet: "PointsBet",
	bet365: "Bet365",
	betrivers: "BetRivers",
	unibet: "Unibet",
	williamhill: "William Hill",
	pinnacle: "Pinnacle",
};

function getBookLabel(book: string): string {
	return BOOK_LABELS[book.toLowerCase()] ?? book;
}

interface BookFilterPillsProps {
	availableBooks: string[];
	enabledBooks: Set<string>;
	bookColors: Map<string, string>;
	onToggleBook: (book: string) => void;
}

/**
 * Inline pills for toggling book visibility on the chart.
 *
 * Features:
 * - Colored dots indicate each book's line color
 * - Filled state when book is enabled
 * - Renders as a row of pills (parent handles scrolling)
 */
export const BookFilterPills = memo(function BookFilterPills({
	availableBooks,
	enabledBooks,
	bookColors,
	onToggleBook,
}: BookFilterPillsProps) {
	const { cardBg, cardBorder, primaryText, secondaryText, tertiaryText } = useCardTheme();

	const handleToggle = useCallback((book: string) => () => onToggleBook(book), [onToggleBook]);

	if (availableBooks.length === 0) {
		return null;
	}

	return (
		<View style={styles.container}>
			{availableBooks.map((book) => {
				const isEnabled = enabledBooks.has(book);
				const color = bookColors.get(book) ?? "#6b7280";
				const isFair = book === "fair";

				return (
					<TouchableOpacity
						key={book}
						onPress={handleToggle(book)}
						style={[
							styles.bookPill,
							{
								backgroundColor: isEnabled ? `${color}20` : cardBg,
								borderColor: isEnabled ? color : cardBorder,
							},
							isFair && styles.fairPill,
						]}
					>
						<View style={[styles.colorDot, { backgroundColor: isEnabled ? color : tertiaryText }]} />
						<Text
							style={[
								styles.bookText,
								{ color: isEnabled ? primaryText : secondaryText },
								isFair && styles.fairText,
							]}
						>
							{getBookLabel(book)}
						</Text>
					</TouchableOpacity>
				);
			})}
		</View>
	);
});

const styles = StyleSheet.create({
	container: {
		flexDirection: "row",
		alignItems: "center",
		gap: 6,
	},
	bookPill: {
		flexDirection: "row",
		alignItems: "center",
		paddingHorizontal: 8,
		paddingVertical: 4,
		borderRadius: 12,
		borderWidth: 1,
		gap: 4,
	},
	fairPill: {
		borderWidth: 2,
	},
	colorDot: {
		width: 6,
		height: 6,
		borderRadius: 3,
	},
	bookText: {
		fontSize: 11,
		fontWeight: "500",
	},
	fairText: {
		fontWeight: "700",
	},
});
