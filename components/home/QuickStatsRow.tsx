import { SportIcon } from "@/components/ui/icons/SportIcon";
import { SPORTS_CONFIG } from "@/constants/sports";
import { MonoFont } from "@/constants/typography";
import { useCardTheme, useEVTheme } from "@/hooks/useBettingTheme";
import { SportStat } from "@/hooks/useSportStats";
import { useRouter } from "expo-router";
import { memo, useCallback, useEffect, useMemo } from "react";
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import Animated, { Easing, useAnimatedStyle, useSharedValue, withRepeat, withTiming } from "react-native-reanimated";

interface QuickStatsRowProps {
	stats: SportStat[];
	isLoading: boolean;
}

/**
 * Edge-to-edge stock-screener band showing ALL supported sports.
 * Sports without API data show dashes instead of numbers.
 */
export const QuickStatsRow = memo(function QuickStatsRow({ stats, isLoading }: QuickStatsRowProps) {
	const { cardBg, cardBorder, primaryText, tertiaryText } = useCardTheme();
	const evColors = useEVTheme();
	const router = useRouter();

	// Pulse animation for skeleton state
	const pulse = useSharedValue(0.4);
	useEffect(() => {
		pulse.value = withRepeat(withTiming(0.8, { duration: 1000, easing: Easing.inOut(Easing.ease) }), -1, true);
	}, [pulse]);
	const pulseStyle = useAnimatedStyle(() => ({ opacity: pulse.value }));

	// Build a lookup map for quick access to API stats by sport key
	const statsMap = useMemo(() => {
		const map = new Map<string, SportStat>();
		for (const s of stats) map.set(s.sport_key, s);
		return map;
	}, [stats]);

	const handlePress = useCallback(
		(sportKey: string) => {
			router.push(`/(tabs)/market?sport=${sportKey}`);
		},
		[router],
	);

	if (isLoading) {
		return (
			<Animated.View style={[styles.band, { backgroundColor: cardBg, borderColor: cardBorder }, pulseStyle]}>
				<ScrollView horizontal showsHorizontalScrollIndicator={false}>
					{SPORTS_CONFIG.map((sport, index) => (
						<View
							key={sport.key}
							style={[
								styles.cell,
								index > 0 && { borderLeftWidth: StyleSheet.hairlineWidth, borderLeftColor: cardBorder },
							]}
						>
							<View style={styles.sportRow}>
								<SportIcon sport={sport.key} size={16} color={tertiaryText} />
								<Text style={[{ fontSize: 13, fontWeight: "700" }, { color: primaryText }]} numberOfLines={1}>
									{sport.label}
								</Text>
							</View>
							<Text style={[{ fontSize: 16, fontWeight: "800", fontFamily: MonoFont }, { color: tertiaryText }]}>{"\u2014"}</Text>
							<Text style={[styles.totalMarkets, { color: tertiaryText }]}>{"\u2014"}</Text>
						</View>
					))}
				</ScrollView>
			</Animated.View>
		);
	}

	return (
		<View style={[styles.band, { backgroundColor: cardBg, borderColor: cardBorder }]}>
			<ScrollView horizontal showsHorizontalScrollIndicator={false}>
				{SPORTS_CONFIG.map((sport, index) => {
					const stat = statsMap.get(sport.key);
					const hasData = !!stat;
					const hasPositiveEV = hasData && stat.ev_plus_count > 0;

					return (
						<TouchableOpacity
							key={sport.key}
							onPress={() => handlePress(sport.key)}
							activeOpacity={0.7}
							style={[
								styles.cell,
								index > 0 && { borderLeftWidth: StyleSheet.hairlineWidth, borderLeftColor: cardBorder },
							]}
						>
							<View style={styles.sportRow}>
								<SportIcon sport={sport.key} size={16} color={tertiaryText} />
								<Text style={[{ fontSize: 13, fontWeight: "700" }, { color: primaryText }]} numberOfLines={1}>
									{sport.label}
								</Text>
							</View>

							<Text
								style={[
									{ fontSize: 16, fontWeight: "800", fontFamily: MonoFont },
									{ color: hasPositiveEV ? evColors.positiveText : tertiaryText },
								]}
								numberOfLines={1}
							>
								{hasData ? `${stat.ev_plus_count} +EV` : "\u2014"}
							</Text>

							<Text style={[styles.totalMarkets, { color: tertiaryText }]} numberOfLines={1}>
								{hasData ? `${stat.total_markets} markets` : "\u2014"}
							</Text>
						</TouchableOpacity>
					);
				})}
			</ScrollView>
		</View>
	);
});

const styles = StyleSheet.create({
	band: {
		borderBottomWidth: StyleSheet.hairlineWidth,
	},
	cell: {
		paddingVertical: 12,
		paddingHorizontal: 16,
		minWidth: 110,
		gap: 2,
	},
	sportRow: {
		flexDirection: "row",
		alignItems: "center",
		gap: 6,
		marginBottom: 4,
	},
	totalMarkets: {
		fontSize: 11,
		fontWeight: "400",
		marginTop: 2,
	},
});
