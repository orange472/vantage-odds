import React from "react";
import { StyleSheet, Text, TouchableOpacity, View, type LayoutChangeEvent } from "react-native";

import { BookPillGrid } from "@/components/common/BookPillGrid";
import { ALL_BOOKS, EV_PRESETS, FRESHNESS_PRESETS, GAME_LINES, SPORT_ORDER } from "@/components/preferences/constants";
import { IconSymbol } from "@/components/ui/IconSymbol";
import { Pill } from "@/components/ui/Pill";
import { SportIcon } from "@/components/ui/icons/SportIcon";
import { Spacing } from "@/constants/spacing";
import { Typography } from "@/constants/typography";
import { useAccentTheme, useCardTheme, useHighlightTheme, useTextTheme } from "@/hooks/useBettingTheme";
import { MainMarket, PropMarket } from "@/types/betting";
import { MARKET_LABELS, SPORT_PROPS_MAP } from "@/types/market_enums";

type MarketType = MainMarket | PropMarket;

interface MarketFeedSectionProps {
	markets: MarketType[];
	setMarkets: React.Dispatch<React.SetStateAction<MarketType[]>>;
	toggleMarket: (m: MarketType) => void;
	books: string[];
	setBooks: React.Dispatch<React.SetStateAction<string[]>>;
	toggleBook: (b: string) => void;
	requiredBooks: string[];
	toggleRequiredBook: (b: string) => void;
	minEV: number | null;
	setMinEV: (v: number | null) => void;
	freshness: number | null;
	setFreshness: (v: number | null) => void;
	onLayout?: (e: LayoutChangeEvent) => void;
}

