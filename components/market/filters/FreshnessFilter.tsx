import React from "react";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";

import { BaseSlider } from "@/components/ui/BaseSlider";
import { Radius, Spacing } from "@/constants/spacing";
import { Typography } from "@/constants/typography";
import { useAccentTheme, useCardTheme, useSectionTheme } from "@/hooks/useBettingTheme";
import { selectHasPendingArbFreshness, selectHasPendingFreshness, useFilterStore } from "@/stores/filterStore";

// ---------------------------------------------------------------------------
// Step definitions
// ---------------------------------------------------------------------------

const STEPS: { label: string; value: number | null }[] = [
	{ label: "15s", value: 15 },
	{ label: "30s", value: 30 },
	{ label: "1m", value: 60 },
	{ label: "5m", value: 300 },
	{ label: "15m", value: 900 },
	{ label: "30m", value: 1800 },
	{ label: "1h", value: 3600 },
	{ label: "Any", value: null },
];

/** Map a staged value to its step index (defaults to last = "Any"). */
function valueToIndex(value: number | null): number {
	if (value === null) return STEPS.length - 1;
	const idx = STEPS.findIndex((s) => s.value === value);
	return idx >= 0 ? idx : STEPS.length - 1;
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

interface FreshnessFilterProps {
	feed?: "market" | "arb";
}

export function FreshnessFilter({ feed = "market" }: FreshnessFilterProps) {
	const { cardBorder, secondaryText } = useCardTheme();
	const { oddsBlue } = useAccentTheme();
	const { background: sectionBg } = useSectionTheme();

	const staged = useFilterStore((s) => (feed === "arb" ? s.arbStagedMaxStaleOldest : s.stagedMaxStaleOldest));
	const setStaged = useFilterStore((s) =>
		feed === "arb" ? s.setArbStagedMaxStaleOldest : s.setStagedMaxStaleOldest,
	);
	const applyFilter = useFilterStore((s) => (feed === "arb" ? s.applyArbFreshnessFilter : s.applyFreshnessFilter));
	const resetFilter = useFilterStore((s) => (feed === "arb" ? s.resetArbFreshnessFilter : s.resetFreshnessFilter));
	const hasPending = useFilterStore(feed === "arb" ? selectHasPendingArbFreshness : selectHasPendingFreshness);

	return (
		<View style={styles.container}>
			<BaseSlider
				steps={STEPS}
				value={staged}
				onValueChange={setStaged}
				valueToIndex={valueToIndex}
				title="Show odds updated within:"
			/>

			{/* Divider before actions */}
			<View style={[styles.divider, { backgroundColor: cardBorder }]} />

			{/* Action buttons */}
			<View style={styles.actions}>
				<TouchableOpacity
					onPress={resetFilter}
					activeOpacity={0.7}
					style={[styles.actionBtn, { backgroundColor: sectionBg, borderColor: cardBorder }]}
				>
					<Text style={[styles.actionText, { color: secondaryText }]}>Reset</Text>
				</TouchableOpacity>

				<TouchableOpacity
					onPress={applyFilter}
					activeOpacity={0.7}
					disabled={!hasPending}
					style={[
						styles.actionBtn,
						{
							backgroundColor: hasPending ? oddsBlue : sectionBg,
							borderColor: hasPending ? oddsBlue : cardBorder,
							opacity: hasPending ? 1 : 0.5,
						},
					]}
				>
					<Text
						style={[
							styles.actionText,
							{ color: hasPending ? "#fff" : secondaryText, fontWeight: hasPending ? "700" : "500" },
						]}
					>
						Apply
					</Text>
				</TouchableOpacity>
			</View>
		</View>
	);
}

// ---------------------------------------------------------------------------
// Styles
// ---------------------------------------------------------------------------

const styles = StyleSheet.create({
	container: {
		gap: Spacing.md,
		paddingVertical: Spacing.xs,
	},
	divider: {
		height: 1,
		marginBottom: Spacing.sm,
	},
	actions: {
		flexDirection: "row",
		justifyContent: "flex-end",
		gap: Spacing.sm,
	},
	actionBtn: {
		paddingHorizontal: Spacing.lg,
		paddingVertical: Spacing.sm,
		borderRadius: Radius.md,
		borderWidth: 1,
	},
	actionText: {
		...Typography.bodySmall,
		fontWeight: "500",
	},
});
