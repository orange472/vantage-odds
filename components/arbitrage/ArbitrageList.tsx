import { Ionicons } from "@expo/vector-icons";
import { FlashList } from "@shopify/flash-list";
import React, { useCallback, useMemo, useState } from "react";
import { RefreshControl, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import Animated, { FadeIn } from "react-native-reanimated";

import { ArbCard } from "@/components/arbitrage/ArbCard";
import { ListFadeOverlay } from "@/components/ui/ListFadeOverlay";
import { ArbCardCompactSkeleton, ArbCardSkeleton, SkeletonGroup } from "@/components/ui/Skeleton";
import { useAccentTheme, useCardTheme } from "@/hooks/useBettingTheme";
import { useFeedLayout } from "@/hooks/useDisplayPreferences";
import { ArbitrageDetail } from "@/types/betting";

const LIST_PADDING = 16;

interface ArbitrageListProps {
	isLoading: boolean;
	refreshing: boolean;
	error: Error | null;
	hasOpportunities: boolean;
	opportunities: ArbitrageDetail[];
	onRefresh: () => void;
	onScrollBeginDrag?: () => void;
	onTouchStart?: () => void;
}

export function ArbitrageList({
	isLoading,
	refreshing,
	error,
	hasOpportunities,
	opportunities,
	onRefresh,
	onScrollBeginDrag,
	onTouchStart,
}: ArbitrageListProps) {
	const feedLayout = useFeedLayout();
	const isCards = feedLayout === "cards";
	const { cardBorder, pageBg, primaryText, secondaryText, tertiaryText } = useCardTheme();
	const { oddsBlue, liveRed } = useAccentTheme();
	const [canScrollDown, setCanScrollDown] = useState(false);
	const refreshControlElement = useMemo(
		() => <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={oddsBlue} />,
		[refreshing, onRefresh, oddsBlue],
	);
	const keyExtractor = useCallback((item: ArbitrageDetail) => item.id, []);
	const renderItem = useCallback(
		({ item }: { item: ArbitrageDetail }) => <ArbCard opportunity={item} layout={feedLayout} />,
		[feedLayout],
	);
	const emptyComponent = useMemo(
		() => (
			<View style={styles.emptyContainer}>
				<Ionicons name="checkmark-circle-outline" size={64} color={tertiaryText} />
				<Text style={[styles.emptyText, { color: tertiaryText }]}>
					No arbitrage found.{"\n"}The market is efficient... for now.
				</Text>
			</View>
		),
		[tertiaryText],
	);
	const itemSeparator = useCallback(
		() =>
			isCards ? (
				<View style={styles.cardGap} />
			) : (
				<View style={[styles.itemSeparator, { backgroundColor: cardBorder }]} />
			),
		[cardBorder, isCards],
	);

	return (
		<View style={styles.flex1}>
			{isLoading && !refreshing && !hasOpportunities ? (
				<SkeletonGroup>
					<View style={[styles.skeletonContainer, isCards && styles.skeletonContainerCards]}>
						{isCards ? (
							<>
								<ArbCardSkeleton />
								<View style={styles.cardGap} />
								<ArbCardSkeleton />
								<View style={styles.cardGap} />
								<ArbCardSkeleton />
							</>
						) : (
							<>
								<ArbCardCompactSkeleton />
								<View style={[styles.skeletonDivider, { backgroundColor: cardBorder }]} />
								<ArbCardCompactSkeleton />
								<View style={[styles.skeletonDivider, { backgroundColor: cardBorder }]} />
								<ArbCardCompactSkeleton />
							</>
						)}
					</View>
				</SkeletonGroup>
			) : error && !hasOpportunities ? (
				<View style={styles.centerContainer}>
					<Ionicons name="alert-circle-outline" size={40} color={liveRed} />
					<Text style={[styles.errorTitle, { color: primaryText }]}>Unable to Load Feed</Text>
					<Text style={[styles.errorText, { color: secondaryText }]}>
						{error instanceof Error ? error.message : "An error occurred"}
					</Text>
					<TouchableOpacity onPress={onRefresh} style={[styles.retryButton, { backgroundColor: oddsBlue }]}>
						<Text style={styles.retryButtonText}>Try Again</Text>
					</TouchableOpacity>
				</View>
			) : (
				<Animated.View entering={FadeIn.duration(300)} style={styles.relFlex1}>
					<FlashList
						data={opportunities}
						keyExtractor={keyExtractor}
						renderItem={renderItem}
						contentContainerStyle={isCards ? styles.listContentCards : styles.listContent}
						refreshControl={refreshControlElement}
						drawDistance={250}
						keyboardDismissMode="on-drag"
						keyboardShouldPersistTaps="handled"
						ListEmptyComponent={emptyComponent}
						ItemSeparatorComponent={itemSeparator}
						onScrollBeginDrag={onScrollBeginDrag}
						onTouchStart={onTouchStart}
						onScroll={(e) => {
							const { contentOffset, contentSize, layoutMeasurement } = e.nativeEvent;
							const atBottom = contentOffset.y + layoutMeasurement.height >= contentSize.height - 8;
							setCanScrollDown(!atBottom && contentSize.height > layoutMeasurement.height);
						}}
						scrollEventThrottle={16}
					/>
					<ListFadeOverlay color={pageBg} visible={canScrollDown} position="bottom" />
				</Animated.View>
			)}
		</View>
	);
}

const styles = StyleSheet.create({
	flex1: {
		flex: 1,
	},
	relFlex1: {
		position: "relative",
		flex: 1,
	},
	skeletonContainer: {
		paddingTop: 4,
		paddingBottom: LIST_PADDING,
	},
	skeletonContainerCards: {
		paddingHorizontal: LIST_PADDING,
	},
	skeletonDivider: {
		height: StyleSheet.hairlineWidth,
	},
	cardGap: {
		height: 8,
	},
	centerContainer: {
		flex: 1,
		justifyContent: "center",
		alignItems: "center",
		paddingHorizontal: 16,
	},
	errorTitle: {
		fontSize: 18,
		fontWeight: "700",
		marginTop: 8,
	},
	errorText: {
		fontSize: 14,
		textAlign: "center",
		marginTop: 4,
		marginBottom: 16,
	},
	retryButton: {
		paddingHorizontal: 24,
		paddingVertical: 8,
		borderRadius: 20,
	},
	retryButtonText: {
		color: "white",
		fontWeight: "600",
	},
	listContent: {
		paddingTop: 4,
		paddingBottom: LIST_PADDING,
	},
	listContentCards: {
		paddingTop: 4,
		paddingBottom: LIST_PADDING,
		paddingHorizontal: LIST_PADDING,
	},
	itemSeparator: {
		height: StyleSheet.hairlineWidth,
	},
	emptyContainer: {
		flex: 1,
		justifyContent: "center",
		alignItems: "center",
		marginTop: 80,
	},
	emptyText: {
		marginTop: 16,
		textAlign: "center",
		fontWeight: "500",
	},
});
