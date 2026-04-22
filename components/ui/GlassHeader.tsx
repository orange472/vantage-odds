import { useCardTheme } from "@/hooks/useBettingTheme";
import { GlassView, isLiquidGlassAvailable } from "expo-glass-effect";
import React from "react";
import { StyleSheet, View, type StyleProp, type ViewStyle } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

interface GlassHeaderProps {
	children: React.ReactNode;
	/** Extra top padding beyond the safe area insets (default: 0). */
	paddingTop?: number;
	/** Container style overrides (paddingHorizontal, paddingBottom, flexDirection, etc.). */
	style?: StyleProp<ViewStyle>;
}

/**
 * Extend the GlassView a few px past the screen top so the liquid glass
 * top border is hidden behind the device bezel. Only the bottom border
 * (the natural header divider) remains visible.
 */
const GLASS_BLEED = 4;

/**
 * Lower-level glass header primitive that encapsulates:
 *   - Safe area insets (paddingTop)
 *   - GlassView / View conditional (iOS 26+ vs fallback)
 *   - Top-border bleed hide for GlassView
 *   - Solid cardBg + 1px bottom border fallback
 *
 * Higher-level components like DetailHeader build on top of this.
 *
 * Usage:
 *   <GlassHeader paddingTop={Spacing.lg} style={styles.header}>
 *     <Text>Title</Text>
 *   </GlassHeader>
 */
export function GlassHeader({ children, paddingTop = 0, style }: GlassHeaderProps) {
	const { cardBg, cardBorder } = useCardTheme();
	const insets = useSafeAreaInsets();
	const useGlass = isLiquidGlassAvailable();
	const Container = useGlass ? GlassView : View;

	return (
		<Container
			style={[
				styles.base,
				useGlass
					? { paddingTop: insets.top + paddingTop + GLASS_BLEED, marginTop: -GLASS_BLEED }
					: {
							paddingTop: insets.top + paddingTop,
							backgroundColor: cardBg,
							borderBottomWidth: 1,
							borderBottomColor: cardBorder,
						},
				style,
			]}
		>
			{children}
		</Container>
	);
}

const styles = StyleSheet.create({
	base: {
		zIndex: 10,
	},
});
