import { Ionicons } from "@expo/vector-icons";
import { useRouter } from "expo-router";
import React from "react";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";

import { GlassHeader } from "@/components/ui/GlassHeader";

import { Spacing } from "@/constants/spacing";
import { LetterSpacing, Typography } from "@/constants/typography";
import { useCardTheme, useIsDark, useTextTheme } from "@/hooks/useBettingTheme";
import { type FeedLayout, useFeedLayout } from "@/hooks/useDisplayPreferences";
import { useAuthStore } from "@/stores/authStore";
import { useSafeAreaInsets } from "react-native-safe-area-context";

const LAYOUT_OPTIONS = [
	{ key: "compact" as FeedLayout, label: "Compact" },
	{ key: "cards" as FeedLayout, label: "Cards" },
] as const;

/** Mini preview: flat horizontal bars representing edge-to-edge compact rows. */
function CompactPreview({ color }: { color: string }) {
	return (
		<View style={miniStyles.previewBox}>
			<View style={[miniStyles.bar, { width: "100%", backgroundColor: color }]} />
			<View style={[miniStyles.bar, { width: "75%", backgroundColor: color }]} />
			<View style={[miniStyles.bar, { width: "55%", backgroundColor: color }]} />
			<View style={[miniStyles.bar, { width: "40%", backgroundColor: color }]} />
		</View>
	);
}

/** Mini preview: rounded bordered card containing content bars. */
function CardPreview({ color }: { color: string }) {
	return (
		<View style={miniStyles.previewBox}>
			<View style={[miniStyles.miniCard, { borderColor: color }]}>
				<View style={[miniStyles.bar, { width: "100%", backgroundColor: color }]} />
				<View style={[miniStyles.bar, { width: "65%", backgroundColor: color }]} />
				<View style={[miniStyles.bar, { width: "45%", backgroundColor: color }]} />
			</View>
		</View>
	);
}

export default function AppearanceScreen() {
	const router = useRouter();
	const feedLayout = useFeedLayout();
	const setPreferences = useAuthStore((s) => s.setPreferences);
	const insets = useSafeAreaInsets();
	const { cardBg, cardBorder, pageBg, primaryText, secondaryText } = useCardTheme();
	const text = useTextTheme();
	const isDark = useIsDark();

	const handleLayoutChange = (layout: FeedLayout) => {
		setPreferences({ feedLayout: layout });
	};

	return (
		<View style={[styles.container, { backgroundColor: cardBg }]}>
			<GlassHeader paddingTop={Spacing.md} style={styles.header}>
				<View style={styles.headerRow}>
					<TouchableOpacity onPress={() => router.back()} style={styles.backBtn}>
						<Ionicons name="arrow-back" size={24} color={secondaryText} />
					</TouchableOpacity>
					<View style={{ flex: 1 }}>
						<Text
							style={[
								Typography.labelSmall,
								{ fontWeight: "700", letterSpacing: LetterSpacing.wide, color: text.subsectionTitle },
							]}
						>
							SETTINGS
						</Text>
						<Text style={[Typography.titleSmall, { color: primaryText }]}>Appearance</Text>
					</View>
				</View>
			</GlassHeader>

			<View style={[styles.content, { backgroundColor: pageBg, paddingBottom: insets.bottom }]}>
				{/* Feed Layout Section */}
				<View style={[styles.section, { backgroundColor: cardBg }]}>
					<Text style={[Typography.labelSmall, { color: text.fieldLabel }]}>FEED LAYOUT</Text>
					<View style={styles.optionsColumn}>
						{LAYOUT_OPTIONS.map((option) => {
							const isActive = feedLayout === option.key;
							const previewColor = isActive ? text.pillSelectedText : secondaryText;
							return (
								<TouchableOpacity
									key={option.key}
									onPress={() => handleLayoutChange(option.key)}
									style={[
										styles.optionRow,
										{
											backgroundColor: isActive ? text.pillSelectedBg : "transparent",
											borderColor: isActive ? text.pillSelectedBorder : cardBorder,
										},
									]}
								>
									<View style={styles.optionLeft}>
										<View
											style={[
												styles.iconBox,
												{
													backgroundColor: isActive
														? isDark
															? "rgba(59, 130, 246, 0.15)"
															: "#dbeafe"
														: isDark
															? "#1e293b"
															: "#f1f5f9",
												},
											]}
										>
											{option.key === "compact" ? (
												<CompactPreview color={previewColor} />
											) : (
												<CardPreview color={previewColor} />
											)}
										</View>
										<Text
											style={[
												{ fontSize: 15, fontWeight: "600" },
												{ color: isActive ? text.pillSelectedText : primaryText },
											]}
										>
											{option.label}
										</Text>
									</View>
									{isActive && (
										<Ionicons name="checkmark-circle" size={22} color={text.pillSelectedText} />
									)}
								</TouchableOpacity>
							);
						})}
					</View>
				</View>
			</View>
		</View>
	);
}

const styles = StyleSheet.create({
	container: {
		flex: 1,
	},
	header: {
		paddingHorizontal: Spacing.lg,
		paddingBottom: Spacing.sm,
	},
	headerRow: {
		flexDirection: "row",
		alignItems: "center",
	},
	backBtn: {
		marginRight: Spacing.md,
		padding: 4,
	},
	content: {
		flex: 1,
		paddingVertical: Spacing.sm,
		gap: Spacing.sm,
	},
	section: {
		paddingHorizontal: Spacing.lg,
		paddingVertical: Spacing.lg,
		gap: Spacing.md,
	},
	optionsColumn: {
		gap: 8,
	},
	optionRow: {
		flexDirection: "row",
		alignItems: "center",
		justifyContent: "space-between",
		paddingHorizontal: 12,
		paddingVertical: 12,
		borderRadius: 12,
		borderWidth: 1,
	},
	optionLeft: {
		flexDirection: "row",
		alignItems: "center",
		gap: 12,
	},
	iconBox: {
		width: 32,
		height: 32,
		borderRadius: 8,
		alignItems: "center",
		justifyContent: "center",
	},
});

const miniStyles = StyleSheet.create({
	previewBox: {
		width: 22,
		height: 22,
		justifyContent: "center",
		gap: 3,
	},
	bar: {
		height: 2.5,
		borderRadius: 1,
	},
	miniCard: {
		borderWidth: 1,
		borderRadius: 4,
		padding: 3,
		gap: 2.5,
	},
});
