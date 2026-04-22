import { AI_SUPPORTED_SPORTS, SPORTS_CONFIG } from "@/constants/sports";
import { useAccentTheme, useCardTheme, useHighlightTheme, useTextTheme } from "@/hooks/useBettingTheme";
import { MainMarket, MARKET_LABELS, PropMarket, SPORT_PROPS_MAP } from "@/types/betting";
import { Ionicons } from "@expo/vector-icons";
import * as Haptics from "expo-haptics";
import React from "react";
import { Keyboard, ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { SportIcon } from "../ui/icons/SportIcon";

interface FilterBarProps {
	selectedSport: string;
	onSelectSport: (key: string) => void;
	selectedMarkets?: (MainMarket | PropMarket)[];
	onToggleMarket?: (market: MainMarket | PropMarket) => void;
	searchBar?: React.ReactNode;
	showMarkets?: boolean;
}

export function FilterBar({
	selectedSport,
	onSelectSport,
	selectedMarkets,
	onToggleMarket,
	searchBar,
	showMarkets = true,
}: FilterBarProps) {
	const { cardBg, cardBorder, secondaryText, tertiaryText } = useCardTheme();
	const { oddsBlue, aiSparkle } = useAccentTheme();
	const { background: highlightBg } = useHighlightTheme();
	const { pillPurpleBg, pillPurpleBorder, pillPurpleText, pillSelectedBg, pillSelectedText } = useTextTheme();

	return (
		<View style={styles.container}>
			{/* Sports Scroller */}
			<ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.scrollContent}>
				{SPORTS_CONFIG.map((sport) => {
					const isSelected = selectedSport === sport.key;
					const hasAi = AI_SUPPORTED_SPORTS.includes(sport.key);
					return (
						<TouchableOpacity
							key={sport.key}
							onPress={() => {
								Keyboard.dismiss();
								Haptics.selectionAsync();
								onSelectSport(sport.key);
							}}
							style={[
								styles.sportPill,
								{
									backgroundColor: isSelected ? pillSelectedBg : cardBg,
									borderColor: isSelected ? pillSelectedBg : cardBorder,
								},
							]}
						>
							<View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
								<SportIcon sport={sport.key} size={16} />
								<Text
									style={[styles.sportText, { color: isSelected ? pillSelectedText : secondaryText }]}
								>
									{sport.label}
								</Text>
								{hasAi && (
									<Ionicons
										name="sparkles"
										size={10}
										color={isSelected ? pillSelectedText : aiSparkle}
									/>
								)}
							</View>
						</TouchableOpacity>
					);
				})}
			</ScrollView>

			{/* Search Bar Injection */}
			{searchBar && <View style={styles.searchContainer}>{searchBar}</View>}

			{/* Game Lines Section */}
			{showMarkets && (
				<View style={styles.marketSection}>
					<Text style={[styles.sectionLabel, { color: tertiaryText }]}>Game Lines</Text>
					<ScrollView
						horizontal
						showsHorizontalScrollIndicator={false}
						contentContainerStyle={styles.scrollContent}
					>
						{[MainMarket.MONEYLINE, MainMarket.SPREAD, MainMarket.TOTAL].map((market) => {
							const isSelected = selectedMarkets?.includes(market) ?? false;
							const label = MARKET_LABELS[market] || market;
							return (
								<TouchableOpacity
									key={market}
									onPress={() => {
										Keyboard.dismiss();
										Haptics.selectionAsync();
										onToggleMarket?.(market);
									}}
									style={[
										styles.marketPill,
										{
											backgroundColor: isSelected ? highlightBg : "transparent",
											borderColor: isSelected ? oddsBlue : cardBorder,
										},
									]}
								>
									<Text style={[styles.marketText, { color: isSelected ? oddsBlue : secondaryText }]}>
										{label}
									</Text>
								</TouchableOpacity>
							);
						})}
					</ScrollView>
				</View>
			)}

			{/* Player Props Section */}
			{showMarkets && (SPORT_PROPS_MAP[selectedSport] || []).length > 0 && (
				<View style={styles.marketSection}>
					<Text style={[styles.sectionLabel, { color: tertiaryText }]}>Player Props</Text>
					<ScrollView
						horizontal
						showsHorizontalScrollIndicator={false}
						contentContainerStyle={styles.scrollContent}
					>
						{(SPORT_PROPS_MAP[selectedSport] || []).map((market) => {
							const isSelected = selectedMarkets?.includes(market) ?? false;
							const label = MARKET_LABELS[market] || market;
							return (
								<TouchableOpacity
									key={market}
									onPress={() => {
										Keyboard.dismiss();
										Haptics.selectionAsync();
										onToggleMarket?.(market);
									}}
									style={[
										styles.marketPill,
										{
											backgroundColor: isSelected ? pillPurpleBg : "transparent",
											borderColor: isSelected ? pillPurpleBorder : cardBorder,
										},
									]}
								>
									<Text
										style={[
											styles.marketText,
											{ color: isSelected ? pillPurpleText : secondaryText },
										]}
									>
										{label}
									</Text>
								</TouchableOpacity>
							);
						})}
					</ScrollView>
				</View>
			)}
		</View>
	);
}

const styles = StyleSheet.create({
	container: {
		gap: 10,
	},
	scrollContent: {
		gap: 8,
	},
	sportPill: {
		paddingHorizontal: 12,
		paddingVertical: 7,
		borderRadius: 9999,
		borderWidth: 1,
	},
	sportText: {
		fontSize: 13,
		fontWeight: "600",
	},
	searchContainer: {
		marginTop: 8,
		paddingHorizontal: 4,
	},
	marketSection: {
		gap: 4,
	},
	sectionLabel: {
		fontSize: 11,
		fontWeight: "700",
		textTransform: "uppercase",
		letterSpacing: 0.5,
		marginLeft: 4,
	},
	marketPill: {
		paddingHorizontal: 12,
		paddingVertical: 8,
		borderRadius: 9999,
		borderWidth: 1,
	},
	marketText: {
		fontSize: 12,
		fontWeight: "600",
	},
});
