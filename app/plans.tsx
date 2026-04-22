import { Ionicons } from "@expo/vector-icons";
import { router } from "expo-router";
import React, { useState } from "react";
import {
	ActivityIndicator,
	Alert,
	Animated,
	Pressable,
	ScrollView,
	StyleSheet,
	Text,
	TouchableOpacity,
	View,
} from "react-native";
import { SafeAreaView, useSafeAreaInsets } from "react-native-safe-area-context";

import { useAccentTheme, useCardTheme, useIsDark, useThemeColors } from "@/hooks/useBettingTheme";
import { supabase } from "@/lib/supabase";
import type { UserTier } from "@/stores/authStore";
import { useAuthStore } from "@/stores/authStore";

interface TierConfig {
	key: UserTier;
	name: string;
	price: string;
	badge?: string;
	features: { text: string; highlight?: boolean }[];
}

const TIERS: TierConfig[] = [
	{
		key: "standard",
		name: "Standard",
		price: "Free",
		features: [{ text: "Pre-game odds" }, { text: "Basic market data" }, { text: "Standard support" }],
	},
	{
		key: "gold",
		name: "Gold",
		price: "$29 / month",
		badge: "POPULAR",
		features: [
			{ text: "Everything in Standard" },
			{ text: "Live game odds", highlight: true },
			{ text: "Real-time arbitrage feeds", highlight: true },
			{ text: "Priority support" },
		],
	},
	{
		key: "diamond",
		name: "Diamond",
		price: "$99 / month",
		badge: "BEST VALUE",
		features: [
			{ text: "Everything in Gold" },
			{ text: "AI Analyst access", highlight: true },
			{ text: "Advanced fair-price models", highlight: true },
			{ text: "Dedicated support" },
		],
	},
];

export default function PlansScreen() {
	const insets = useSafeAreaInsets();
	const colors = useThemeColors();
	const { cardBg, cardBorder, primaryText, secondaryText, tertiaryText } = useCardTheme();
	const accent = useAccentTheme();
	const isDark = useIsDark();
	const { user, profile, refreshProfile } = useAuthStore();
	const [loading, setLoading] = useState(false);
	const [successMsg, setSuccessMsg] = useState<string | null>(null);

	const currentTier: UserTier = profile?.tier || "standard";

	async function handleSelectTier(tier: UserTier) {
		if (!user) return;
		if (tier === currentTier) return;

		setLoading(true);
		try {
			const { error } = await supabase
				.from("profiles")
				.update({ tier, updated_at: new Date() })
				.eq("id", user.id);

			if (error) throw error;

			await refreshProfile();
			setSuccessMsg(`You are now on the ${tier.charAt(0).toUpperCase() + tier.slice(1)} plan.`);
		} catch (e: any) {
			Alert.alert("Error", e.message);
		} finally {
			setLoading(false);
		}
	}

	function getTierColors(tier: UserTier) {
		switch (tier) {
			case "gold":
				return {
					accent: accent.tierGoldAccent,
					bg: accent.tierGoldBg,
					text: accent.tierGoldText,
				};
			case "diamond":
				return {
					accent: accent.tierDiamondAccent,
					bg: accent.tierDiamondBg,
					text: accent.tierDiamondText,
				};
			default:
				return {
					accent: colors.oddsBlue,
					bg: isDark ? "rgba(59, 130, 246, 0.15)" : "#dbeafe",
					text: colors.oddsBlue,
				};
		}
	}

	const fadeAnim = React.useRef(new Animated.Value(0)).current;
	const slideAnim = React.useRef(new Animated.Value(20)).current;

	React.useEffect(() => {
		if (successMsg) {
			Animated.parallel([
				Animated.timing(fadeAnim, {
					toValue: 1,
					duration: 400,
					useNativeDriver: true,
				}),
				Animated.timing(slideAnim, {
					toValue: 0,
					duration: 500,
					useNativeDriver: true,
				}),
			]).start();
		}
	}, [successMsg, fadeAnim, slideAnim]);

	if (successMsg) {
		return (
			<SafeAreaView
				edges={["top"]}
				style={[
					styles.container,
					styles.successContainer,
					{ backgroundColor: isDark ? "#020617" : "#ffffff", paddingBottom: insets.bottom },
				]}
			>
				<Animated.View
					style={[styles.successContent, { opacity: fadeAnim, transform: [{ translateY: slideAnim }] }]}
				>
					<View
						style={[styles.successIcon, { backgroundColor: isDark ? "rgba(22, 163, 74, 0.2)" : "#dcfce7" }]}
					>
						<Ionicons name="checkmark" size={40} color="#16a34a" />
					</View>
					<Text style={[styles.successTitle, { color: primaryText }]}>Plan Updated!</Text>
					<Text style={[styles.successSubtitle, { color: secondaryText }]}>{successMsg}</Text>
					<Pressable
						onPress={() => router.dismiss()}
						style={[styles.successBtn, { backgroundColor: isDark ? "#ffffff" : "#0f172a" }]}
					>
						<Text style={[styles.successBtnText, { color: isDark ? "#0f172a" : "#ffffff" }]}>
							Return to Profile
						</Text>
					</Pressable>
				</Animated.View>
			</SafeAreaView>
		);
	}

	return (
		<SafeAreaView edges={["top"]} style={[styles.container, { backgroundColor: colors.pageBg }]}>
			{/* Header */}
			<View style={[styles.header, { borderBottomColor: cardBorder, backgroundColor: cardBg }]}>
				<Pressable onPress={() => router.dismiss()} hitSlop={10} style={styles.closeBtn}>
					<Ionicons name="close" size={24} color={secondaryText} />
				</Pressable>
				<Text style={[styles.headerTitle, { color: primaryText }]}>Manage Plan</Text>
			</View>

			<ScrollView contentContainerStyle={[styles.scrollContent, { paddingBottom: 24 + insets.bottom }]}>
				<Text style={[styles.subtitle, { color: secondaryText }]}>
					Choose the plan that fits your betting style.
				</Text>

				{TIERS.map((tierConfig) => {
					const isCurrent = currentTier === tierConfig.key;
					const tc = getTierColors(tierConfig.key);

					return (
						<TouchableOpacity
							key={tierConfig.key}
							onPress={() => handleSelectTier(tierConfig.key)}
							disabled={loading}
							activeOpacity={0.7}
							style={[
								styles.tierCard,
								{
									backgroundColor: cardBg,
									borderColor: isCurrent ? tc.accent : cardBorder,
									opacity: isCurrent ? 1 : 0.8,
								},
							]}
						>
							<View style={styles.tierHeader}>
								<View style={styles.tierNameRow}>
									<Text
										style={[
											styles.tierName,
											{ color: tierConfig.key === "standard" ? primaryText : tc.text },
										]}
									>
										{tierConfig.name}
									</Text>
									{tierConfig.badge && (
										<View style={[styles.popularBadge, { backgroundColor: tc.bg }]}>
											<Text style={[styles.popularBadgeText, { color: tc.text }]}>
												{tierConfig.badge}
											</Text>
										</View>
									)}
								</View>
								<Text style={[styles.tierPrice, { color: tertiaryText }]}>{tierConfig.price}</Text>
							</View>
							<View style={styles.featureList}>
								{tierConfig.features.map((f) => (
									<View key={f.text} style={styles.featureRow}>
										<Ionicons
											name="checkmark-circle"
											size={20}
											color={f.highlight ? tc.accent : tertiaryText}
										/>
										<Text
											style={[
												styles.featureText,
												{
													color: f.highlight ? tc.text : secondaryText,
													fontWeight: f.highlight ? "700" : "400",
												},
											]}
										>
											{f.text}
										</Text>
									</View>
								))}
							</View>
							{isCurrent && (
								<View style={[styles.currentBadge, { backgroundColor: tc.bg }]}>
									<Text style={[styles.currentBadgeText, { color: tc.text }]}>Current Plan</Text>
								</View>
							)}
						</TouchableOpacity>
					);
				})}

				{loading && (
					<View style={styles.loadingOverlay}>
						<ActivityIndicator size="large" color={colors.tint} />
					</View>
				)}
			</ScrollView>
		</SafeAreaView>
	);
}

