import { Stack, useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Keyboard, StyleSheet, TouchableWithoutFeedback, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { MarketDropdowns } from "@/components/market/MarketDropdowns";
import { MarketHeader } from "@/components/market/MarketHeader";
import { MarketList } from "@/components/market/MarketList";
import { useMarketFeed } from "@/hooks/marketFeed/useMarketFeed";
import { useCardTheme } from "@/hooks/useBettingTheme";
import { useDebouncedValue } from "@/hooks/useDebouncedValue";
import { useDropdownMenu } from "@/hooks/useDropdownMenu";
import { useLastUpdatedText } from "@/hooks/useLastUpdatedText";
import { selectHasActiveMarketFilters, useFilterStore } from "@/stores/filterStore";
import { useMarketFeedStore } from "@/stores/marketFeedStore";
import { BetDetail, MainMarket as MM, PropMarket as PM } from "@/types/betting";

type SortOption = "ev" | "odds" | "time";

const sortOptions: { key: SortOption; label: string; icon: string }[] = [
	{ key: "ev", label: "EV %", icon: "trending-up" },
	{ key: "odds", label: "Best Odds", icon: "diamond-outline" },
	{ key: "time", label: "Start Time", icon: "time-outline" },
];

export default function MarketFeedScreen() {
	const router = useRouter();
	const { sport: sportParam } = useLocalSearchParams<{ sport?: string }>();
	const setSelectedOpportunityId = useMarketFeedStore((state) => state.setSelectedOpportunityId);
	const { pageBg } = useCardTheme();

	const [selectedSport, setSelectedSport] = useState(sportParam || "NBA");

	// Sync sport param from navigation (e.g., QuickStatsRow tap)
	useEffect(() => {
		if (sportParam) setSelectedSport(sportParam);
	}, [sportParam]);
	const [searchQuery, setSearchQuery] = useState("");
	const debouncedSearch = useDebouncedValue(searchQuery, 250);
	const [sortBy, setSortByLocal] = useState<SortOption>("ev");
	const setActiveSortBy = useMarketFeedStore((s) => s.setActiveSortBy);
	const setSortBy = useCallback(
		(value: SortOption) => {
			setSortByLocal(value);
			setActiveSortBy(value);
		},
		[setActiveSortBy],
	);

	const {
		activeKey: activeDropdown,
		close: closeAllDropdowns,
		toggle: toggleDropdown,
		opacities,
	} = useDropdownMenu(["sort", "markets", "books"] as const);

	// Dismiss keyboard when opening any filter dropdown (Apple HIG: no
	// competing input methods simultaneously)
	const handleToggleDropdown = useCallback(
		(key: "sort" | "markets" | "books") => {
			Keyboard.dismiss();
			toggleDropdown(key);
		},
		[toggleDropdown],
	);

	const appliedBooks = useFilterStore((s) => s.appliedBooks);
	const hasActiveBookFilters = appliedBooks.length > 0;
	const hasActiveMarketFilters = useFilterStore(selectHasActiveMarketFilters);
	const appliedMarkets = useFilterStore((s) => s.appliedMarkets);

	const queryParams = useMemo(
		() => ({
			sport: selectedSport,
			markets: appliedMarkets.filter((m) => Object.values(MM).includes(m as MM)).map((m) => m as string),
			propMarkets: appliedMarkets.filter((m) => Object.values(PM).includes(m as PM)).map((m) => m as string),
			useKalshi: true,
			searchQuery: debouncedSearch,
			selectedBooks: appliedBooks,
			sortBy,
		}),
		[selectedSport, appliedMarkets, debouncedSearch, appliedBooks, sortBy],
	);

	const { opportunities, isLoading, error, refetch } = useMarketFeed(queryParams);

	const hasOpportunities = opportunities.length > 0;

	const handlePressOpportunity = useCallback(
		(item: BetDetail) => {
			setSelectedOpportunityId(item.id ?? null);
			const uniqueId = `${item.event_id}-${item.market_key}`;
			router.push(`/market/${uniqueId}`);
		},
		[router, setSelectedOpportunityId],
	);

	const updateAvailableBooks = useFilterStore((s) => s.updateAvailableBooks);
	const availableBooks = useMemo(() => {
		if (opportunities.length === 0) return [];
		const books = new Set<string>();
		for (const bet of opportunities) {
			if (bet.book_odds) {
				for (const b of bet.book_odds) books.add(b.book);
			} else {
				books.add(bet.best_book);
			}
		}
		return Array.from(books).sort();
	}, [opportunities]);

	// Sync available books to the filter store so BookFilter always shows
	// the full list even after server-side book filtering narrows responses.
	useEffect(() => {
		if (availableBooks.length > 0) {
			updateAvailableBooks(availableBooks);
		}
	}, [availableBooks, updateAvailableBooks]);

	const [refreshing, setRefreshing] = useState(false);
	const onRefresh = useCallback(async () => {
		setRefreshing(true);
		await refetch();
		setRefreshing(false);
	}, [refetch]);

	const lastUpdatedText = useLastUpdatedText(
		opportunities[0]?.freshest_book_ts ? new Date(opportunities[0].freshest_book_ts * 1000).toISOString() : null,
	);

	const handleOutsidePress = () => {
		Keyboard.dismiss();
		closeAllDropdowns();
	};

	return (
		<SafeAreaView style={[styles.container, { backgroundColor: pageBg }]} edges={["top"]}>
			<View style={styles.flex1}>
				<TouchableWithoutFeedback onPress={handleOutsidePress} accessible={false}>
					<View style={styles.flex1}>
						<Stack.Screen options={{ headerShown: false }} />

						<MarketHeader
							lastUpdatedText={lastUpdatedText}
							searchQuery={searchQuery}
							onSearchChange={setSearchQuery}
							onClearSearch={() => setSearchQuery("")}
							onToggleSort={() => handleToggleDropdown("sort")}
							onToggleMarkets={() => handleToggleDropdown("markets")}
							onToggleBooks={() => handleToggleDropdown("books")}
							sortMenuOpacity={opacities.sort}
							marketFilterOpacity={opacities.markets}
							bookFilterOpacity={opacities.books}
							hasActiveBookFilters={hasActiveBookFilters}
							hasActiveMarketFilters={hasActiveMarketFilters}
							selectedSport={selectedSport}
							onSelectSport={setSelectedSport}
						/>

						<MarketList
							isLoading={isLoading}
							refreshing={refreshing}
							error={error}
							hasOpportunities={hasOpportunities}
							opportunities={opportunities}
							onRefresh={onRefresh}
							onPressOpportunity={handlePressOpportunity}
							onScrollBeginDrag={closeAllDropdowns}
							onTouchStart={closeAllDropdowns}
						/>
					</View>
				</TouchableWithoutFeedback>

				<MarketDropdowns
					activeDropdown={activeDropdown}
					sortOptions={sortOptions}
					sortBy={sortBy}
					onSelectSort={setSortBy}
					sortMenuOpacity={opacities.sort}
					marketFilterOpacity={opacities.markets}
					bookFilterOpacity={opacities.books}
					selectedSport={selectedSport}
					onClose={closeAllDropdowns}
				/>
			</View>
		</SafeAreaView>
	);
}

const styles = StyleSheet.create({
	container: { flex: 1 },
	flex1: { flex: 1 },
});
