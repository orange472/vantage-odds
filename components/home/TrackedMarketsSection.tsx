import { ThemedText } from "@/components/ui/ThemedText";
import { useAccentTheme, useCardTheme, useSectionTheme } from "@/hooks/useBettingTheme";
import { useLiveTicksStore } from "@/stores/liveTicksStore";
import { useMarketFeedStore } from "@/stores/marketFeedStore";
import { TrackedMarket, useTrackedMarketsStore } from "@/stores/trackedMarketsStore";
import { Ionicons } from "@expo/vector-icons";
import { useRouter } from "expo-router";
import { memo, useCallback } from "react";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { TrackedMarketCard } from "./TrackedMarketCard";

interface TrackedMarketsSectionProps {
	maxVisible?: number;
}

export const TrackedMarketsSection = memo(function TrackedMarketsSection({
	maxVisible = 3,
}: TrackedMarketsSectionProps) {
	const router = useRouter();
	const markets = useTrackedMarketsStore((s) => s.markets);
	const untrackMarket = useTrackedMarketsStore((s) => s.untrackMarket);
	const setSelectedOpportunityId = useMarketFeedStore((s) => s.setSelectedOpportunityId);

	const { primaryText, secondaryText, tertiaryText, cardBg } = useCardTheme();
	const { oddsBlue, oddsBlueBg, warningAmber } = useAccentTheme();
	const { background: sectionBg } = useSectionTheme();
	const connectionStatus = useLiveTicksStore((s) => s.connectionStatus);

	const marketList = Object.values(markets);
	const visibleMarkets = marketList.slice(0, maxVisible);
	const hasMore = marketList.length > maxVisible;
	const count = marketList.length;

	const handlePress = useCallback(
		(market: TrackedMarket) => {
			setSelectedOpportunityId(market.bet_id);
			router.push("/market/[id]?from=tracked");
		},
		[setSelectedOpportunityId, router],
	);

	const handleSeeAll = useCallback(() => {
		router.push("/tracked");
	}, [router]);

	if (count === 0) {
		return (
			<View style={styles.container}>
				<View style={styles.header}>
					<View style={styles.titleRow}>
						<View style={[styles.titleIconCircle, { backgroundColor: oddsBlueBg }]}>
							<Ionicons name="bookmark-outline" size={16} color={oddsBlue} />
						</View>
						<Text style={[styles.title, { color: primaryText }]}>Tracked Markets</Text>
					</View>
				</View>

				<View style={[styles.emptyCard, { backgroundColor: sectionBg }]}>
					<Ionicons name="bookmark-outline" size={28} color={secondaryText} />
					<ThemedText variant="labelLarge" color={secondaryText}>
						No tracked markets
					</ThemedText>
					<ThemedText variant="captionMedium" color={tertiaryText} style={styles.emptyDescription}>
						Tap the bookmark icon on any market to track it here
					</ThemedText>
					<TouchableOpacity onPress={() => router.push("/(tabs)/market")} style={styles.browseCta}>
						<Text style={[styles.browseCtaText, { color: oddsBlue }]}>Browse Markets</Text>
						<Ionicons name="arrow-forward" size={14} color={oddsBlue} />
					</TouchableOpacity>
				</View>
			</View>
		);
	}

	return (
		<View style={styles.container}>
			<View style={styles.header}>
				<View style={styles.titleRow}>
					<View style={[styles.titleIconCircle, { backgroundColor: oddsBlueBg }]}>
						<Ionicons name="bookmark" size={16} color={oddsBlue} />
					</View>
					<Text style={[styles.title, { color: primaryText }]}>Tracked Markets</Text>
					<View style={[styles.countBadge, { backgroundColor: primaryText }]}>
						<Text style={[styles.countText, { color: cardBg }]}>{count}</Text>
					</View>
					{connectionStatus === "error" && (
						<View style={styles.offlineIndicator}>
							<Ionicons name="cloud-offline-outline" size={18} color={warningAmber} />
						</View>
					)}
				</View>

				{hasMore && (
					<TouchableOpacity onPress={handleSeeAll} style={styles.seeAllButton}>
						<Text style={[styles.seeAllText, { color: oddsBlue }]}>See All</Text>
						<Ionicons name="chevron-forward" size={16} color={oddsBlue} />
					</TouchableOpacity>
				)}
			</View>

			<View style={styles.list}>
				{visibleMarkets.map((market) => (
					<TrackedMarketCard
						key={market.bet_id}
						market={market}
						onPress={() => handlePress(market)}
						onUntrack={() => untrackMarket(market.bet_id)}
					/>
				))}
			</View>
		</View>
	);
});

const styles = StyleSheet.create({
	container: {
		marginBottom: 24,
	},
	header: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
		marginBottom: 12,
	},
	titleRow: {
		flexDirection: "row",
		alignItems: "center",
		gap: 10,
	},
	titleIconCircle: {
		width: 32,
		height: 32,
		borderRadius: 8,
		alignItems: "center",
		justifyContent: "center",
	},
	title: {
		fontSize: 18,
		fontWeight: "500",
	},
	countBadge: {
		paddingHorizontal: 6,
		paddingVertical: 2,
		borderRadius: 10,
		minWidth: 20,
		alignItems: "center",
	},
	countText: {
		fontSize: 11,
		fontWeight: "700",
	},
	offlineIndicator: {
		flexDirection: "row",
		alignItems: "center",
		gap: 4,
		marginLeft: 4,
	},
	offlineText: {
		fontSize: 11,
		fontWeight: "600",
	},
	seeAllButton: {
		flexDirection: "row",
		alignItems: "center",
		gap: 2,
	},
	seeAllText: {
		fontSize: 13,
		fontWeight: "500",
	},
	list: {
		flexDirection: "column",
		gap: 8,
	},
	emptyCard: {
		alignItems: "center",
		paddingVertical: 28,
		borderRadius: 12,
		gap: 8,
	},
	emptyDescription: {
		textAlign: "center",
		maxWidth: 240,
	},
	browseCta: {
		flexDirection: "row",
		alignItems: "center",
		gap: 4,
		marginTop: 4,
	},
	browseCtaText: {
		fontSize: 14,
		fontWeight: "600",
	},
});