const styles = StyleSheet.create({
	container: {
		flex: 1,
	},
	successContainer: {
		alignItems: "center",
		justifyContent: "center",
		padding: 24,
	},
	successContent: {
		alignItems: "center",
		gap: 16,
	},
	successIcon: {
		width: 80,
		height: 80,
		borderRadius: 40,
		alignItems: "center",
		justifyContent: "center",
		marginBottom: 8,
	},
	successTitle: {
		fontSize: 24,
		fontWeight: "700",
		textAlign: "center",
	},
	successSubtitle: {
		fontSize: 16,
		textAlign: "center",
		marginBottom: 16,
	},
	successBtn: {
		paddingHorizontal: 32,
		paddingVertical: 12,
		borderRadius: 12,
	},
	successBtnText: {
		fontSize: 16,
		fontWeight: "700",
	},
	header: {
		paddingHorizontal: 24,
		paddingVertical: 16,
		flexDirection: "row",
		alignItems: "center",
		borderBottomWidth: 1,
	},
	closeBtn: {
		marginRight: 16,
		padding: 4,
		borderRadius: 999,
	},
	headerTitle: {
		fontSize: 20,
		fontWeight: "700",
	},
	scrollContent: {
		padding: 24,
		gap: 16,
	},
	subtitle: {
		fontSize: 14,
		marginBottom: 8,
		lineHeight: 20,
	},
	tierCard: {
		padding: 24,
		borderRadius: 16,
		borderWidth: 2,
	},
	tierHeader: {
		marginBottom: 16,
	},
	tierNameRow: {
		flexDirection: "row",
		alignItems: "center",
		gap: 8,
	},
	tierName: {
		fontSize: 24,
		fontWeight: "900",
	},
	tierPrice: {
		fontSize: 14,
		fontWeight: "500",
		marginTop: 2,
	},
	popularBadge: {
		paddingHorizontal: 8,
		paddingVertical: 3,
		borderRadius: 999,
	},
	popularBadgeText: {
		fontSize: 11,
		fontWeight: "800",
		letterSpacing: 0.5,
	},
	currentBadge: {
		marginTop: 16,
		paddingVertical: 10,
		borderRadius: 12,
		alignItems: "center",
	},
	currentBadgeText: {
		fontSize: 13,
		fontWeight: "700",
	},
	featureList: {
		gap: 8,
	},
	featureRow: {
		flexDirection: "row",
		alignItems: "center",
		gap: 12,
	},
	featureText: {
		fontSize: 15,
	},
	loadingOverlay: {
		...StyleSheet.absoluteFillObject,
		justifyContent: "center",
		alignItems: "center",
		zIndex: 50,
	},
});
