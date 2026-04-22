import { Ionicons } from "@expo/vector-icons";
import React from "react";
import { Animated, StyleSheet, Text, TextInput, TouchableOpacity, View } from "react-native";

import { FilterBar } from "@/components/common/FilterBar";
import { useAccentTheme, useCardTheme, useEVTheme, useHighlightTheme } from "@/hooks/useBettingTheme";
interface MarketHeaderProps {
	lastUpdatedText: string;
	searchQuery: string;
	onSearchChange: (value: string) => void;
	onClearSearch: () => void;
	onToggleSort: () => void;
	onToggleMarkets: () => void;
	onToggleBooks: () => void;
	sortMenuOpacity: Animated.Value;
	marketFilterOpacity: Animated.Value;
	bookFilterOpacity: Animated.Value;
	hasActiveBookFilters: boolean;
	hasActiveMarketFilters: boolean;
	selectedSport: string;
	onSelectSport: (sport: string) => void;
}

export function MarketHeader({
	lastUpdatedText,
	searchQuery,
	onSearchChange,
	onClearSearch,
	onToggleSort,
	onToggleMarkets,
	onToggleBooks,
	sortMenuOpacity,
	marketFilterOpacity,
	bookFilterOpacity,
	hasActiveBookFilters,
	hasActiveMarketFilters,
	selectedSport,
	onSelectSport,
}: MarketHeaderProps) {
	const { cardBorder, pageBg, primaryText, secondaryText, tertiaryText, sectionBg } = useCardTheme();
	const { background: highlightBg } = useHighlightTheme();
	const { oddsBlue } = useAccentTheme();
	const { positiveText } = useEVTheme();

	return (
		<View
			style={[
				styles.header,
				{
					backgroundColor: pageBg,
				},
			]}
		>
			<View style={styles.titleRow}>
				<View style={styles.titleContainer}>
					<Text style={[styles.title, { color: primaryText }]}>Market Feed</Text>
					{lastUpdatedText ? (
						<Text style={[styles.updatedText, { color: positiveText }]}>• Updated {lastUpdatedText}</Text>
					) : (
						<Text style={[styles.liveText, { color: tertiaryText }]}>Live Odds</Text>
					)}
				</View>

				<View style={styles.headerActions}>
					<TouchableOpacity onPress={onToggleSort} style={styles.actionTapTarget}>
						<View
							style={[
								styles.actionCircle,
								{ backgroundColor: sectionBg, borderWidth: 1, borderColor: cardBorder },
							]}
						>
							<Animated.View
								style={[
									styles.buttonBgOverlay,
									{
										opacity: sortMenuOpacity,
										backgroundColor: highlightBg,
										borderColor: oddsBlue,
									},
								]}
								pointerEvents="none"
							/>
							<View style={styles.iconWrapper}>
								<Ionicons name="swap-vertical" size={18} color={secondaryText} />
								<Animated.View
									style={[styles.iconOverlay, { opacity: sortMenuOpacity }]}
									pointerEvents="none"
								>
									<Ionicons name="swap-vertical" size={18} color={oddsBlue} />
								</Animated.View>
							</View>
						</View>
					</TouchableOpacity>

					<TouchableOpacity onPress={onToggleMarkets} style={styles.actionTapTarget}>
						<View
							style={[
								styles.actionCircle,
								{ backgroundColor: sectionBg, borderWidth: 1, borderColor: cardBorder },
							]}
						>
							<Animated.View
								style={[
									styles.buttonBgOverlay,
									{
										opacity: marketFilterOpacity,
										backgroundColor: highlightBg,
										borderColor: oddsBlue,
									},
								]}
								pointerEvents="none"
							/>
							<View style={styles.iconWrapper}>
								<Ionicons
									name="options-outline"
									size={18}
									color={hasActiveMarketFilters ? oddsBlue : secondaryText}
								/>
								<Animated.View
									style={[styles.iconOverlay, { opacity: marketFilterOpacity }]}
									pointerEvents="none"
								>
									<Ionicons name="options-outline" size={18} color={oddsBlue} />
								</Animated.View>
							</View>
						</View>
					</TouchableOpacity>

					<TouchableOpacity onPress={onToggleBooks} style={styles.actionTapTarget}>
						<View
							style={[
								styles.actionCircle,
								{ backgroundColor: sectionBg, borderWidth: 1, borderColor: cardBorder },
							]}
						>
							<Animated.View
								style={[
									styles.buttonBgOverlay,
									{
										opacity: bookFilterOpacity,
										backgroundColor: highlightBg,
										borderColor: oddsBlue,
									},
								]}
								pointerEvents="none"
							/>
							<View style={styles.iconWrapper}>
								<Ionicons
									name="book-outline"
									size={18}
									color={hasActiveBookFilters ? oddsBlue : secondaryText}
								/>
								<Animated.View
									style={[styles.iconOverlay, { opacity: bookFilterOpacity }]}
									pointerEvents="none"
								>
									<Ionicons name="book-outline" size={18} color={oddsBlue} />
								</Animated.View>
							</View>
						</View>
					</TouchableOpacity>
				</View>
			</View>

			<View style={[styles.searchBar, { backgroundColor: sectionBg }]}>
				<Ionicons name="search" size={18} color={secondaryText} />
				<TextInput
					placeholder="Search teams, events..."
					placeholderTextColor={tertiaryText}
					value={searchQuery}
					onChangeText={onSearchChange}
					style={[styles.searchInput, { color: primaryText }]}
					autoCapitalize="none"
				/>
				{searchQuery.length > 0 && (
					<TouchableOpacity onPress={onClearSearch}>
						<Ionicons name="close-circle" size={18} color={tertiaryText} />
					</TouchableOpacity>
				)}
			</View>

			<FilterBar selectedSport={selectedSport} onSelectSport={onSelectSport} showMarkets={false} />

			<View style={[styles.headerDivider, { backgroundColor: cardBorder }]} />
		</View>
	);
}

