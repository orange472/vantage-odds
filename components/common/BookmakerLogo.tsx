import { Image, Text, View } from "react-native";

import { useThemeColors } from "@/hooks/useBettingTheme";

// Placeholder for bookmaker logos - User can populate these URLs
export const BOOKMAKER_LOGOS: Record<string, any> = {
	// "draftkings": require("@/assets/logos/draftkings.png"),
	// "fanduel": { uri: "https://..." },
};

interface BookmakerLogoProps {
	bookKey: string;
	size?: number;
}

export function BookmakerLogo({ bookKey, size = 24 }: BookmakerLogoProps) {
	const { cardBorder, secondaryText } = useThemeColors();
	const logoSource = BOOKMAKER_LOGOS[bookKey];

	if (logoSource) {
		return <Image source={logoSource} style={{ width: size, height: size, resizeMode: "contain" }} />;
	}

	// Fallback: Just the first 2 letters capitalized in a circle
	return (
		<View
			style={{
				width: size,
				height: size,
				borderRadius: size / 2,
				backgroundColor: cardBorder,
				justifyContent: "center",
				alignItems: "center",
				overflow: "hidden",
			}}
		>
			<Text
				style={{
					fontSize: size * 0.4,
					fontWeight: "bold",
					color: secondaryText,
				}}
			>
				{bookKey.substring(0, 2).toUpperCase()}
			</Text>
		</View>
	);
}
