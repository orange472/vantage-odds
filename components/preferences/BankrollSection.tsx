import { Ionicons } from "@expo/vector-icons";
import React from "react";
import { StyleSheet, Text, TextInput, View, type LayoutChangeEvent } from "react-native";

import { KellySlider } from "@/components/preferences/KellySlider";
import { Spacing } from "@/constants/spacing";
import { useCardTheme, useEVTheme, useTextTheme } from "@/hooks/useBettingTheme";

interface BankrollSectionProps {
	bankroll: string;
	onBankrollChange: (value: string) => void;
	kelly: number;
	onKellyChange: (value: number) => void;
	onKellyDragStart?: () => void;
	onKellyDragEnd?: () => void;
	onLayout?: (e: LayoutChangeEvent) => void;
}

export function BankrollSection({
	bankroll,
	onBankrollChange,
	kelly,
	onKellyChange,
	onKellyDragStart,
	onKellyDragEnd,
	onLayout,
}: BankrollSectionProps) {
	const { cardBg } = useCardTheme();
	const { positiveBg: greenBg, positiveText: greenText } = useEVTheme();
	const text = useTextTheme();

	return (
		<View style={[styles.card, { backgroundColor: cardBg }]} onLayout={onLayout}>
			<View style={styles.titleRow}>
				<View style={[styles.iconBox, { backgroundColor: greenBg }]}>
					<Ionicons name="cash-outline" size={16} color={greenText} />
				</View>
				<Text style={[styles.title, { color: text.sectionTitle }]}>Bankroll & Sizing</Text>
			</View>

			<View style={styles.field}>
				<Text style={[styles.fieldLabel, { color: text.fieldLabel }]}>Bankroll</Text>
				<View style={[styles.bankrollRow, { backgroundColor: text.inputBg }]}>
					<View style={styles.dollarBox}>
						<Text style={[styles.dollarSign, { color: text.inputPlaceholder }]}>$</Text>
					</View>
					<TextInput
						style={[styles.bankrollInput, { color: text.inputText }]}
						value={bankroll}
						onChangeText={onBankrollChange}
						keyboardType="numeric"
						placeholder="100"
						placeholderTextColor={text.inputPlaceholder}
					/>
				</View>
			</View>

			<View style={styles.field}>
				<Text style={[styles.fieldLabel, { color: text.fieldLabel }]}>Kelly Fraction</Text>
				<KellySlider
					value={kelly}
					onChange={onKellyChange}
					onDragStart={onKellyDragStart}
					onDragEnd={onKellyDragEnd}
				/>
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
	title: { fontSize: 15, fontWeight: "600" },
	field: { gap: 8 },
	fieldLabel: {
		fontSize: 11,
		fontWeight: "600",
		letterSpacing: 0.5,
		textTransform: "uppercase",
	},
	bankrollRow: {
		flexDirection: "row",
		alignItems: "center",
		borderRadius: 10,
		height: 40,
	},
	dollarBox: {
		width: 36,
		height: 40,
		alignItems: "center",
		justifyContent: "center",
	},
	dollarSign: { fontSize: 16, fontWeight: "700" },
	bankrollInput: {
		flex: 1,
		fontSize: 16,
		fontWeight: "600",
		height: 40,
		paddingRight: 12,
	},
});
