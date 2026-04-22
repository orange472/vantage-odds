import { Ionicons } from "@expo/vector-icons";
import { FlashList } from "@shopify/flash-list";
import React, { useCallback, useMemo, useRef, useState } from "react";
import {
	NativeScrollEvent,
	NativeSyntheticEvent,
	RefreshControl,
	StyleSheet,
	Text,
	TouchableOpacity,
	View,
} from "react-native";

import { EVBetCard as MarketCard } from "@/components/market/EVBetCard";
import { ListFadeOverlay } from "@/components/ui/ListFadeOverlay";
import { EVBetCardCompactSkeleton, EVBetCardSkeleton, SkeletonGroup } from "@/components/ui/Skeleton";
import { useAccentTheme, useCardTheme } from "@/hooks/useBettingTheme";
import { useFeedLayout } from "@/hooks/useDisplayPreferences";
import { BetDetail } from "@/types/betting";
import Animated, { FadeIn } from "react-native-reanimated";

const LIST_PADDING = 16;

interface MarketListProps {
	isLoading: boolean;
	refreshing: boolean;
	error: Error | null;
	hasOpportunities: boolean;
	opportunities: BetDetail[];
	onRefresh: () => void;
	onPressOpportunity: (item: BetDetail) => void;
	onScrollBeginDrag?: () => void;
	onTouchStart?: () => void;
}

export function MarketList({
	isLoading,
	refreshing,
	error,
	hasOpportunities,
	opportunities,
	onRefresh,
	onPressOpportunity,
	onScrollBeginDrag,
	onTouchStart,
}: MarketListProps) {
	const feedLayout = useFeedLayout();
	const isCards = feedLayout === "cards";
	const { cardBorder, pageBg, primaryText, secondaryText, tertiaryText } = useCardTheme();
	const { oddsBlue, liveRed } = useAccentTheme();
	const [canScrollDown, setCanScrollDown] = useState(false);
	const refreshControlElement = useMemo(
		() => <RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={oddsBlue} />,
		[refreshing, onRefresh, oddsBlue],
	);
	const keyExtractor = useCallback((item: BetDetail) => item.id, []);
	const renderItem = useCallback(
		({ item }: { item: BetDetail }) => (
			<MarketCard opportunity={item} onPress={onPressOpportunity} layout={feedLayout} />
		),
		[onPressOpportunity, feedLayout],
	);
	const emptyComponent = useMemo(
		() => (
			<View style={styles.emptyState}>
				<Ionicons name="search-outline" size={48} color={tertiaryText} />
				<Text style={[styles.emptyTitle, { color: tertiaryText }]}>No opportunities found</Text>
				<Text style={[styles.emptySubtitle, { color: secondaryText }]}>
					Try selecting different markets or sports
				</Text>
			</View>
		),
		[secondaryText, tertiaryText],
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
	const layoutRef = useRef({ height: 0, contentHeight: 0 });
	const handleScroll = useCallback((e: NativeSyntheticEvent<NativeScrollEvent>) => {
		const { contentOffset, contentSize, layoutMeasurement } = e.nativeEvent;
		layoutRef.current.height = layoutMeasurement.height;
		layoutRef.current.contentHeight = contentSize.height;
		const atBottom = contentOffset.y + layoutMeasurement.height >= contentSize.height - 8;
		setCanScrollDown(!atBottom && contentSize.height > layoutMeasurement.height);
	}, []);
	const handleContentSizeChange = useCallback((_w: number, h: number) => {
		layoutRef.current.contentHeight = h;
		setCanScrollDown(h > layoutRef.current.height);
	}, []);

	return (
		<View style={styles.flex1}>
			{isLoading || (refreshing && !hasOpportunities) ? (
				<SkeletonGroup>
					<View style={[styles.skeletonContainer, isCards && styles.skeletonContainerCards]}>
						{isCards ? (
							<>
								<EVBetCardSkeleton />
								<View style={styles.cardGap} />
								<EVBetCardSkeleton />
								<View style={styles.cardGap} />
								<EVBetCardSkeleton />
							</>
						) : (
							<>
								<EVBetCardCompactSkeleton />
								<View style={[styles.skeletonDivider, { backgroundColor: cardBorder }]} />
								<EVBetCardCompactSkeleton />
								<View style={[styles.skeletonDivider, { backgroundColor: cardBorder }]} />
								<EVBetCardCompactSkeleton />
							</>
						)}
					</View>
				</SkeletonGroup>
			) : error && !hasOpportunities ? (
				<View style={styles.centerContent}>
					<Ionicons name="alert-circle-outline" size={40} color={liveRed} />
					<Text style={[styles.errorTitle, { color: primaryText }]}>Unable to Load Feed</Text>
					<Text style={[styles.errorMessage, { color: secondaryText }]}>{error.message}</Text>
					<TouchableOpacity onPress={onRefresh} style={[styles.retryButton, { backgroundColor: oddsBlue }]}>
						<Text style={styles.retryText}>Try Again</Text>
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
						onScroll={handleScroll}
						onContentSizeChange={handleContentSizeChange}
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
	cardGap: {
		height: 8,
	},
	centerContent: {
		flex: 1,
		justifyContent: "center",
		alignItems: "center",
		paddingHorizontal: 16,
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
	errorTitle: {
		fontSize: 18,
		fontWeight: "700",
		marginTop: 8,
	},
	errorMessage: {
		fontSize: 14,
		textAlign: "center",
		marginTop: 4,
		marginBottom: 16,
	},
	retryButton: {
		paddingHorizontal: 24,
		paddingVertical: 10,
		borderRadius: 20,
	},
	retryText: {
		color: "white",
		fontWeight: "600",
	},
	emptyState: {
		paddingVertical: 80,
		alignItems: "center",
	},
	emptyTitle: {
		fontSize: 18,
		fontWeight: "500",
		marginTop: 16,
	},
	emptySubtitle: {
		fontSize: 14,
		marginTop: 8,
	},
});
