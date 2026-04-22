import React, { memo, useMemo } from "react";
import { StyleSheet, Text, View } from "react-native";

import { useCardTheme, useThemeColors } from "@/hooks/useBettingTheme";

interface BetAvatarProps {
	/** Player name - if present, always shows single avatar */
	playerName?: string | null;
	/** Team name for single avatar display */
	teamName?: string | null;
	/** Market key (e.g., "total", "moneyline", "spread") */
	marketKey?: string;
	/** Home team name for dual avatars */
	homeTeam?: string | null;
	/** Away team name for dual avatars */
	awayTeam?: string | null;
	/** Event title (used for parsing team names) */
	eventTitle?: string;
	/** Outcome name (used for single avatar in spreads/h2h) */
	outcomeName?: string;
	/** Avatar size in pixels */
	size?: number;
	/** Font size for initials */
	fontSize?: number;
	/**
	 * If true, always show dual avatars for team matchups (non-player markets).
	 * Use for arbitrage contexts where both sides are always involved.
	 * Default: false (only totals show dual avatars)
	 */
	showBothTeams?: boolean;
}

const COLORS = [
	"#ef4444",
	"#f97316",
	"#f59e0b",
	"#84cc16",
	"#10b981",
	"#06b6d4",
	"#0ea5e9",
	"#3b82f6",
	"#6366f1",
	"#8b5cf6",
	"#d946ef",
	"#ec4899",
];

const AvatarCircle = memo(function AvatarCircle({
	name,
	size,
	fontSize,
}: {
	name: string;
	size: number;
	fontSize?: number;
}) {
	const { tertiaryText } = useThemeColors();

	const initials = useMemo(() => {
		if (!name) return "?";
		const parts = name.trim().split(" ");
		if (parts.length === 0) return "?";
		if (parts.length === 1) return parts[0].substring(0, 2).toUpperCase();
		return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
	}, [name]);

	const backgroundColor = useMemo(() => {
		if (!name) return tertiaryText;
		let hash = 0;
		for (let i = 0; i < name.length; i++) {
			hash = name.charCodeAt(i) + ((hash << 5) - hash);
		}
		const index = Math.abs(hash) % COLORS.length;
		return COLORS[index];
	}, [name, tertiaryText]);

	const effectiveFontSize = fontSize || size * 0.4;

	return (
		<View style={[styles.avatar, { width: size, height: size, borderRadius: size / 2, backgroundColor }]}>
			<Text style={[styles.avatarText, { fontSize: effectiveFontSize }]}>{initials}</Text>
		</View>
	);
});

/**
 * Smart avatar component that displays either:
 * - Single player avatar (when playerName is present, or for player props)
 * - Dual team avatars (for game totals, or when showBothTeams is true)
 *
 * Logic:
 * - If playerName exists -> single avatar (player)
 * - If showBothTeams is true -> dual avatars (both teams)
 * - If market is "total" -> dual avatars (both teams)
 * - Otherwise -> single avatar using outcomeName (team selected)
 */
export const BetAvatar: React.FC<BetAvatarProps> = memo(
	({
		playerName,
		teamName,
		marketKey,
		homeTeam,
		awayTeam,
		eventTitle,
		outcomeName,
		size = 40,
		fontSize,
		showBothTeams = false,
	}) => {
		const { cardBg } = useCardTheme();

		// Determine if we should show dual avatars
		const showDual = !playerName && (showBothTeams || marketKey === "total");

		if (showDual) {
			// Parse team names from eventTitle if not provided
			// Handle both "Home vs Away" and "Away @ Home" formats
			let home = homeTeam;
			let away = awayTeam;

			if (!home || !away) {
				if (eventTitle?.includes(" vs ")) {
					const parts = eventTitle.split(" vs ");
					home = home || parts[0]?.trim() || "?";
					away = away || parts[1]?.trim() || "?";
				} else if (eventTitle?.includes(" @ ")) {
					const parts = eventTitle.split(" @ ");
					// "Away @ Home" format
					away = away || parts[0]?.trim() || "?";
					home = home || parts[1]?.trim() || "?";
				} else {
					home = home || "?";
					away = away || "?";
				}
			}

			// Dual avatar size is slightly smaller
			const dualSize = Math.round(size * 0.85);

			return (
				<View
					style={{
						flexDirection: "row",
						alignItems: "center",
					}}
				>
					<AvatarCircle name={home} size={dualSize} fontSize={fontSize} />
					<View
						style={{
							marginLeft: -Math.round(dualSize * 0.25),
							borderWidth: 2,
							borderColor: cardBg,
							borderRadius: 999,
						}}
					>
						<AvatarCircle name={away} size={dualSize} fontSize={fontSize} />
					</View>
				</View>
			);
		}

		// Single avatar - prioritize player, explicit team, inferred single team, then outcome/event
		const inferredSingleTeam = homeTeam || awayTeam || null;
		const displayName = playerName || teamName || inferredSingleTeam || outcomeName || eventTitle || "?";
		return <AvatarCircle name={displayName} size={size} fontSize={fontSize} />;
	},
);

BetAvatar.displayName = "BetAvatar";

const styles = StyleSheet.create({
	avatar: {
		justifyContent: "center",
		alignItems: "center",
		overflow: "hidden",
	},
	avatarText: {
		color: "white",
		fontWeight: "700",
		textAlign: "center",
	},
});
