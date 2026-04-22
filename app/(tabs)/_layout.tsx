import { Ionicons } from "@expo/vector-icons";
import { Tabs } from "expo-router";
import React from "react";
import { StyleSheet, View } from "react-native";

import { HapticTab } from "@/components/ui/HapticTab";
import { IconSymbol } from "@/components/ui/IconSymbol";
import { Colors } from "@/constants/theme";
import { useColorScheme } from "@/hooks/useColorScheme";
import { useAuthStore } from "@/stores/authStore";
import type { UserTier } from "@/stores/authStore";

export default function TabLayout() {
	const colorScheme = useColorScheme() ?? "light";
	const colors = Colors[colorScheme];
	const { profile } = useAuthStore();
	const tier: UserTier = profile?.tier ?? "standard";

	return (
		<Tabs
			screenOptions={{
				tabBarActiveTintColor: colors.tint,
				headerShown: false,
				tabBarButton: HapticTab,
				sceneStyle: { backgroundColor: colors.cardBg },
			}}
		>
			<Tabs.Screen
				name="index"
				options={{
					title: "Home",
					tabBarIcon: ({ color }) => <IconSymbol size={28} name="house.fill" color={color} />,
				}}
			/>
			<Tabs.Screen
				name="market"
				options={{
					title: "Market",
					tabBarIcon: ({ color }) => <IconSymbol size={28} name="chart.bar.fill" color={color} />,
				}}
			/>
			<Tabs.Screen
				name="arbitrage"
				options={{
					title: "Arbitrage",
					tabBarIcon: ({ color }) => <Ionicons name="infinite" size={28} color={color} />,
				}}
			/>
			<Tabs.Screen
				name="profile"
				options={{
					title: "Profile",
					tabBarIcon: ({ color }) => (
						<View>
							<IconSymbol size={28} name="person.fill" color={color} />
							{(tier === "gold" || tier === "diamond") && (
								<View
									style={[
										styles.tierBadge,
										{
											backgroundColor: tier === "gold" ? colors.tierGoldBg : colors.tierDiamondBg,
										},
									]}
								>
									<Ionicons
										name={tier === "gold" ? "star" : "diamond"}
										size={10}
										color={tier === "gold" ? colors.tierGoldAccent : colors.tierDiamondAccent}
									/>
								</View>
							)}
						</View>
					),
				}}
			/>
		</Tabs>
	);
}

const styles = StyleSheet.create({
	tierBadge: {
		position: "absolute",
		top: -2,
		right: -10,
		width: 20,
		height: 20,
		borderRadius: 10,
		alignItems: "center",
		justifyContent: "center",
	},
});
