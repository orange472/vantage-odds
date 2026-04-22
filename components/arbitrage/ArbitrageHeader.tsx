import { Ionicons } from "@expo/vector-icons";
import React from "react";
import { Animated, StyleSheet, Text, TouchableOpacity, View } from "react-native";

import { FilterBar } from "@/components/common/FilterBar";
import { useAccentTheme, useCardTheme, useEVTheme, useHighlightTheme } from "@/hooks/useBettingTheme";
interface ArbitrageHeaderProps {
	lastUpdatedText: string;
	onToggleBooks: () => void;
	onToggleFreshness: () => void;
	bookFilterOpacity: Animated.Value;
	freshnessFilterOpacity: Animated.Value;
	hasActiveBookFilters: boolean;
	hasActiveFreshnessFilter: boolean;
	selectedSport: string;
	onSelectSport: (sport: string) => void;
}

export function ArbitrageHeader({
	lastUpdatedText,
	onToggleBooks,
	onToggleFreshness,
	bookFilterOpacity,
	freshnessFilterOpacity,
	hasActiveBookFilters,
	hasActiveFreshnessFilter,
	selectedSport,
	onSelectSport,
}: ArbitrageHeaderProps) {
	const { cardBorder, pageBg, primaryText, secondaryText, tertiaryText, sectionBg } = useCardTheme();
	const { background: highlightBg } = useHighlightTheme();
	const { oddsBlue } = useAccentTheme();
	const { positiveText } = useEVTheme();

	return (
		<View style={[styles.header, { backgroundColor: pageBg }]}>
			<View style={styles.titleRow}>
				<View style={styles.titleContainer}>
					<Text style={[styles.title, { color: primaryText }]}>Arbitrage</Text>
					{lastUpdatedText ? (
						<Text style={[styles.updatedText, { color: positiveText }]}>• Updated {lastUpdatedText}</Text>
					) : (
						<Text style={[styles.subtitleText, { color: tertiaryText }]}>Risk-Free Opportunities</Text>
					)}
				</View>

				<View style={styles.headerActions}>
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
									{ opacity: bookFilterOpacity, backgroundColor: highlightBg, borderColor: oddsBlue },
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

					<TouchableOpacity onPress={onToggleFreshness} style={styles.actionTapTarget}>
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
										opacity: freshnessFilterOpacity,
										backgroundColor: highlightBg,
										borderColor: oddsBlue,
									},
								]}
								pointerEvents="none"
							/>
							<View style={styles.iconWrapper}>
								<Ionicons
									name="hourglass-outline"
									size={18}
									color={hasActiveFreshnessFilter ? oddsBlue : secondaryText}
								/>
								<Animated.View
									style={[styles.iconOverlay, { opacity: freshnessFilterOpacity }]}
									pointerEvents="none"
								>
									<Ionicons name="hourglass-outline" size={18} color={oddsBlue} />
								</Animated.View>
							</View>
						</View>
					</TouchableOpacity>
				</View>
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
	subtitleText: {
		fontSize: 11,
		fontWeight: "600",
		textTransform: "uppercase",
		letterSpacing: 0.5,
		marginTop: 2,
	},
	headerActions: {
		flexDirection: "row",
		alignItems: "center",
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
	headerDivider: {
		height: StyleSheet.hairlineWidth,
		marginHorizontal: 8,
		opacity: 0.8,
	},
});
