import { GlassHeader } from "@/components/ui/GlassHeader";
import { HitSlop, Spacing } from "@/constants/spacing";
import { LetterSpacing, Typography } from "@/constants/typography";
import { useCardTheme } from "@/hooks/useBettingTheme";
import { Ionicons } from "@expo/vector-icons";
import React from "react";
import { StyleSheet, Text, TouchableOpacity, View } from "react-native";

interface DetailHeaderProps {
	title: string;
	subtitle: string;
	onBack: () => void;
	trailing?: React.ReactNode;
	children?: React.ReactNode;
}

export function DetailHeader({ title, subtitle, onBack, trailing, children }: DetailHeaderProps) {
	const { primaryText, secondaryText, tertiaryText } = useCardTheme();

	return (
		<GlassHeader style={{ paddingBottom: Spacing.sm }}>
			<View style={styles.contentRow}>
				<TouchableOpacity onPress={onBack} style={styles.backButton} hitSlop={HitSlop.sm}>
					<Ionicons name="arrow-back" size={20} color={secondaryText} />
				</TouchableOpacity>
				<View style={styles.titleContainer}>
					<Text style={[styles.subtitle, { color: tertiaryText }]} numberOfLines={1}>
						{subtitle}
					</Text>
					<Text style={[styles.title, { color: primaryText }]} numberOfLines={1}>
						{title}
					</Text>
				</View>
				{trailing}
			</View>

			{children}
		</GlassHeader>
	);
}

const styles = StyleSheet.create({
	contentRow: {
		paddingHorizontal: Spacing.lg,
		paddingVertical: Spacing.md,
		flexDirection: "row",
		alignItems: "center",
	},
	backButton: {
		marginRight: Spacing.md,
		padding: Spacing.sm,
	},
	titleContainer: {
		flex: 1,
	},
	subtitle: {
		...Typography.labelSmall,
		letterSpacing: LetterSpacing.wide,
	},
	title: {
		...Typography.titleSmall,
	},
});
