import { LinearGradient } from "expo-linear-gradient";
import React, { useCallback, useRef, useState } from "react";
import {
	NativeScrollEvent,
	NativeSyntheticEvent,
	ScrollView,
	StyleSheet,
	Text,
	TouchableOpacity,
	View,
} from "react-native";

import { BaseSlider } from "@/components/ui/BaseSlider";
import { Pill } from "@/components/ui/Pill";
import { Radius, Spacing } from "@/constants/spacing";
import { Typography } from "@/constants/typography";
import { useAccentTheme, useCardTheme, useSectionTheme } from "@/hooks/useBettingTheme";
import { selectHasPendingAnyMarketFilter, useFilterStore } from "@/stores/filterStore";
import { MainMarket, MARKET_LABELS, SPORT_PROPS_MAP } from "@/types/betting";
import { colorToRgba } from "@/utils/color";

// ---------------------------------------------------------------------------
// Slider step definitions & value-to-index mappers
// ---------------------------------------------------------------------------

const EV_STEPS: { label: string; value: number | null }[] = [
	{ label: "Any", value: null },
	{ label: "0%", value: 0 },
	{ label: "0.5%", value: 0.005 },
	{ label: "1%", value: 0.01 },
	{ label: "2%", value: 0.02 },
	{ label: "3%", value: 0.03 },
	{ label: "5%", value: 0.05 },
	{ label: "10%", value: 0.1 },
];

const FRESHNESS_STEPS: { label: string; value: number | null }[] = [
	{ label: "15s", value: 15 },
	{ label: "30s", value: 30 },
	{ label: "1m", value: 60 },
	{ label: "5m", value: 300 },
	{ label: "15m", value: 900 },
	{ label: "30m", value: 1800 },
	{ label: "1h", value: 3600 },
	{ label: "Any", value: null },
];

function evValueToIndex(value: number | null): number {
	if (value === null) return 0;
	const idx = EV_STEPS.findIndex((s) => s.value === value);
	return idx >= 0 ? idx : 0;
}

function freshnessValueToIndex(value: number | null): number {
	if (value === null) return FRESHNESS_STEPS.length - 1;
	const idx = FRESHNESS_STEPS.findIndex((s) => s.value === value);
	return idx >= 0 ? idx : FRESHNESS_STEPS.length - 1;
}

const MAX_SCROLL_HEIGHT = 420;

// ---------------------------------------------------------------------------
// UnifiedMarketFilter
// ---------------------------------------------------------------------------

interface UnifiedMarketFilterProps {
	selectedSport: string;
}

