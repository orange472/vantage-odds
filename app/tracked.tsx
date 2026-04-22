import { TrackedMarketCard } from "@/components/home/TrackedMarketCard";
import { ListFadeOverlay } from "@/components/ui/ListFadeOverlay";
import { ThemedText } from "@/components/ui/ThemedText";
import { useAccentTheme, useCardTheme } from "@/hooks/useBettingTheme";
import { useMarketFeedStore } from "@/stores/marketFeedStore";
import { TrackedMarket, useTrackedMarketsStore } from "@/stores/trackedMarketsStore";
import { Ionicons } from "@expo/vector-icons";
import { FlashList } from "@shopify/flash-list";
import { Stack, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import { StyleSheet, TouchableOpacity, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { GlassHeader } from "@/components/ui/GlassHeader";

const STALE_THRESHOLD_MS = 24 * 60 * 60 * 1000; // 24 hours

export default function TrackedMarketsScreen() {
	const router = useRouter();
	const markets = useTrackedMarketsStore((s) => s.markets);
	const untrackMarket = useTrackedMarketsStore((s) => s.untrackMarket);
	const removeStaleMarkets = useTrackedMarketsStore((s) => s.removeStaleMarkets);
	const setSelectedOpportunityId = useMarketFeedStore((s) => s.setSelectedOpportunityId);

	const insets = useSafeAreaInsets();
	const { pageBg, cardBg, secondaryText, tertiaryText } = useCardTheme();
	const { liveRed, liveRedBg } = useAccentTheme();
	const [showFade, setShowFade] = useState(true);

	const marketList = Object.values(markets);
	const staleCount = marketList.filter((m) => Date.now() - m.last_tick_at > STALE_THRESHOLD_MS).length;

	const handlePress = useCallback(
		(market: TrackedMarket) => {
			setSelectedOpportunityId(market.bet_id);
			router.push("/market/[id]");
		},
		[setSelectedOpportunityId, router],
	);

	const handleRemoveStale = useCallback(() => {
		removeStaleMarkets(STALE_THRESHOLD_MS);
	}, [removeStaleMarkets]);

	const renderItem = useCallback(
		({ item }: { item: TrackedMarket }) => (
			<TrackedMarketCard
				market={item}
				onPress={() => handlePress(item)}
				onUntrack={() => untrackMarket(item.bet_id)}
			/>
		),
		[handlePress, untrackMarket],
	);

	return (
		<View style={[styles.container, { backgroundColor: cardBg }]}>
			<Stack.Screen options={{ headerShown: false }} />

			<GlassHeader paddingTop={12} style={styles.header}>
				<TouchableOpacity
					onPress={() => router.back()}
					style={styles.backButton}
					hitSlop={{ top: 8, bottom: 8, left: 8, right: 8 }}
				>
					<Ionicons name="arrow-back" size={20} color={secondaryText} />
				</TouchableOpacity>

				<View style={styles.headerContent}>
					<ThemedText variant="titleMedium">Tracked Markets</ThemedText>
					<ThemedText variant="captionMedium" color={tertiaryText} style={styles.subtitle}>
						{marketList.length} market{marketList.length !== 1 ? "s" : ""}
					</ThemedText>
				</View>

				{staleCount > 0 && (
					<TouchableOpacity
						onPress={handleRemoveStale}
						style={[styles.removeStaleButton, { backgroundColor: liveRedBg }]}
					>
						<Ionicons name="trash-outline" size={18} color={liveRed} />
						<ThemedText variant="labelMedium" color={liveRed}>
							Remove {staleCount} stale
						</ThemedText>
					</TouchableOpacity>
				)}
			</GlassHeader>

			{marketList.length === 0 ? (
				<View style={[styles.emptyState, { backgroundColor: pageBg }]}>
					<Ionicons name="bookmark-outline" size={48} color={tertiaryText} />
					<ThemedText variant="titleSmall" color={secondaryText}>
						No tracked markets
					</ThemedText>
					<ThemedText variant="bodySmall" color={tertiaryText} style={styles.emptyDescription}>
						Track markets from the feed to see them here
					</ThemedText>
				</View>
			) : (
				<View style={[styles.listWrapper, { backgroundColor: pageBg }]}>
					<FlashList
						data={marketList}
						renderItem={renderItem}
						contentContainerStyle={[styles.listContent, { paddingBottom: 16 + insets.bottom }]}
						ItemSeparatorComponent={() => <View style={styles.separator} />}
						onScroll={(e) => {
							const y = e.nativeEvent.contentOffset.y;
							const contentHeight = e.nativeEvent.contentSize.height;
							const layoutHeight = e.nativeEvent.layoutMeasurement.height;
							setShowFade(y + layoutHeight < contentHeight - 30);
						}}
						scrollEventThrottle={16}
					/>
					<ListFadeOverlay color={pageBg} visible={showFade} />
				</View>
			)}
		</View>
	);
}

const styles = StyleSheet.create({
	container: {
		flex: 1,
	},
	header: {
		flexDirection: "row",
		alignItems: "center",
		paddingHorizontal: 16,
		paddingBottom: 12,
	},
	backButton: {
		padding: 8,
		marginRight: 12,
	},
	headerContent: {
		flex: 1,
	},
	subtitle: {
		marginTop: 2,
	},
	removeStaleButton: {
		flexDirection: "row",
		alignItems: "center",
		gap: 4,
		paddingHorizontal: 10,
		paddingVertical: 6,
		borderRadius: 8,
	},
	listWrapper: {
		flex: 1,
		position: "relative" as const,
	},
	listContent: {
		paddingVertical: 16,
		paddingHorizontal: 8,
	},
	separator: {
		height: 8,
	},
	emptyState: {
		flex: 1,
		justifyContent: "center",
		alignItems: "center",
		gap: 12,
	},
	emptyDescription: {
		textAlign: "center",
		maxWidth: 260,
	},
});
