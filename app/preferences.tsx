import { Ionicons } from "@expo/vector-icons";
import { router } from "expo-router";
import React, { useCallback, useRef, useState } from "react";
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";

import { GlassHeader } from "@/components/ui/GlassHeader";

import { ArbFeedSection } from "@/components/preferences/ArbFeedSection";
import { BankrollSection } from "@/components/preferences/BankrollSection";
import { MarketFeedSection } from "@/components/preferences/MarketFeedSection";
import { ListFadeOverlay } from "@/components/ui/ListFadeOverlay";
import { Spacing } from "@/constants/spacing";
import { LetterSpacing, Typography } from "@/constants/typography";
import { useAccentTheme, useCardTheme, useTextTheme } from "@/hooks/useBettingTheme";
import { usePreferencesForm } from "@/hooks/usePreferencesForm";
import { useSafeAreaInsets } from "react-native-safe-area-context";

const SECTIONS = [
	{ key: "bankroll", label: "Bankroll" },
	{ key: "market", label: "Market Feed" },
	{ key: "arb", label: "Arb Feed" },
] as const;

export default function PreferencesScreen() {
	const insets = useSafeAreaInsets();
	const { pageBg, cardBorder, primaryText, secondaryText } = useCardTheme();
	const { oddsBlue, oddsBlueBg } = useAccentTheme();
	const text = useTextTheme();
	const form = usePreferencesForm();

	const [scrollEnabled, setScrollEnabled] = useState(true);
	const [showFade, setShowFade] = useState(true);
	const scrollViewRef = useRef<ScrollView>(null);
	const sectionYRef = useRef<Record<string, number>>({});
	const [activeSection, setActiveSection] = useState("bankroll");

	const scrollToSection = useCallback((key: string) => {
		const y = sectionYRef.current[key];
		if (y !== undefined && scrollViewRef.current) {
			scrollViewRef.current.scrollTo({ y, animated: true });
		}
	}, []);

	return (
		<View style={[styles.outer, { backgroundColor: pageBg }]}>
			<GlassHeader>
				{/* Header */}
				<View style={styles.header}>
					<View style={styles.headerRow}>
						<TouchableOpacity onPress={() => router.back()} style={styles.backBtn}>
							<Ionicons name="arrow-back" size={24} color={secondaryText} />
						</TouchableOpacity>
						<View style={{ flex: 1 }}>
							<Text style={[Typography.labelSmall, { fontWeight: "700", letterSpacing: LetterSpacing.wide, color: text.subsectionTitle }]}>SETTINGS</Text>
							<Text style={[Typography.titleSmall, { color: primaryText }]}>Preferences</Text>
						</View>
						<TouchableOpacity
							onPress={form.handleSave}
							disabled={form.saving || !form.isDirty}
							activeOpacity={0.7}
							style={[
								styles.saveBtn,
								{ backgroundColor: form.isDirty ? oddsBlue : text.buttonDisabledBg },
							]}
						>
							<Text
								style={[Typography.titleXSmall, { color: form.isDirty ? "#fff" : text.buttonDisabledText }]}
							>
								{form.saving ? "Saving..." : "Save"}
							</Text>
						</TouchableOpacity>
					</View>
				</View>

				{/* Table of Contents */}
				<View style={styles.tocBar}>
					{SECTIONS.map((s) => {
						const isActive = activeSection === s.key;
						return (
							<TouchableOpacity
								key={s.key}
								onPress={() => scrollToSection(s.key)}
								activeOpacity={0.7}
								style={[
									styles.tocPill,
									{
										backgroundColor: isActive ? oddsBlueBg : "transparent",
										borderColor: isActive ? oddsBlue : cardBorder,
									},
								]}
							>
								<Text style={[Typography.labelMedium, { color: isActive ? oddsBlue : secondaryText }]}>
									{s.label}
								</Text>
							</TouchableOpacity>
						);
					})}
				</View>
			</GlassHeader>

			<View style={[styles.scrollWrapper, { backgroundColor: pageBg }]}>
				<ScrollView
					ref={scrollViewRef}
					style={styles.scroll}
					contentContainerStyle={styles.scrollContent}
					keyboardShouldPersistTaps="handled"
					scrollEnabled={scrollEnabled}
					onScroll={(e) => {
						const y = e.nativeEvent.contentOffset.y;
						const contentHeight = e.nativeEvent.contentSize.height;
						const layoutHeight = e.nativeEvent.layoutMeasurement.height;
						const pos = sectionYRef.current;
						const isAtBottom = y + layoutHeight >= contentHeight - 30;

						setShowFade(!isAtBottom);

						let current = "bankroll";
						if (isAtBottom && pos.arb !== undefined) current = "arb";
						else if (pos.arb !== undefined && y >= pos.arb - 20) current = "arb";
						else if (pos.market !== undefined && y >= pos.market - 20) current = "market";
						setActiveSection(current);
					}}
					scrollEventThrottle={16}
				>
					<BankrollSection
						bankroll={form.prefBankroll}
						onBankrollChange={form.setPrefBankroll}
						kelly={form.prefKelly}
						onKellyChange={form.setPrefKelly}
						onKellyDragStart={() => setScrollEnabled(false)}
						onKellyDragEnd={() => setScrollEnabled(true)}
						onLayout={(e) => {
							sectionYRef.current.bankroll = e.nativeEvent.layout.y;
						}}
					/>

					<MarketFeedSection
						markets={form.prefMarkets}
						setMarkets={form.setPrefMarkets}
						toggleMarket={form.toggleMarket}
						books={form.prefBooks}
						setBooks={form.setPrefBooks}
						toggleBook={form.toggleBook}
						requiredBooks={form.prefRequiredBooks}
						toggleRequiredBook={form.toggleRequiredBook}
						minEV={form.prefMinEV}
						setMinEV={form.setPrefMinEV}
						freshness={form.prefFreshness}
						setFreshness={form.setPrefFreshness}
						onLayout={(e) => {
							sectionYRef.current.market = e.nativeEvent.layout.y;
						}}
					/>

					<ArbFeedSection
						freshness={form.prefArbFreshness}
						setFreshness={form.setPrefArbFreshness}
						books={form.prefArbBooks}
						setBooks={form.setPrefArbBooks}
						toggleBook={form.toggleArbBook}
						requiredBooks={form.prefArbRequiredBooks}
						toggleRequiredBook={form.toggleArbRequiredBook}
						onLayout={(e) => {
							sectionYRef.current.arb = e.nativeEvent.layout.y;
						}}
					/>

					<View style={{ height: insets.bottom + 16 }} />
				</ScrollView>

				<ListFadeOverlay color={pageBg} visible={showFade} />
			</View>
		</View>
	);
}

const styles = StyleSheet.create({
	outer: { flex: 1 },
	header: {
		paddingHorizontal: Spacing.lg,
		paddingVertical: Spacing.md,
		paddingBottom: Spacing.sm,
	},
	headerRow: { flexDirection: "row", alignItems: "center" },
	backBtn: { marginRight: Spacing.md, padding: 4 },
	saveBtn: {
		paddingHorizontal: 20,
		paddingVertical: 8,
		borderRadius: 20,
	},
	tocBar: {
		flexDirection: "row",
		gap: Spacing.sm,
		paddingHorizontal: Spacing.lg,
		paddingVertical: Spacing.sm,
	},
	tocPill: {
		paddingHorizontal: Spacing.md,
		paddingVertical: 6,
		borderRadius: 9999,
		borderWidth: 1,
	},
	scrollWrapper: {
		flex: 1,
		position: "relative" as const,
	},
	scroll: { flex: 1 },
	scrollContent: {
		paddingVertical: Spacing.sm,
		gap: Spacing.sm,
	},
});
