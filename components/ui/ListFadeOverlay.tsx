import { colorToRgba } from "@/utils/color";
import { LinearGradient } from "expo-linear-gradient";
import React from "react";
import { StyleSheet } from "react-native";

interface ListFadeOverlayProps {
	/** The background color to fade from (e.g. pageBg or cardBg). */
	color: string;
	/** Whether to show the overlay. */
	visible: boolean;
	/** Where to place the gradient. */
	position?: "bottom" | "top";
}

/**
 * Fades the edge of a scrollable list to signal more content.
 *
 * Place inside a `position: 'relative'` parent alongside the ScrollView/FlashList.
 * Uses `pointerEvents="none"` so touches pass through.
 */
export function ListFadeOverlay({ color, visible, position = "bottom" }: ListFadeOverlayProps) {
	if (!visible) return null;

	const colors =
		position === "bottom"
			? ([colorToRgba(color, 0), colorToRgba(color, 0.75)] as const)
			: ([colorToRgba(color, 0.75), colorToRgba(color, 0)] as const);

	return (
		<LinearGradient
			colors={colors}
			pointerEvents="none"
			style={[styles.gradient, position === "bottom" ? styles.bottom : styles.top]}
		/>
	);
}

const styles = StyleSheet.create({
	gradient: {
		position: "absolute",
		left: 0,
		right: 0,
		height: 24,
		zIndex: 1,
	},
	bottom: { bottom: 0 },
	top: { top: 0 },
});
