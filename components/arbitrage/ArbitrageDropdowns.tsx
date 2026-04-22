import React from "react";
import { Animated, Pressable, StyleSheet } from "react-native";

import { BookFilter } from "@/components/common/BookFilter";
import { FreshnessFilter } from "@/components/market/filters/FreshnessFilter";
import { useCardTheme } from "@/hooks/useBettingTheme";

interface ArbitrageDropdownsProps {
	activeDropdown: "books" | "freshness" | null;
	bookFilterOpacity: Animated.Value;
	freshnessFilterOpacity: Animated.Value;
}

export function ArbitrageDropdowns({
	activeDropdown,
	bookFilterOpacity,
	freshnessFilterOpacity,
}: ArbitrageDropdownsProps) {
	const { cardBg, cardBorder } = useCardTheme();

	return (
		<>
			{activeDropdown === "books" && (
				<Animated.View
					style={[
						styles.filterWrapper,
						{ opacity: bookFilterOpacity, backgroundColor: cardBg, borderColor: cardBorder },
					]}
				>
					<Pressable>
						<BookFilter feed="arb" />
					</Pressable>
				</Animated.View>
			)}

			{activeDropdown === "freshness" && (
				<Animated.View
					style={[
						styles.filterWrapper,
						{ opacity: freshnessFilterOpacity, backgroundColor: cardBg, borderColor: cardBorder },
					]}
				>
					<Pressable>
						<FreshnessFilter feed="arb" />
					</Pressable>
				</Animated.View>
			)}
		</>
	);
}

const styles = StyleSheet.create({
	filterWrapper: {
		position: "absolute",
		top: 56,
		right: 16,
		left: 16,
		zIndex: 100,
		borderRadius: 16,
		borderWidth: 1,
		padding: 12,
		shadowColor: "#000",
		shadowOffset: { width: 0, height: 8 },
		shadowOpacity: 0.15,
		shadowRadius: 16,
		elevation: 12,
	},
});
