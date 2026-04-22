import { BookmakerLogo } from "@/components/common/BookmakerLogo";
import { Spacing } from "@/constants/spacing";
import { MonoFont, Typography } from "@/constants/typography";
import { useAccentTheme, useCardTheme, useEVTheme, useHighlightTheme, useSectionTheme } from "@/hooks/useBettingTheme";
import { useTimeAgo } from "@/hooks/useTimeAgo";
import type { BookOdds } from "@/types/betting";
import { formatBookName } from "@/utils/format";
import { formatOdds } from "@/utils/odds";
import React, { memo, useMemo } from "react";
import { StyleSheet, Text, View } from "react-native";

interface SportsbookTableProps {
	bookOdds: BookOdds[];
	bestOdds: number;
	fairOdds: number;
	bookColors?: Map<string, string>;
}

export const SportsbookTable = memo(function SportsbookTable({
	bookOdds,
	bestOdds,
	fairOdds,
	bookColors,
}: SportsbookTableProps) {
	const sortedBooks = useMemo(
		() =>
			[...bookOdds].sort((a, b) => {
				const evA = (a.odds / fairOdds - 1) * 100;
				const evB = (b.odds / fairOdds - 1) * 100;
				return evB - evA;
			}),
		[bookOdds, fairOdds],
	);

	return (
		<View>
			{sortedBooks.map((book, idx) => (
				<BookRow
					key={book.book}
					book={book}
					bestOdds={bestOdds}
					fairOdds={fairOdds}
					isLast={idx === sortedBooks.length - 1}
					chartColor={bookColors?.get(book.book)}
				/>
			))}
		</View>
	);
});

/** Individual book row with timestamp hook */
const BookRow = memo(function BookRow({
	book,
	bestOdds,
	fairOdds,
	isLast,
	chartColor,
}: {
	book: BookOdds;
	bestOdds: number;
	fairOdds: number;
	isLast: boolean;
	chartColor?: string;
}) {
	const { primaryText, secondaryText } = useCardTheme();
	const { background: highlightBg } = useHighlightTheme();
	const { oddsBlue } = useAccentTheme();
	const { positiveText, negativeText, neutralText } = useEVTheme();
	const { border: sectionBorder } = useSectionTheme();

	const isBest = book.odds === bestOdds;
	const ev = (book.odds / fairOdds - 1) * 100;
	const evColor = !isNaN(ev) ? (ev > 0 ? positiveText : ev < 0 ? negativeText : neutralText) : secondaryText;

	// Convert epoch timestamp to ISO string for useTimeAgo
	const isoTimestamp = book.ts > 0 ? new Date(book.ts * 1000).toISOString() : null;
	const timeAgo = useTimeAgo(isoTimestamp, { minGranularity: "seconds" });

	return (
		<View
			style={[
				styles.row,
				{
					borderBottomColor: sectionBorder,
					borderBottomWidth: isLast ? 0 : 1,
					backgroundColor: isBest ? highlightBg : undefined,
				},
			]}
		>
			<View style={styles.bookInfo}>
				{chartColor && <View style={[styles.chartDot, { backgroundColor: chartColor }]} />}
				<BookmakerLogo bookKey={book.book} size={24} />
				<View>
					<Text
						style={[
							styles.bookName,
							{
								color: isBest ? oddsBlue : primaryText,
								opacity: isBest ? 1 : 0.85,
							},
						]}
					>
						{formatBookName(book.book)}
					</Text>
					{timeAgo && <Text style={[styles.timestampText, { color: secondaryText }]}>{timeAgo}</Text>}
				</View>
			</View>

			<View style={styles.oddsInfo}>
				<Text style={[styles.oddsText, { color: isBest ? oddsBlue : primaryText }]}>
					{formatOdds(book.odds)}
				</Text>
				<Text style={[styles.evText, { color: evColor }]}>
					{!isNaN(ev) ? `${ev > 0 ? "+" : ""}${ev.toFixed(2)}% EV` : "N/A EV"}
				</Text>
			</View>
		</View>
	);
});

const styles = StyleSheet.create({
	row: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
		padding: Spacing.lg,
	},
	bookInfo: {
		flex: 1,
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.md,
	},
	bookName: {
		...Typography.labelLarge,
		fontWeight: "700",
	},
	oddsInfo: {
		alignItems: "flex-end",
	},
	oddsText: {
		...Typography.titleSmall,
		fontFamily: MonoFont,
	},
	evText: {
		...Typography.captionSmall,
		fontWeight: "600",
		fontFamily: MonoFont,
	},
	chartDot: {
		width: 10,
		height: 10,
		borderRadius: 5,
	},
	timestampText: {
		...Typography.captionSmall,
		marginTop: Spacing.xxs,
	},
});
