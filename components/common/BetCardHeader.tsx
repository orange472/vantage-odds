import { memo } from "react";
import { StyleSheet, Text, View } from "react-native";

import { SportIcon } from "@/components/ui/icons/SportIcon";
import { SPORTS_CONFIG } from "@/constants/sports";
import { useCardTheme } from "@/hooks/useBettingTheme";
import { MARKET_LABELS, PERIOD_LABELS } from "@/types/betting";

interface BetCardHeaderProps {
	sportKey: string;
	marketKey: string;
	period?: string | null;
	badge?: React.ReactNode;
	trailing?: React.ReactNode;
	isLive?: boolean;
}

export const BetCardHeader = memo(function BetCardHeader({
	sportKey,
	marketKey,
	period,
	badge,
	trailing,
	isLive,
}: BetCardHeaderProps) {
	const { tertiaryText, secondaryText } = useCardTheme();

	return (
		<View style={styles.header}>
			<View style={styles.marketAnchorRow}>
				<View style={styles.marketPill}>
					<SportIcon sport={sportKey} size={22} color={tertiaryText} />
					<Text
						style={[styles.marketHeaderText, { color: tertiaryText, fontWeight: "700" }]}
						numberOfLines={1}
					>
						{SPORTS_CONFIG.find((s) => s.key === sportKey)?.label || sportKey.replace(/_/g, " ")}
					</Text>
					<Text style={{ color: secondaryText, fontWeight: "700" }}>•</Text>
					<Text style={[styles.marketHeaderText, { color: secondaryText, flexShrink: 1 }]} numberOfLines={1}>
						{period != null && PERIOD_LABELS[period]} {MARKET_LABELS[marketKey] || marketKey}
					</Text>
				</View>
			</View>

			<View style={styles.rightSection}>
				{badge}
				{trailing}
			</View>
		</View>
	);
});

const styles = StyleSheet.create({
	header: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
	},
	marketAnchorRow: {
		flex: 1,
		flexDirection: "row",
		alignItems: "center",
		gap: 8,
	},
	marketPill: {
		flex: 1,
		flexDirection: "row",
		alignItems: "center",
		gap: 6,
	},
	marketHeaderText: {
		fontSize: 12,
		fontWeight: "700",
		textTransform: "uppercase",
		letterSpacing: 0.5,
	},
	rightSection: {
		flexDirection: "row",
		alignItems: "center",
		gap: 8,
	},
});