export function MarketFeedSection({
	markets,
	setMarkets,
	toggleMarket,
	books,
	setBooks,
	toggleBook,
	requiredBooks,
	toggleRequiredBook,
	minEV,
	setMinEV,
	freshness,
	setFreshness,
	onLayout,
}: MarketFeedSectionProps) {
	const { cardBg } = useCardTheme();
	const { oddsBlue } = useAccentTheme();
	const { background: blueBg } = useHighlightTheme();
	const text = useTextTheme();

	const activeGameLines = GAME_LINES.filter((m) => markets.includes(m)).length;
	const activeProps = markets.filter((m) => Object.values(PropMarket).includes(m as PropMarket)).length;

	return (
		<View style={[styles.card, { backgroundColor: cardBg }]} onLayout={onLayout}>
			<View style={styles.titleRow}>
				<View style={[styles.iconBox, { backgroundColor: blueBg }]}>
					<IconSymbol name="chart.bar.fill" size={16} color={oddsBlue} />
				</View>
				<Text style={{ fontSize: 15, fontWeight: "600", color: text.sectionTitle }}>Market Feed</Text>
			</View>

			{/* Game Lines */}
			<View style={styles.field}>
				<View style={styles.fieldHeader}>
					<Text style={[Typography.labelSmall, { color: text.fieldLabel }]}>Game Lines</Text>
					{activeGameLines > 0 ? (
						<TouchableOpacity
							onPress={() =>
								setMarkets((prev) => prev.filter((m) => !GAME_LINES.includes(m as MainMarket)))
							}
						>
							<Text style={[Typography.labelMedium, { color: oddsBlue }]}>Clear ({activeGameLines})</Text>
						</TouchableOpacity>
					) : (
						<Text style={[Typography.labelMedium, { color: text.subsectionTitle }]}>None selected</Text>
					)}
				</View>
				<View style={styles.pillRow}>
					{GAME_LINES.map((m) => (
						<Pill
							key={m}
							size="compact"
							label={MARKET_LABELS[m] || m}
							selected={markets.includes(m)}
							onPress={() => toggleMarket(m)}
						/>
					))}
				</View>
			</View>

			{/* Player Props */}
			<View style={styles.field}>
				<View style={styles.fieldHeader}>
					<Text style={[Typography.labelSmall, { color: text.fieldLabel }]}>Player Props</Text>
					{activeProps > 0 ? (
						<TouchableOpacity
							onPress={() =>
								setMarkets((prev) =>
									prev.filter((m) => !Object.values(PropMarket).includes(m as PropMarket)),
								)
							}
						>
							<Text style={[Typography.labelMedium, { color: text.pillPurpleText }]}>
								Clear ({activeProps})
							</Text>
						</TouchableOpacity>
					) : (
						<Text style={[Typography.labelMedium, { color: text.subsectionTitle }]}>None selected</Text>
					)}
				</View>
			</View>

			{/* Sport-grouped props */}
			{(() => {
				const renderedProps = new Set<PropMarket>();
				return SPORT_ORDER.map((sport) => {
					const allProps = SPORT_PROPS_MAP[sport];
					if (!allProps || allProps.length === 0) return null;
					const uniqueProps = allProps.filter((p) => !renderedProps.has(p));
					if (uniqueProps.length === 0) return null;
					uniqueProps.forEach((p) => renderedProps.add(p));
					return (
						<View key={sport} style={styles.sportGroup}>
							<View style={styles.sportHeader}>
								<SportIcon sport={sport} size={18} />
								<Text style={[Typography.labelSmall, { color: text.subsectionTitle }]}>{sport}</Text>
							</View>
							<View style={styles.pillRow}>
								{uniqueProps.map((m) => (
									<Pill
										key={`${sport}-${m}`}
										size="compact"
										label={MARKET_LABELS[m] || m}
										variant={markets.includes(m) ? "purple" : "default"}
										onPress={() => toggleMarket(m)}
									/>
								))}
							</View>
						</View>
					);
				});
			})()}

			{/* Sportsbooks */}
			<View style={styles.field}>
				<View style={styles.fieldHeader}>
					<Text style={[Typography.labelSmall, { color: text.fieldLabel }]}>Sportsbooks</Text>
					{books.length > 0 ? (
						<TouchableOpacity onPress={() => setBooks([])}>
							<Text style={[Typography.labelMedium, { color: oddsBlue }]}>Clear ({books.length})</Text>
						</TouchableOpacity>
					) : (
						<Text style={[Typography.labelMedium, { color: text.subsectionTitle }]}>All shown</Text>
					)}
				</View>
				<BookPillGrid
					books={ALL_BOOKS}
					selectedBooks={books}
					requiredBooks={requiredBooks}
					onToggle={toggleBook}
					onToggleRequired={toggleRequiredBook}
				/>
			</View>

			{/* Min EV Threshold */}
			<View style={styles.field}>
				<Text style={[Typography.labelSmall, { color: text.fieldLabel }]}>Min EV Threshold</Text>
				<View style={styles.pillRow}>
					{EV_PRESETS.map((p) => (
						<Pill
							key={p.label}
							size="compact"
							label={p.label}
							selected={minEV === p.value}
							onPress={() => setMinEV(p.value)}
						/>
					))}
				</View>
			</View>

			{/* Freshness */}
			<View style={styles.field}>
				<Text style={[Typography.labelSmall, { color: text.fieldLabel }]}>Freshness</Text>
				<View style={styles.pillRow}>
					{FRESHNESS_PRESETS.map((p) => (
						<Pill
							key={p.label}
							size="compact"
							label={p.label}
							selected={freshness === p.value}
							onPress={() => setFreshness(p.value)}
						/>
					))}
				</View>
			</View>
		</View>
	);
}

const styles = StyleSheet.create({
	card: { gap: Spacing.lg, padding: Spacing.lg },
	titleRow: { flexDirection: "row", alignItems: "center", gap: 10 },
	iconBox: {
		width: 32,
		height: 32,
		borderRadius: 999,
		alignItems: "center",
		justifyContent: "center",
	},
	field: { gap: 8 },
	fieldHeader: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
	},
	pillRow: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
	sportGroup: { gap: 6 },
	sportHeader: { flexDirection: "row", alignItems: "center", gap: 6 },
});
