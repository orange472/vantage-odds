import { Typography, type TypographyVariant } from "@/constants/typography";
import { useCardTheme } from "@/hooks/useBettingTheme";
import React from "react";
import { Text, type TextProps } from "react-native";

interface ThemedTextProps extends TextProps {
	/** Typography preset from the design system scale. */
	variant?: TypographyVariant;
	/** Explicit color override. Defaults to primaryText from theme. */
	color?: string;
}

/**
 * Themed text component with built-in typography scale.
 *
 * Usage:
 *   <ThemedText variant="titleSmall">Card Title</ThemedText>
 *   <ThemedText variant="bodySmall" color={secondaryText}>Subtitle</ThemedText>
 *   <ThemedText variant="labelSmall">UPPERCASE LABEL</ThemedText>
 *
 * Falls back to bodyMedium if no variant is specified.
 */
export function ThemedText({ variant = "bodyMedium", color, style, ...rest }: ThemedTextProps) {
	const { primaryText } = useCardTheme();
	const preset = Typography[variant];

	return <Text style={[preset, { color: color ?? primaryText }, style]} {...rest} />;
}
