import { ArbitrageSummaryCard } from "@/components/arbitrage/ArbitrageSummaryCard";
import { StakeCalculator } from "@/components/arbitrage/StakeCalculator";
import { DetailEmptyState } from "@/components/common/DetailEmptyState";
import { DetailHeader } from "@/components/common/DetailHeader";
import { ListFadeOverlay } from "@/components/ui/ListFadeOverlay";
import { TimeTickProvider } from "@/contexts/TimeTickContext";
import { useCardTheme, useHighlightTheme } from "@/hooks/useBettingTheme";
import { useArbFeedStore } from "@/stores/arbFeedStore";
import { useAuthStore } from "@/stores/authStore";
import { useEventInfo } from "@/stores/eventInfoStore";
import { ArbitrageDetail, MARKET_LABELS } from "@/types/betting";
import { formatEventDateTime, formatTimeUntil, isLive } from "@/utils/time";
import { Ionicons } from "@expo/vector-icons";
import { Stack, useRouter } from "expo-router";
import { useMemo, useState } from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";

export default function ArbitrageDetailScreen() {
	const router = useRouter();
	const selectedArbId = useArbFeedStore((state) => state.selectedArbId);
	const arb = useArbFeedStore((state) => (selectedArbId ? (state.arbs.get(selectedArbId) ?? null) : null));

	if (!arb) {
		return (
			<DetailEmptyState
				title="Oops! Details not found."
				description="Arbitrage may have expired."
				headerTitle="Arbitrage Feed"
				onBack={() => router.back()}
			/>
		);
	}

	return <ArbitrageDetailContentView arb={arb} onBack={() => router.back()} />;
}

function ArbitrageDetailContentView({ arb, onBack }: { arb: ArbitrageDetail; onBack: () => void }) {
	const { profile } = useAuthStore();
	const { cardBg, pageBg } = useCardTheme();
	const { text: highlightText, background: highlightBg } = useHighlightTheme();

	// Lookup EventInfo separately
	const eventInfo = useEventInfo(arb.event_id || arb.id.split(":")[0]);
	const commenceTime = eventInfo?.commence_time ?? null;

	const isLiveEvent = commenceTime ? isLive(commenceTime) : false;
	const formattedDateTime = commenceTime ? formatEventDateTime(commenceTime) : "";
	const timeUntil = useMemo(() => (commenceTime ? formatTimeUntil(commenceTime) : ""), [commenceTime]);

	const bankroll = (profile?.preferences?.bankroll as number) || 100;
	const marketLabel = MARKET_LABELS[arb.market_key] || arb.market_key;
	const [showFade, setShowFade] = useState(true);

	return (
		<TimeTickProvider intervalMs={5000}>
			<View style={[styles.root, { backgroundColor: cardBg }]}>
				<Stack.Screen options={{ headerShown: false }} />

				<DetailHeader
					title="Arbitrage Feed"
					subtitle={(arb.sport_key || "").replace(/_/g, " ")}
					onBack={onBack}
				/>

				<View style={[styles.scrollWrapper, { backgroundColor: pageBg }]}>
					<ScrollView
						style={styles.scrollView}
						contentContainerStyle={styles.content}
						keyboardDismissMode="on-drag"
						keyboardShouldPersistTaps="handled"
						automaticallyAdjustKeyboardInsets={true}
						contentInsetAdjustmentBehavior="automatic"
						onScroll={(e) => {
							const { layoutMeasurement, contentOffset, contentSize } = e.nativeEvent;
							const atBottom = contentOffset.y + layoutMeasurement.height >= contentSize.height - 20;
							setShowFade(!atBottom);
						}}
						scrollEventThrottle={16}
					>
						<ArbitrageSummaryCard
							arb={arb}
							marketLabel={marketLabel}
							isLive={isLiveEvent}
							formattedDateTime={formattedDateTime}
							timeUntil={timeUntil}
						/>

						<StakeCalculator arb={arb} defaultStake={bankroll} />

						<View style={[styles.infoNote, { backgroundColor: highlightBg }]}>
							<Ionicons name="information-circle" size={20} color={highlightText} />
							<Text style={[styles.infoNoteText, { color: highlightText }]}>
								Place both bets before odds change.
							</Text>
						</View>
					</ScrollView>
					<ListFadeOverlay color={pageBg} visible={showFade} />
				</View>
			</View>
		</TimeTickProvider>
	);
}

const styles = StyleSheet.create({
	root: {
		flex: 1,
	},
	scrollWrapper: {
		flex: 1,
		position: "relative",
	},
	scrollView: {
		flex: 1,
	},
	content: {
		padding: 16,
		paddingBottom: 40,
	},
	infoNote: {
		flexDirection: "row",
		alignItems: "center",
		gap: 12,
		marginHorizontal: -16,
		paddingHorizontal: 16,
		paddingVertical: 16,
	},
	infoNoteText: {
		flex: 1,
		fontSize: 14,
		lineHeight: 20,
	},
});
