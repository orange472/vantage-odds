import { Radius, Spacing } from "@/constants/spacing";
import { Typography } from "@/constants/typography";
import { useAccentTheme, useCardTheme, useIsDark } from "@/hooks/useBettingTheme";
import { Ionicons } from "@expo/vector-icons";
import * as Haptics from "expo-haptics";
import React, { useCallback, useEffect, useState } from "react";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withSpring } from "react-native-reanimated";

export type DetailTabKey = "details" | "chat";

interface DetailTabsProps {
	activeTab: DetailTabKey;
	onSelectTab: (tab: DetailTabKey) => void;
	/** Whether to show the AI Analyst tab. Defaults to true. */
	showAiTab?: boolean;
}

const CONTAINER_PADDING = 6;
const SPRING_CONFIG = { damping: 128, stiffness: 1024 };

export function DetailTabs({ activeTab, onSelectTab, showAiTab = true }: DetailTabsProps) {
	const isDark = useIsDark();
	const { cardBg, primaryText, secondaryText, tertiaryText, interactive, sectionBg } = useCardTheme();
	const { aiSparkle } = useAccentTheme();

	const handleSelectTab = useCallback(
		(tab: DetailTabKey) => {
			Haptics.selectionAsync();
			onSelectTab(tab);
		},
		[onSelectTab],
	);

	const tabCount = showAiTab ? 2 : 1;
	const tabIndex = activeTab === "details" ? 0 : 1;

	const [containerWidth, setContainerWidth] = useState(0);
	const indicatorX = useSharedValue(CONTAINER_PADDING);

	useEffect(() => {
		if (containerWidth === 0) return;
		const tabWidth = (containerWidth - CONTAINER_PADDING * 2) / tabCount;
		indicatorX.value = withSpring(CONTAINER_PADDING + tabIndex * tabWidth, SPRING_CONFIG);
	}, [tabIndex, containerWidth, tabCount, indicatorX]);

	const indicatorStyle = useAnimatedStyle(() => {
		if (containerWidth === 0) return { opacity: 0 };
		const tabWidth = (containerWidth - CONTAINER_PADDING * 2) / tabCount;
		return { left: indicatorX.value, width: tabWidth, opacity: 1 };
	});

	const indicatorBg = isDark ? interactive : cardBg;

	return (
		<View style={styles.outer}>
			<View
				style={[styles.container, { backgroundColor: sectionBg }]}
				onLayout={(e) => setContainerWidth(e.nativeEvent.layout.width)}
			>
				{/* Animated sliding indicator */}
				<Animated.View style={[styles.indicator, { backgroundColor: indicatorBg }, indicatorStyle]} />

				{/* Tab buttons */}
				<TouchableOpacity onPress={() => handleSelectTab("details")} style={styles.tab}>
					<Text style={[styles.tabText, { color: activeTab === "details" ? primaryText : secondaryText }]}>
						Market Data
					</Text>
				</TouchableOpacity>

				{showAiTab && (
					<TouchableOpacity onPress={() => handleSelectTab("chat")} style={[styles.tab, styles.tabRow]}>
						<Ionicons name="sparkles" size={14} color={activeTab === "chat" ? aiSparkle : tertiaryText} />
						<Text style={[styles.tabText, { color: activeTab === "chat" ? primaryText : secondaryText }]}>
							AI Analyst
						</Text>
					</TouchableOpacity>
				)}
			</View>
		</View>
	);
}

const styles = StyleSheet.create({
	outer: {
		paddingHorizontal: Spacing.lg,
		marginTop: Spacing.md,
	},
	container: {
		flexDirection: "row",
		padding: CONTAINER_PADDING,
		borderRadius: Radius.full,
		position: "relative",
	},
	indicator: {
		position: "absolute",
		top: CONTAINER_PADDING,
		bottom: CONTAINER_PADDING,
		borderRadius: Radius.full,
		shadowColor: "#000",
		shadowOffset: { width: 0, height: 1 },
		shadowOpacity: 0.1,
		shadowRadius: 2,
		elevation: 2,
	},
	tab: {
		flex: 1,
		paddingVertical: Spacing.md,
		borderRadius: Radius.full,
		alignItems: "center",
		zIndex: 1,
	},
	tabRow: {
		flexDirection: "row",
		justifyContent: "center",
		gap: Spacing.sm,
	},
	tabText: {
		...Typography.labelSmall,
		fontWeight: "700",
	},
});