const styles = StyleSheet.create({
	header: {
		paddingHorizontal: 16,
		paddingTop: 8,
		paddingBottom: 16,
		gap: 16,
		zIndex: 10,
	},
	titleRow: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
	},
	titleContainer: {
		flex: 1,
	},
	title: {
		fontSize: 24,
		fontWeight: "700",
		letterSpacing: -0.5,
	},
	updatedText: {
		fontSize: 11,
		fontWeight: "600",
		textTransform: "uppercase",
		letterSpacing: 0.5,
		marginTop: 2,
	},
	liveText: {
		fontSize: 11,
		fontWeight: "600",
		textTransform: "uppercase",
		letterSpacing: 0.5,
		marginTop: 2,
	},
	headerActions: {
		flexDirection: "row",
		flexWrap: "wrap",
		alignItems: "center",
		justifyContent: "flex-end",
		gap: 8,
	},
	actionTapTarget: {
		width: 44,
		height: 44,
		alignItems: "center",
		justifyContent: "center",
	},
	actionCircle: {
		width: 36,
		height: 36,
		borderRadius: 18,
		alignItems: "center",
		justifyContent: "center",
		overflow: "hidden",
	},
	iconWrapper: {
		position: "relative",
		width: 18,
		height: 18,
	},
	iconOverlay: {
		position: "absolute",
		top: 0,
		left: 0,
	},
	buttonBgOverlay: {
		position: "absolute",
		top: 0,
		left: 0,
		right: 0,
		bottom: 0,
		borderRadius: 18,
	},
	searchBar: {
		flexDirection: "row",
		alignItems: "center",
		gap: 10,
		paddingHorizontal: 14,
		paddingVertical: 10,
		borderRadius: 20,
	},
	searchInput: {
		flex: 1,
		fontSize: 14,
	},
	headerDivider: {
		height: StyleSheet.hairlineWidth,
		marginHorizontal: 8,
		opacity: 0.8,
	},
});
