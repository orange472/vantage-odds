import { Ionicons } from "@expo/vector-icons";
import React from "react";
import { Animated, StyleSheet, Text, TouchableOpacity, View } from "react-native";

import { BookFilter } from "@/components/common/BookFilter";
import { UnifiedMarketFilter } from "@/components/market/filters/UnifiedMarketFilter";
import { useAccentTheme, useCardTheme, useHighlightTheme } from "@/hooks/useBettingTheme";
type SortOption = "ev" | "odds" | "time";

interface SortOptionConfig {
	key: SortOption;
	label: string;
	icon: string;
}

interface MarketDropdownsProps {
	activeDropdown: "sort" | "markets" | "books" | null;
	sortOptions: SortOptionConfig[];
	sortBy: SortOption;
	onSelectSort: (option: SortOption) => void;
	sortMenuOpacity: Animated.Value;
	marketFilterOpacity: Animated.Value;
	bookFilterOpacity: Animated.Value;
	selectedSport: string;
	onClose: () => void;
}

export function MarketDropdowns({
	activeDropdown,
	sortOptions,
	sortBy,
	onSelectSort,
	sortMenuOpacity,
	marketFilterOpacity,
	bookFilterOpacity,
	selectedSport,
	onClose,
}: MarketDropdownsProps) {
	const { cardBg, cardBorder, primaryText, secondaryText, tertiaryText } = useCardTheme();
	const { background: highlightBg } = useHighlightTheme();
	const { oddsBlue } = useAccentTheme();

	if (!activeDropdown) return null;

	return (
		<>
			{activeDropdown === "sort" && (
				<Animated.View
					style={[
						styles.floatingDropdown,
						styles.sortMenuPosition,
						{
							opacity: sortMenuOpacity,
							backgroundColor: cardBg,
							borderColor: cardBorder,
						},
					]}
				>
					<Text style={[styles.dropdownTitle, { color: tertiaryText }]}>Sort By</Text>
					{sortOptions.map((option) => {
						const isActive = sortBy === option.key;
						return (
							<TouchableOpacity
								key={option.key}
								onPress={() => onSelectSort(option.key)}
								style={[
									styles.dropdownItem,
									isActive && {
										backgroundColor: highlightBg,
									},
								]}
							>
								<Ionicons
									name={option.icon as any}
									size={16}
									color={isActive ? oddsBlue : secondaryText}
								/>
								<Text
									style={[
										styles.dropdownText,
										{
											color: isActive ? oddsBlue : primaryText,
											fontWeight: isActive ? "700" : "500",
										},
									]}
								>
									{option.label}
								</Text>
								{isActive && (
									<Ionicons name="checkmark" size={16} color={oddsBlue} style={styles.checkIcon} />
								)}
							</TouchableOpacity>
						);
					})}
				</Animated.View>
			)}

			{activeDropdown === "markets" && (
				<Animated.View
					style={[
						styles.filterWrapper,
						{
							opacity: marketFilterOpacity,
							backgroundColor: cardBg,
							borderColor: cardBorder,
						},
					]}
				>
					<UnifiedMarketFilter selectedSport={selectedSport} />
				</Animated.View>
			)}

			{activeDropdown === "books" && (
				<Animated.View
					style={[
						styles.filterWrapper,
						{
							opacity: bookFilterOpacity,
							backgroundColor: cardBg,
							borderColor: cardBorder,
						},
					]}
				>
					<BookFilter />
				</Animated.View>
			)}
		</>
	);
}

const styles = StyleSheet.create({
	floatingDropdown: {
		position: "absolute",
		zIndex: 100,
		borderRadius: 16,
		borderWidth: 1,
		shadowColor: "#000",
		shadowOffset: { width: 0, height: 8 },
		shadowOpacity: 0.15,
		shadowRadius: 16,
		elevation: 12,
	},
	sortMenuPosition: {
		top: 56,
		right: 16,
		minWidth: 180,
		paddingVertical: 8,
	},
	filterWrapper: {
		position: "absolute",
		top: 56,
		right: 16,
		left: 16,
		zIndex: 100,
		borderRadius: 16,
		borderWidth: 1,
		padding: 16,
		shadowColor: "#000",
		shadowOffset: { width: 0, height: 8 },
		shadowOpacity: 0.15,
		shadowRadius: 16,
		elevation: 12,
	},
	dropdownTitle: {
		fontSize: 12,
		fontWeight: "500",
		textTransform: "none",
		letterSpacing: 0.1,
		paddingHorizontal: 14,
		paddingVertical: 6,
	},
	dropdownItem: {
		flexDirection: "row",
		alignItems: "center",
		gap: 10,
		paddingHorizontal: 14,
		paddingVertical: 10,
		marginHorizontal: 6,
		borderRadius: 10,
	},
	dropdownText: {
		fontSize: 14,
		flex: 1,
	},
	checkIcon: {
		marginLeft: "auto",
	},
});
