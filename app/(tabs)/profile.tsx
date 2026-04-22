import { GlassHeader } from "@/components/ui/GlassHeader";
import { Ionicons } from "@expo/vector-icons";
import { useRouter } from "expo-router";
import React from "react";
import { Alert, ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";

import { Spacing } from "@/constants/spacing";
import { useAccentTheme, useCardTheme } from "@/hooks/useBettingTheme";
import { useAuthStore } from "@/stores/authStore";
import { useSafeAreaInsets } from "react-native-safe-area-context";

export default function ProfileScreen() {
	const router = useRouter();
	const { user, profile, signOut } = useAuthStore();
	const insets = useSafeAreaInsets();
	const { pageBg, cardBg, cardBorder, primaryText, secondaryText, tertiaryText } = useCardTheme();
	const accent = useAccentTheme();

	function handleSignOut() {
		Alert.alert("Sign Out", "Are you sure you want to sign out?", [
			{ text: "Cancel", style: "cancel" },
			{ text: "Sign Out", style: "destructive", onPress: () => signOut() },
		]);
	}

	const tier = profile?.tier ?? "standard";

	const tierBadgeColors = {
		standard: { bg: cardBorder, text: secondaryText },
		gold: { bg: accent.tierGoldBg, text: accent.tierGoldText },
		diamond: { bg: accent.tierDiamondBg, text: accent.tierDiamondText },
	};

	return (
		<View style={[styles.container, { backgroundColor: cardBg }]}>
			{/* Header */}
			<GlassHeader paddingTop={Spacing.lg} style={styles.header}>
				<Text style={[styles.headerTitle, { color: primaryText }]}>Profile</Text>
			</GlassHeader>

			<ScrollView
				style={{ backgroundColor: pageBg }}
				contentContainerStyle={[styles.scrollContent, { paddingBottom: Spacing.sm + insets.bottom }]}
			>
				{/* User Info Section */}
				<View style={[styles.section, { backgroundColor: cardBg }]}>
					<View style={styles.userRow}>
						<View style={[styles.avatar, { backgroundColor: accent.oddsBlueBg }]}>
							<Text style={[styles.avatarText, { color: accent.oddsBlue }]}>
								{(profile?.username?.[0] || user?.email?.[0] || "?").toUpperCase()}
							</Text>
						</View>
						<View style={styles.userInfo}>
							<View style={styles.nameRow}>
								<Text style={[styles.userName, { color: primaryText }]}>
									{profile?.username || "Spartan User"}
								</Text>
								<View style={[styles.tierBadge, { backgroundColor: tierBadgeColors[tier].bg }]}>
									{tier === "gold" && (
										<Ionicons name="star" size={12} color={tierBadgeColors[tier].text} />
									)}
									{tier === "diamond" && (
										<Ionicons name="diamond" size={12} color={tierBadgeColors[tier].text} />
									)}
									<Text style={[styles.tierText, { color: tierBadgeColors[tier].text }]}>
										{tier.charAt(0).toUpperCase() + tier.slice(1)}
									</Text>
								</View>
							</View>
							<Text style={[styles.userEmail, { color: secondaryText }]}>{user?.email}</Text>
						</View>
					</View>

					{/* Manage Plan */}
					<TouchableOpacity
						activeOpacity={0.7}
						onPress={() => router.push("/plans")}
						style={[styles.managePlanBtn, { backgroundColor: accent.oddsBlueBg }]}
					>
						<Text style={[styles.managePlanText, { color: accent.oddsBlue }]}>Manage Plan</Text>
						<Ionicons name="chevron-forward" size={16} color={accent.oddsBlue} />
					</TouchableOpacity>
				</View>

				{/* Settings Section */}
				<View style={[styles.section, { backgroundColor: cardBg }]}>
					{/* Appearance Link */}
					<TouchableOpacity
						activeOpacity={0.7}
						onPress={() => router.push("/appearance")}
						style={styles.linkCard}
					>
						<View style={styles.linkCardLeft}>
							<View style={[styles.linkIconBox, { backgroundColor: accent.aiSparkleBg }]}>
								<Ionicons name="color-palette-outline" size={18} color={accent.aiSparkle} />
							</View>
							<View>
								<Text style={[styles.linkCardTitle, { color: primaryText }]}>Appearance</Text>
								<Text style={[styles.linkCardSubtitle, { color: secondaryText }]}>
									Theme, feed layout
								</Text>
							</View>
						</View>
						<Ionicons name="chevron-forward" size={20} color={tertiaryText} />
					</TouchableOpacity>

					<View style={[styles.settingsDivider, { backgroundColor: cardBorder }]} />

					{/* Preferences Link */}
					<TouchableOpacity
						activeOpacity={0.7}
						onPress={() => router.push("/preferences")}
						style={styles.linkCard}
					>
						<View style={styles.linkCardLeft}>
							<View style={[styles.linkIconBox, { backgroundColor: accent.oddsBlueBg }]}>
								<Ionicons name="options-outline" size={18} color={accent.oddsBlue} />
							</View>
							<View>
								<Text style={[styles.linkCardTitle, { color: primaryText }]}>Preferences</Text>
								<Text style={[styles.linkCardSubtitle, { color: secondaryText }]}>
									Bankroll, default filters, freshness
								</Text>
							</View>
						</View>
						<Ionicons name="chevron-forward" size={20} color={tertiaryText} />
					</TouchableOpacity>
				</View>

				{/* Sign Out — text-only link */}
				<TouchableOpacity activeOpacity={0.7} onPress={handleSignOut} style={styles.signOutBtn}>
					<Text style={[styles.signOutText, { color: accent.liveRed }]}>Sign Out</Text>
				</TouchableOpacity>
			</ScrollView>
		</View>
	);
}

const styles = StyleSheet.create({
	container: {
		flex: 1,
	},
	header: {
		paddingHorizontal: Spacing.lg,
		paddingBottom: Spacing.lg,
	},
	headerTitle: {
		fontSize: 24,
		fontWeight: "700",
	},
	scrollContent: {
		paddingVertical: Spacing.sm,
		gap: Spacing.sm,
	},
	section: {
		padding: Spacing.lg,
	},
	userRow: {
		flexDirection: "row",
		alignItems: "center",
		marginBottom: Spacing.lg,
		gap: Spacing.lg,
	},
	avatar: {
		width: 64,
		height: 64,
		borderRadius: 32,
		alignItems: "center",
		justifyContent: "center",
	},
	avatarText: {
		fontSize: 24,
		fontWeight: "700",
	},
	userInfo: {
		flex: 1,
	},
	nameRow: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.sm,
		flexWrap: "wrap",
	},
	userName: {
		fontSize: 18,
		fontWeight: "700",
	},
	userEmail: {
		fontSize: 14,
		marginTop: 2,
	},
	tierBadge: {
		flexDirection: "row",
		alignItems: "center",
		gap: 4,
		paddingHorizontal: 12,
		paddingVertical: 4,
		borderRadius: 999,
	},
	tierText: {
		fontSize: 12,
		fontWeight: "700",
		textTransform: "capitalize",
	},
	managePlanBtn: {
		paddingVertical: 10,
		paddingHorizontal: Spacing.lg,
		borderRadius: Spacing.md,
		flexDirection: "row",
		justifyContent: "center",
		alignItems: "center",
		gap: Spacing.sm,
	},
	managePlanText: {
		fontSize: 14,
		fontWeight: "600",
	},
	linkCard: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
		paddingVertical: Spacing.lg,
	},
	linkCardLeft: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.md,
	},
	linkIconBox: {
		width: 32,
		height: 32,
		borderRadius: 8,
		alignItems: "center",
		justifyContent: "center",
	},
	linkCardTitle: {
		fontSize: 16,
		fontWeight: "700",
	},
	linkCardSubtitle: {
		fontSize: 12,
		marginTop: 2,
	},
	settingsDivider: {
		height: StyleSheet.hairlineWidth,
		marginLeft: 44,
	},
	signOutBtn: {
		alignItems: "center",
		justifyContent: "center",
		paddingVertical: Spacing.lg,
	},
	signOutText: {
		fontSize: 15,
		fontWeight: "600",
	},
});
