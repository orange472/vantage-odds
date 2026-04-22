import { Pill } from "@/components/ui/Pill";
import { formatBookName } from "@/utils/format";
import { StyleSheet, View } from "react-native";

interface BookPillGridProps {
	books: string[];
	selectedBooks: string[];
	requiredBooks: string[];
	onToggle: (book: string) => void;
	onToggleRequired: (book: string) => void;
}

/**
 * Shared grid of sportsbook pills with tap (select) and long-press (require).
 * Used by both BookFilter (feed dropdowns) and preference sections.
 * Always renders compact pills for a data-dense, professional look.
 */
export function BookPillGrid({
	books,
	selectedBooks,
	requiredBooks,
	onToggle,
	onToggleRequired,
}: BookPillGridProps) {
	return (
		<View style={styles.container}>
			{books.map((book) => {
				const isSelected = selectedBooks.includes(book);
				const isRequired = requiredBooks.includes(book);
				return (
					<Pill
						key={book}
						size="compact"
						label={formatBookName(book)}
						variant={isRequired ? "required" : "default"}
						selected={isSelected && !isRequired}
						onPress={() => onToggle(book)}
						onLongPress={() => onToggleRequired(book)}
					/>
				);
			})}
		</View>
	);
}

const styles = StyleSheet.create({
	container: {
		flexDirection: "row",
		flexWrap: "wrap",
		gap: 6,
	},
});