export function UnifiedMarketFilter({ selectedSport }: UnifiedMarketFilterProps) {
	const { cardBg, cardBorder, secondaryText, tertiaryText } = useCardTheme();
	const { oddsBlue } = useAccentTheme();
	const { background: sectionBg } = useSectionTheme();

	// Market pills
	const stagedMarkets = useFilterStore((s) => s.stagedMarkets);
	const toggleStagedMarket = useFilterStore((s) => s.toggleStagedMarket);

	// Freshness slider
	const stagedFreshness = useFilterStore((s) => s.stagedMaxStaleOldest);
	const setStagedFreshness = useFilterStore((s) => s.setStagedMaxStaleOldest);

	// EV slider
	const stagedEV = useFilterStore((s) => s.stagedMinEV);
	const setStagedEV = useFilterStore((s) => s.setStagedMinEV);

	// Unified apply/reset
	const applyAll = useFilterStore((s) => s.applyAllMarketFilters);
	const resetAll = useFilterStore((s) => s.resetAllMarketFilters);
	const hasPending = useFilterStore(selectHasPendingAnyMarketFilter);

	const propMarkets = SPORT_PROPS_MAP[selectedSport] || [];

	// Scroll state for edge shadow indicators
	const [canScrollUp, setCanScrollUp] = useState(false);
	const [canScrollDown, setCanScrollDown] = useState(false);
	const scrollMetrics = useRef({ y: 0, contentH: 0, layoutH: 0 });

	const updateShadows = useCallback(() => {
		const { y, contentH, layoutH } = scrollMetrics.current;
		setCanScrollUp(y > 1);
		setCanScrollDown(y < contentH - layoutH - 1);
	}, []);

	const onScroll = useCallback(
		(e: NativeSyntheticEvent<NativeScrollEvent>) => {
			scrollMetrics.current.y = e.nativeEvent.contentOffset.y;
			updateShadows();
		},
		[updateShadows],
	);

	const onContentSizeChange = useCallback(
		(_w: number, h: number) => {
			scrollMetrics.current.contentH = h;
			updateShadows();
		},
		[updateShadows],
	);

	const onScrollLayout = useCallback(
		(e: { nativeEvent: { layout: { height: number } } }) => {
			scrollMetrics.current.layoutH = e.nativeEvent.layout.height;
			updateShadows();
		},
		[updateShadows],
	);

	return (
		<View style={styles.container}>
			<View style={styles.scrollWrapper}>
				{canScrollUp && (
					<LinearGradient
						colors={[colorToRgba(cardBg, 0.75), colorToRgba(cardBg, 0)]}
						pointerEvents="none"
						style={[styles.edgeGradient, styles.topGradient]}
					/>
				)}
				<ScrollView
					style={{ maxHeight: MAX_SCROLL_HEIGHT }}
					contentContainerStyle={styles.scrollContent}
					showsVerticalScrollIndicator={false}
					keyboardShouldPersistTaps="handled"
					nestedScrollEnabled
					onScroll={onScroll}
					scrollEventThrottle={16}
					onContentSizeChange={onContentSizeChange}
					onLayout={onScrollLayout}
				>
					{/* Game Lines */}
					<View style={styles.section}>
						<Text style={[styles.title, { color: tertiaryText }]}>Game Lines</Text>
						<View style={styles.pillsContainer}>
							{[MainMarket.MONEYLINE, MainMarket.SPREAD, MainMarket.TOTAL, MainMarket.TEAM_TOTAL].map(
								(market) => {
									const isSelected = stagedMarkets.includes(market);
									const label = MARKET_LABELS[market] || market;
									return (
										<Pill
											key={market}
											size="compact"
											label={label}
											selected={isSelected}
											onPress={() => toggleStagedMarket(market)}
										/>
									);
								},
							)}
						</View>
					</View>

					{/* Player Props */}
					{propMarkets.length > 0 && (
						<>
							<View style={[styles.divider, { backgroundColor: cardBorder }]} />
							<View style={styles.section}>
								<Text style={[styles.title, { color: tertiaryText }]}>Player Props</Text>
								<View style={styles.pillsContainer}>
									{propMarkets.map((market) => {
										const isSelected = stagedMarkets.includes(market);
										const label = MARKET_LABELS[market] || market;
										return (
											<Pill
												key={market}
												size="compact"
												label={label}
												variant={isSelected ? "purple" : "default"}
												onPress={() => toggleStagedMarket(market)}
											/>
										);
									})}
								</View>
							</View>
						</>
					)}

					{/* EV Slider */}
					<View style={[styles.divider, { backgroundColor: cardBorder }]} />
					<BaseSlider
						title="Minimum Expected Value"
						steps={EV_STEPS}
						value={stagedEV}
						onValueChange={setStagedEV}
						valueToIndex={evValueToIndex}
					/>

					{/* Freshness Slider */}
					<View style={[styles.divider, { backgroundColor: cardBorder }]} />
					<BaseSlider
						title="Minimum Freshness"
						steps={FRESHNESS_STEPS}
						value={stagedFreshness}
						onValueChange={setStagedFreshness}
						valueToIndex={freshnessValueToIndex}
					/>
				</ScrollView>
				{canScrollDown && (
					<LinearGradient
						colors={[colorToRgba(cardBg, 0), colorToRgba(cardBg, 0.75)]}
						pointerEvents="none"
						style={[styles.edgeGradient, styles.bottomGradient]}
					/>
				)}
			</View>

			{/* Sticky action buttons */}
			<View style={[styles.divider, { backgroundColor: cardBorder }]} />
			<View style={styles.actions}>
				<TouchableOpacity
					onPress={resetAll}
					activeOpacity={0.7}
					style={[styles.actionBtn, { backgroundColor: sectionBg, borderColor: cardBorder }]}
				>
					<Text style={[styles.actionText, { color: secondaryText }]}>Reset</Text>
				</TouchableOpacity>

				<TouchableOpacity
					onPress={applyAll}
					activeOpacity={0.7}
					disabled={!hasPending}
					style={[
						styles.actionBtn,
						{
							backgroundColor: hasPending ? oddsBlue : sectionBg,
							borderColor: hasPending ? oddsBlue : cardBorder,
							opacity: hasPending ? 1 : 0.5,
						},
					]}
				>
					<Text
						style={[
							styles.actionText,
							{ color: hasPending ? "#fff" : secondaryText, fontWeight: hasPending ? "700" : "500" },
						]}
					>
						Apply
					</Text>
				</TouchableOpacity>
			</View>
		</View>
	);
}

// ---------------------------------------------------------------------------
// Styles
// ---------------------------------------------------------------------------

const styles = StyleSheet.create({
	container: {
		gap: Spacing.md,
	},
	scrollWrapper: {
		position: "relative",
		overflow: "hidden",
	},
	edgeGradient: {
		position: "absolute",
		left: 0,
		right: 0,
		height: 20,
		zIndex: 1,
	},
	topGradient: {
		top: 0,
	},
	bottomGradient: {
		bottom: 0,
	},
	scrollContent: {
		gap: Spacing.md,
		paddingBottom: Spacing.xs,
	},
	section: {
		gap: Spacing.sm,
	},
	title: {
		...Typography.captionMedium,
		fontWeight: "500",
		textTransform: "none",
	},
	pillsContainer: {
		flexDirection: "row",
		flexWrap: "wrap",
		gap: Spacing.sm,
	},

	divider: {
		height: 1,
		marginVertical: Spacing.xs,
	},
	actions: {
		flexDirection: "row",
		justifyContent: "flex-end",
		gap: Spacing.sm,
	},
	actionBtn: {
		paddingHorizontal: Spacing.lg,
		paddingVertical: Spacing.sm,
		borderRadius: Radius.md,
		borderWidth: 1,
	},
	actionText: {
		...Typography.bodySmall,
		fontWeight: "500",
	},
});
