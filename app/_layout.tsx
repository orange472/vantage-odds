import { DarkTheme, DefaultTheme, ThemeProvider } from "@react-navigation/native";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Stack, useRouter, useSegments } from "expo-router";
import { StatusBar } from "expo-status-bar";
import React, { useEffect } from "react";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { KeyboardProvider } from "react-native-keyboard-controller";
import "react-native-reanimated";

import { ErrorBoundary } from "@/components/common/ErrorBoundary";
import { Colors } from "@/constants/theme";
import { TimeTickProvider } from "@/contexts/TimeTickContext";
import { useColorScheme } from "@/hooks/useColorScheme";
import { useTrackedMarketsSubscription } from "@/hooks/useTrackedMarketsSubscription";
import { useAuthStore } from "@/stores/authStore";
import { useFilterStore } from "@/stores/filterStore";

const SpartanDarkTheme = {
	...DarkTheme,
	colors: {
		...DarkTheme.colors,
		background: Colors.dark.pageBg,
		card: Colors.dark.cardBg,
		border: Colors.dark.cardBorder,
		text: Colors.dark.primaryText,
		primary: Colors.dark.tint,
	},
};

const SpartanLightTheme = {
	...DefaultTheme,
	colors: {
		...DefaultTheme.colors,
		background: Colors.light.pageBg,
		card: Colors.light.cardBg,
		border: Colors.light.cardBorder,
		text: Colors.light.primaryText,
		primary: Colors.light.tint,
	},
};

const queryClient = new QueryClient();

export const unstable_settings = {
	anchor: "(tabs)",
};

function RootLayoutNav() {
	const { session, isLoading, initialize, profile } = useAuthStore();
	const segments = useSegments();
	const router = useRouter();
	const colorScheme = useColorScheme();

	// Initialize Auth
	useEffect(() => {
		const cleanupPromise = initialize();
		return () => {
			cleanupPromise.then((cleanup) => cleanup());
		};
	}, [initialize]);

	// Hydrate filter defaults from saved user preferences
	useEffect(() => {
		if (profile?.preferences) {
			useFilterStore.getState().initializeFromPreferences(profile.preferences);
		}
	}, [profile?.preferences]);

	// Persistent subscription to tracked markets via /ws/history
	useTrackedMarketsSubscription();

	// Protection Logic
	useEffect(() => {
		if (isLoading) return;

		const inAuthGroup = segments[0] === "(auth)";

		if (!session && !inAuthGroup) {
			router.replace("/(auth)/login");
		} else if (session && inAuthGroup) {
			router.replace("/(tabs)/market");
		}
	}, [session, segments, isLoading, router]);

	const themeColors = colorScheme === "dark" ? Colors.dark : Colors.light;

	return (
		<ThemeProvider value={colorScheme === "dark" ? SpartanDarkTheme : SpartanLightTheme}>
			<Stack screenOptions={{ contentStyle: { backgroundColor: themeColors.cardBg } }}>
				<Stack.Screen name="(tabs)" options={{ headerShown: false }} />
				<Stack.Screen name="(auth)" options={{ headerShown: false }} />
				<Stack.Screen name="market/[id]" options={{ headerShown: false }} />
				<Stack.Screen name="arbitrage/[id]" options={{ headerShown: false }} />
				<Stack.Screen name="plans" options={{ presentation: "modal", headerShown: false }} />
				<Stack.Screen name="preferences" options={{ headerShown: false }} />
				<Stack.Screen name="appearance" options={{ headerShown: false }} />
				<Stack.Screen name="tracked" options={{ headerShown: false }} />
			</Stack>
			<StatusBar style="auto" />
		</ThemeProvider>
	);
}

export default function RootLayout() {
	return (
		<GestureHandlerRootView style={{ flex: 1 }}>
			<KeyboardProvider>
				<QueryClientProvider client={queryClient}>
					<TimeTickProvider intervalMs={15000}>
						<ErrorBoundary>
							<RootLayoutNav />
						</ErrorBoundary>
					</TimeTickProvider>
				</QueryClientProvider>
			</KeyboardProvider>
		</GestureHandlerRootView>
	);
}
