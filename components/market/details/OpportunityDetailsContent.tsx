import { OddsHistoryChart } from "@/components/market/chart/OddsHistoryChart";
import { OpportunitySportsbookSection } from "@/components/market/details/OpportunitySportsbookSection";
import { OpportunitySummaryCard } from "@/components/market/details/OpportunitySummaryCard";
import { ListFadeOverlay } from "@/components/ui/ListFadeOverlay";
import { Spacing } from "@/constants/spacing";
import { useCardTheme } from "@/hooks/useBettingTheme";
import { type BetDetail, type BookOdds } from "@/types/betting";
import type { ChartDataPoint } from "@/types/history";
import type { calculateKelly } from "@/utils/kelly";
import React, { useState } from "react";
import { StyleSheet, View } from "react-native";
import { ScrollView } from "react-native-gesture-handler";

type KellyResult = ReturnType<typeof calculateKelly>;

interface OpportunityDetailsContentProps {
	opportunity: BetDetail;
	bestOdds: number;
	bestBook: string;
	ev: number;
	isPositive: boolean;
	booksFreshness: string | null;
	bestBookFreshness: string | null;
	kalshiFreshness: string | null;
	formattedDateTime: string;
	timeUntil: string;
	isLiveEvent: boolean;
	kellyResult: KellyResult | null;
	bookOdds: BookOdds[];
	chartData: Map<string, ChartDataPoint[]>;
	availableBooks: string[];
	bookColors: Map<string, string>;
	historyLoading: boolean;
	historyError: string | null;
	onHistoryRetry?: () => void;
}

export function OpportunityDetailsContent({
	opportunity,
	bestOdds,
	bestBook,
	ev,
	isPositive,
	booksFreshness,
	bestBookFreshness,
	kalshiFreshness,
	formattedDateTime,
	timeUntil,
	isLiveEvent,
	kellyResult,
	bookOdds,
	chartData,
	availableBooks,
	bookColors,
	historyLoading,
	historyError,
	onHistoryRetry,
}: OpportunityDetailsContentProps) {
	const { cardBg, pageBg } = useCardTheme();
	const [showFade, setShowFade] = useState(true);

	return (
		<View style={styles.scrollWrapper}>
			<ScrollView
				style={styles.scrollView}
				contentContainerStyle={styles.content}
				onScroll={(e) => {
					const { layoutMeasurement, contentOffset, contentSize } = e.nativeEvent;
					const atBottom = contentOffset.y + layoutMeasurement.height >= contentSize.height - 20;
					setShowFade(!atBottom);
				}}
				scrollEventThrottle={16}
			>
				<OpportunitySummaryCard
					opportunity={opportunity}
					bestOdds={bestOdds}
					bestBook={bestBook}
					ev={ev}
					isPositive={isPositive}
					formattedDateTime={formattedDateTime}
					timeUntil={timeUntil}
					isLiveEvent={isLiveEvent}
					kellyResult={kellyResult}
					booksFreshness={booksFreshness}
					bestBookFreshness={bestBookFreshness}
					kalshiFreshness={kalshiFreshness}
				/>

				{/* Odds History Chart */}
				<View style={[styles.chartSection, { backgroundColor: cardBg }]}>
					<OddsHistoryChart
						chartData={chartData}
						availableBooks={availableBooks}
						bookColors={bookColors}
						isLoading={historyLoading}
						error={historyError}
						onRetry={onHistoryRetry}
					/>
				</View>

				<OpportunitySportsbookSection
					bookOdds={bookOdds}
					bestOdds={bestOdds}
					fairOdds={opportunity.books_fair_odds}
					bookColors={bookColors}
				/>
			</ScrollView>
			<ListFadeOverlay color={pageBg} visible={showFade} />
		</View>
	);
}

const styles = StyleSheet.create({
	scrollWrapper: {
		flex: 1,
		position: "relative",
	},
	scrollView: {
		flex: 1,
	},
	content: {
		padding: Spacing.lg,
		paddingBottom: 40,
	},
	chartSection: {
		overflow: "hidden",
		marginBottom: Spacing.sm,
		marginHorizontal: -Spacing.lg,
	},
});
