import { useAccentTheme, useCardTheme, useEVTheme, useSectionTheme } from "@/hooks/useBettingTheme";
import { ArbitrageDetail } from "@/types/betting";
import { formatBookName } from "@/utils/format";
import { formatOdds } from "@/utils/odds";
import { useState } from "react";
import { StyleSheet, Text, TextInput, View } from "react-native";

interface StakeCalculatorProps {
	arb: ArbitrageDetail;
	defaultStake?: number;
}

export function StakeCalculator({ arb, defaultStake = 100 }: StakeCalculatorProps) {
	const [totalStake, setTotalStake] = useState("");
	const { primaryText, secondaryText, tertiaryText, cardBg } = useCardTheme();
	const { background: sectionBg, border: sectionBorder } = useSectionTheme();
	const evTheme = useEVTheme();
	const { oddsBlue } = useAccentTheme();

	const inputStake = parseFloat(totalStake) || defaultStake;

	// Calculate stake amounts (Equal Payout Strategy)
	// stake1 * odds1 = stake2 * odds2
	const stake1 = (inputStake * arb.bet_2_odds) / (arb.bet_1_odds + arb.bet_2_odds);
	const stake2 = inputStake - stake1;

	// Calculate profit
	const payout1 = stake1 * arb.bet_1_odds;
	const payout2 = stake2 * arb.bet_2_odds;
	const avgPayout = (payout1 + payout2) / 2;
	const expectedProfit = avgPayout - inputStake;

	return (
		<View
			style={[
				styles.container,
				{
					backgroundColor: cardBg,
				},
			]}
		>
			<Text style={[styles.title, { color: primaryText }]}>Stake Calculator</Text>
			<Text style={[styles.subtitle, { color: secondaryText }]}>
				Enter your total stake to see how to split it.
			</Text>

			<View style={styles.inputRow}>
				<Text style={[styles.inputLabel, { color: secondaryText }]}>Total Stake</Text>
				<View style={[styles.inputWrapper, { borderColor: sectionBorder, backgroundColor: sectionBg }]}>
					<Text style={styles.dollarSign}>$</Text>
					<TextInput
						style={[styles.input, { color: primaryText }]}
						value={totalStake}
						onChangeText={setTotalStake}
						keyboardType="numeric"
						placeholder={defaultStake.toString()}
						placeholderTextColor={tertiaryText}
					/>
				</View>
				<Text style={[styles.hint, { color: tertiaryText }]}>Calculated for roughly equal payouts.</Text>
			</View>

			<View style={styles.betsContainer}>
				{[
					{ label: arb.bet_1_team, odds: arb.bet_1_odds, book: arb.bet_1_book, stake: stake1 },
					{ label: arb.bet_2_team, odds: arb.bet_2_odds, book: arb.bet_2_book, stake: stake2 },
				].map((bet, idx) => (
					<View key={idx} style={[styles.betRow, { backgroundColor: sectionBg, borderColor: sectionBorder }]}>
						<View style={styles.betInfo}>
							<Text
								style={[styles.betTeam, { color: primaryText }]}
								numberOfLines={2}
								ellipsizeMode="tail"
							>
								{bet.label}
							</Text>
							<View style={styles.betSubHeader}>
								<Text style={[styles.betOdds, { color: oddsBlue }]}>{formatOdds(bet.odds)}</Text>
								<Text
									style={[styles.betBooks, { color: secondaryText }]}
									numberOfLines={1}
									ellipsizeMode="tail"
								>
									{" • "}
									{formatBookName(bet.book)}
								</Text>
							</View>
						</View>
						<View style={styles.betStake}>
							<Text style={[styles.stakeValue, { color: primaryText }]}>${bet.stake.toFixed(2)}</Text>
							<Text style={[styles.stakeLabel, { color: tertiaryText }]}>Stake</Text>
						</View>
					</View>
				))}
			</View>

			{/* Profit Summary */}
			<View style={[styles.summaryContainer, { borderColor: sectionBorder }]}>
				<View style={styles.summaryRow}>
					<Text style={[styles.summaryLabel, { color: secondaryText }]}>Total Stake</Text>
					<Text style={[styles.summaryValue, { color: primaryText }]}>${inputStake.toFixed(2)}</Text>
				</View>
				<View style={styles.summaryRow}>
					<Text style={[styles.summaryLabel, { color: secondaryText }]}>Guaranteed Payout</Text>
					<Text style={[styles.summaryValue, { color: primaryText }]}>${avgPayout.toFixed(2)}</Text>
				</View>
				<View style={[styles.profitBox, { backgroundColor: evTheme.positiveBg }]}>
					<Text style={[styles.profitLabel, { color: evTheme.positiveText }]}>Profit</Text>
					<Text style={[styles.profitValue, { color: evTheme.positiveText }]}>
						+${expectedProfit.toFixed(2)}
					</Text>
				</View>
			</View>
		</View>
	);
}

const styles = StyleSheet.create({
	container: {
		marginHorizontal: -16,
		paddingHorizontal: 16,
		paddingVertical: 20,
		marginBottom: 8,
	},
	title: {
		fontSize: 18,
		fontWeight: "700",
		marginBottom: 4,
	},
	subtitle: {
		fontSize: 14,
		marginBottom: 16,
	},
	inputRow: {
		marginBottom: 20,
	},
	inputLabel: {
		fontSize: 14,
		fontWeight: "600",
		marginBottom: 8,
	},
	inputWrapper: {
		flexDirection: "row",
		alignItems: "center",
		borderWidth: 1,
		borderRadius: 12,
		paddingHorizontal: 16,
	},
	dollarSign: {
		fontSize: 20,
		color: "#6b7280",
		marginRight: 8,
	},
	input: {
		flex: 1,
		fontSize: 24,
		fontWeight: "600",
		paddingVertical: 14,
	},
	hint: {
		fontSize: 11,
		marginTop: 6,
	},
	betsContainer: {
		gap: 12,
	},
	betRow: {
		borderRadius: 12,
		padding: 12,
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "flex-start",
		gap: 12,
		borderWidth: 1,
	},
	betInfo: {
		flex: 1,
	},
	betTeam: {
		fontSize: 14,
		fontWeight: "700",
		marginBottom: 4,
	},
	betSubHeader: {
		flexDirection: "row",
		alignItems: "center",
	},
	betOdds: {
		fontSize: 12,
		fontWeight: "600",
	},
	betBooks: {
		fontSize: 12,
		flex: 1,
	},
	betStake: {
		alignItems: "flex-end",
		minWidth: 80,
	},
	stakeValue: {
		fontSize: 16,
		fontWeight: "700",
	},
	stakeLabel: {
		fontSize: 11,
	},
	summaryContainer: {
		borderTopWidth: 1,
		paddingTop: 16,
		marginTop: 16,
	},
	summaryRow: {
		flexDirection: "row",
		justifyContent: "space-between",
		marginBottom: 8,
	},
	summaryLabel: {
		fontSize: 14,
	},
	summaryValue: {
		fontSize: 14,
		fontWeight: "600",
	},
	profitBox: {
		flexDirection: "row",
		justifyContent: "space-between",
		alignItems: "center",
		marginTop: 8,
		marginHorizontal: -4,
		paddingHorizontal: 12,
		paddingVertical: 12,
		borderRadius: 8,
	},
	profitLabel: {
		fontSize: 16,
		fontWeight: "700",
	},
	profitValue: {
		fontSize: 16,
		fontWeight: "700",
	},
});
