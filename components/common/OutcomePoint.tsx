import React, { memo } from "react";
import { Text } from "react-native";

import { useThemeColors } from "@/hooks/useBettingTheme";
interface OutcomePointProps {
	point: number | null | undefined;
	isDark: boolean;
	fontSize?: number;
}

/**
 * Displays a formatted outcome point value (e.g., "+45" or "-3.5").
 * Returns null if point is null, undefined, or 0.
 */
export const OutcomePoint: React.FC<OutcomePointProps> = memo(({ point, isDark, fontSize = 16 }) => {
	const { secondaryText } = useThemeColors();
	if (point === null || point === undefined || point === 0) return null;

	return (
		<Text style={{ color: isDark ? secondaryText : "#475569", fontWeight: "700", fontSize }}>
			{` ${point > 0 ? "+" : ""}${point}`}
		</Text>
	);
});

OutcomePoint.displayName = "OutcomePoint";
