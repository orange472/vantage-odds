import React, { useCallback, useEffect, useMemo, useState } from "react";
import { Keyboard, TouchableWithoutFeedback, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { ArbitrageDropdowns } from "@/components/arbitrage/ArbitrageDropdowns";
import { ArbitrageHeader } from "@/components/arbitrage/ArbitrageHeader";
import { ArbitrageList } from "@/components/arbitrage/ArbitrageList";
import { SPORTS_CONFIG } from "@/constants/sports";
import { useArbFeed } from "@/hooks/arbFeed/useArbFeed";
import { useCardTheme } from "@/hooks/useBettingTheme";
import { useDropdownMenu } from "@/hooks/useDropdownMenu";
import { useLastUpdatedText } from "@/hooks/useLastUpdatedText";
import { useFilterStore } from "@/stores/filterStore";

export default function ArbitrageScreen() {
	const { pageBg, cardBg } = useCardTheme();

	const [selectedSport, setSelectedSport] = useState(SPORTS_CONFIG[0].key);
	const arbAppliedBooks = useFilterStore((s) => s.arbAppliedBooks);
	const hasActiveBookFilters = arbAppliedBooks.length > 0;
	const hasActiveFreshnessFilter = useFilterStore((s) => s.arbAppliedMaxStaleOldest !== null);
	const {
		activeKey: activeDropdown,
		close: closeAllDropdowns,
		toggle: toggleDropdown,
		opacities,
	} = useDropdownMenu(["books", "freshness"] as const);

	const { opportunities, isLoading, error, refetch } = useArbFeed({
		sport: selectedSport,
		selectedBooks: hasActiveBookFilters ? arbAppliedBooks : undefined,
	});

	const hasOpportunities = opportunities.length > 0;

	const [refreshing, setRefreshing] = useState(false);
	const onRefresh = useCallback(async () => {
		setRefreshing(true);
		await refetch();
		setRefreshing(false);
	}, [refetch]);

	const lastUpdatedText = useLastUpdatedText(
		opportunities[0]?.oldest_book_ts ? new Date(opportunities[0].oldest_book_ts * 1000).toISOString() : null,
	);

	const updateAvailableBooks = useFilterStore((s) => s.updateAvailableBooks);
	const availableBooks = useMemo(() => {
		if (!opportunities.length) return [];
		const books = new Set<string>();
		opportunities.forEach((o) => {
			books.add(o.bet_1_book);
			books.add(o.bet_2_book);
		});
		return Array.from(books).sort();
	}, [opportunities]);

	// Sync available books to the filter store for the BookFilter dropdown
	useEffect(() => {
		if (availableBooks.length > 0) {
			updateAvailableBooks(availableBooks);
		}
	}, [availableBooks, updateAvailableBooks]);

	// Filtering is now handled by useArbFeed via selectedBooks param
	const filteredOpportunities = opportunities;

	const handleToggleDropdown = useCallback(
		(key: "books" | "freshness") => {
			Keyboard.dismiss();
			toggleDropdown(key);
		},
		[toggleDropdown],
	);

	const onOutsidePress = () => {
		Keyboard.dismiss();
		closeAllDropdowns();
	};

	return (
		<SafeAreaView style={{ flex: 1, backgroundColor: pageBg }} edges={["top"]}>
			<TouchableWithoutFeedback onPress={onOutsidePress} accessible={false}>
				<View style={{ flex: 1 }}>
					<ArbitrageHeader
						lastUpdatedText={lastUpdatedText}
						onToggleBooks={() => handleToggleDropdown("books")}
						onToggleFreshness={() => handleToggleDropdown("freshness")}
						bookFilterOpacity={opacities.books}
						freshnessFilterOpacity={opacities.freshness}
						hasActiveBookFilters={hasActiveBookFilters}
						hasActiveFreshnessFilter={hasActiveFreshnessFilter}
						selectedSport={selectedSport}
						onSelectSport={setSelectedSport}
					/>

					<ArbitrageDropdowns
						activeDropdown={activeDropdown}
						bookFilterOpacity={opacities.books}
						freshnessFilterOpacity={opacities.freshness}
					/>

					<View style={{ flex: 1 }}>
						<ArbitrageList
							isLoading={isLoading}
							refreshing={refreshing}
							error={error}
							hasOpportunities={hasOpportunities}
							opportunities={filteredOpportunities}
							onRefresh={onRefresh}
							onScrollBeginDrag={closeAllDropdowns}
							onTouchStart={closeAllDropdowns}
						/>
					</View>
				</View>
			</TouchableWithoutFeedback>
		</SafeAreaView>
	);
}
