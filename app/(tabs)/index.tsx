import { QuickStatsRow } from "@/components/home/QuickStatsRow";
import { TrackedMarketsSection } from "@/components/home/TrackedMarketsSection";
import { Spacing } from "@/constants/spacing";
import { TimeTickProvider } from "@/contexts/TimeTickContext";
import { useAccentTheme, useCardTheme } from "@/hooks/useBettingTheme";
import { useSportStats } from "@/hooks/useSportStats";
import { useLiveTicksStore } from "@/stores/liveTicksStore";
import * as Haptics from "expo-haptics";
import { useCallback, useState } from "react";
import { RefreshControl, ScrollView, StyleSheet } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

export default function DashboardScreen() {
	const { pageBg, cardBg } = useCardTheme();
	const { oddsBlue } = useAccentTheme();
	const requestReconnect = useLiveTicksStore((s) => s.requestReconnect);
	const { stats, isLoading: statsLoading, refetch: refetchStats } = useSportStats();

	const [refreshing, setRefreshing] = useState(false);
	const handleRefresh = useCallback(() => {
		Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
		setRefreshing(true);
		requestReconnect();
		refetchStats();
		setTimeout(() => setRefreshing(false), 1500);
	}, [requestReconnect, refetchStats]);

	return (
		<SafeAreaView style={[styles.container, { backgroundColor: cardBg }]} edges={["top"]}>
			<TimeTickProvider intervalMs={1000}>
				<QuickStatsRow stats={stats} isLoading={statsLoading} />

				<ScrollView
					style={[styles.scrollView, { backgroundColor: pageBg }]}
					contentContainerStyle={styles.content}
					refreshControl={
						<RefreshControl refreshing={refreshing} onRefresh={handleRefresh} tintColor={oddsBlue} />
					}
				>
					<TrackedMarketsSection maxVisible={3} />
				</ScrollView>
			</TimeTickProvider>
		</SafeAreaView>
	);
}

const styles = StyleSheet.create({
	container: { flex: 1 },
	scrollView: { flex: 1 },
	content: {
		paddingTop: Spacing.lg,
		paddingHorizontal: Spacing.lg,
		paddingBottom: Spacing.lg,
	},
});
