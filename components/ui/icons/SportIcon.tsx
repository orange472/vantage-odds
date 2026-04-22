import React from "react";
import { StyleProp, View, ViewStyle } from "react-native";
import { SvgXml } from "react-native-svg";
import { MLB_XML, NBA_XML, NCAA_XML, NFL_XML, NHL_XML } from "./sportIconsData";

export type SportType = "NFL" | "NBA" | "NHL" | "NCAAF" | "NCAAB" | "MLB";

interface SportIconProps {
	sport: SportType | string;
	size?: number;
	style?: StyleProp<ViewStyle>;
	color?: string; // Optional: If provided, will attempt to override primary colors
}

export const SportIcon: React.FC<SportIconProps> = ({ sport, size = 20, style }) => {
	const sportKey = (sport || "").toLowerCase();

	let xml = "";
	if (sportKey.includes("nfl")) {
		xml = NFL_XML;
	} else if (sportKey.includes("nba")) {
		xml = NBA_XML;
	} else if (sportKey.includes("nhl")) {
		xml = NHL_XML;
	} else if (sportKey.includes("ncaa")) {
		xml = NCAA_XML;
	} else if (sportKey.includes("mlb")) {
		xml = MLB_XML;
	}

	if (!xml) return null;

	return (
		<View style={style}>
			<SvgXml xml={xml} width={size} height={size} />
		</View>
	);
};
