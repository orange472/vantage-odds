import { AgentChat } from "@/components/chat/AgentChat";
import { DetailEmptyState } from "@/components/common/DetailEmptyState";
import { DetailHeader } from "@/components/common/DetailHeader";
import { DetailTabKey, DetailTabs } from "@/components/common/DetailTabs";
import { TrackButton } from "@/components/common/TrackButton";
import { OpportunityDetailsContent } from "@/components/market/details/OpportunityDetailsContent";
import { AI_SUPPORTED_SPORTS, SPORTS_CONFIG } from "@/constants/sports";
import { TimeTickProvider } from "@/contexts/TimeTickContext";
import { useCardTheme } from "@/hooks/useBettingTheme";
import { useOddsHistory } from "@/hooks/useOddsHistory";
import { useTimeAgo } from "@/hooks/useTimeAgo";
import { tierHasFeature, useAuthStore } from "@/stores/authStore";
import { useEventInfo, useEventInfoStore } from "@/stores/eventInfoStore";
import { useLiveTicksStore } from "@/stores/liveTicksStore";
import { useMarketFeedBets, useMarketFeedStore } from "@/stores/marketFeedStore";
import { useTrackedMarketsStore } from "@/stores/trackedMarketsStore";
import type { BetDetail, BookOdds } from "@/types/betting";
import { calculateKelly } from "@/utils/kelly";
import { buildTrackedBetDetail } from "@/utils/marketAdapter";
import { formatEventDateTime, formatTimeUntil, isLive } from "@/utils/time";
import { Stack, useLocalSearchParams, useRouter } from "expo-router";
import React, { useEffect, useMemo, useState } from "react";
import { Keyboard, Pressable, View } from "react-native";

export default function OpportunityDetails() {
	const router = useRouter();
	const { from } = useLocalSearchParams<{ from?: string }>();
	const headerTitle = from === "tracked" ? "Tracked Markets" : "Market Feed";
	const opportunityId = useMarketFeedStore((state) => state.selectedOpportunityId);
	const [, betsMap] = useMarketFeedBets();
	const opportunity = opportunityId ? betsMap.get(opportunityId) : undefined;

	// Fallback: reconstruct BetDetail from tracked metadata + live ticks
	const trackedMarket = useTrackedMarketsStore((s) => (opportunityId ? s.markets[opportunityId] : undefined));
	const marketKey = trackedMarket?.market_key ?? null;
	const side0Ticks = useLiveTicksStore((s) => (marketKey ? s.ticks[`${marketKey}:0`] : undefined));
	const side1Ticks = useLiveTicksStore((s) => (marketKey ? s.ticks[`${marketKey}:1`] : undefined));
	const fallbackBet = useMemo(() => {
		if (opportunity || !trackedMarket) return null;
		return buildTrackedBetDetail(trackedMarket, side0Ticks, side1Ticks, trackedMarket.side);
	}, [opportunity, trackedMarket, side0Ticks, side1Ticks]);

	// Seed in-memory eventInfoStore from persisted tracked event info
	const trackedEventInfo = useTrackedMarketsStore((s) =>
		trackedMarket ? s.eventInfo[trackedMarket.event_id] : undefined,
	);
	useEffect(() => {
		if (opportunity || !trackedEventInfo) return;
		useEventInfoStore.getState().upsertEvent(trackedEventInfo);
	}, [opportunity, trackedEventInfo]);

	const resolvedOpportunity = opportunity ?? fallbackBet;

	if (!resolvedOpportunity) {
		return (
			<DetailEmptyState
				title="Oops! Details not found."
				description="This bet may have expired."
				headerTitle={headerTitle}
				onBack={() => router.back()}
			/>
		);
	}

	return (
		<OpportunityDetailsContentView
			opportunity={resolvedOpportunity}
			headerTitle={headerTitle}
			onBack={() => router.back()}
		/>
	);
}

function OpportunityDetailsContentView({
	opportunity,
	headerTitle,
	onBack,
}: {
	opportunity: BetDetail;
	headerTitle: string;
	onBack: () => void;
}) {
	const { profile } = useAuthStore();
	const [activeTab, setActiveTab] = useState<DetailTabKey>("details");

	// Lookup EventInfo separately instead of merging
	const eventInfo = useEventInfo(opportunity.event_id || opportunity.id.split(":")[0]);

	// Persist fresh EventInfo back to trackedMarketsStore for offline access
	useEffect(() => {
		if (!eventInfo) return;
		useTrackedMarketsStore.getState().updateTrackedEventInfo(eventInfo);
	}, [eventInfo]);

	const { cardBg, pageBg } = useCardTheme();
	// Use || instead of ?? so that 0 (invalid for Kelly) falls back to default
	const bankroll = (profile?.preferences?.bankroll as number | undefined) || 100;
	const kellyFraction = (profile?.preferences?.kellyFraction as number) || 0.5;

	const booksFreshness = useTimeAgo(new Date(opportunity.freshest_book_ts * 1000).toISOString(), {
		minGranularity: "seconds",
	});
	const kalshiFreshness = useTimeAgo(opportunity.kalshi_fetched_at, {
		minGranularity: "seconds",
	});

	const commenceTime = eventInfo?.commence_time ?? null;
	const formattedDateTime = commenceTime ? formatEventDateTime(commenceTime) : "";
	const isLiveEvent = commenceTime ? isLive(commenceTime) : false;
	const timeUntil = useMemo(() => (commenceTime ? formatTimeUntil(commenceTime) : ""), [commenceTime]);

	const ev = opportunity.user_ev ?? opportunity.books_ev;
	const bestBook = opportunity.user_best_book ?? opportunity.best_book;
	const bestOdds = opportunity.user_best_odds || opportunity.best_odds;
	const isPositive = ev > 0;
	// Use books fair odds if valid, otherwise fallback to Kalshi fair odds
	const validFairOdds =
		opportunity.books_fair_odds > 1.0
			? opportunity.books_fair_odds
			: opportunity.kalshi_fair_odds && opportunity.kalshi_fair_odds > 1.0
				? opportunity.kalshi_fair_odds
				: null;
	const fairProbability = validFairOdds ? 1 / validFairOdds : 0;

	const kellyResult = useMemo(() => {
		if (!bankroll) return null;
		return calculateKelly(bestOdds, fairProbability, bankroll, kellyFraction);
	}, [bankroll, bestOdds, fairProbability, kellyFraction]);

	const bookOdds = (opportunity.book_odds ?? []).filter(
		(entry): entry is BookOdds =>
			typeof (entry as { book?: unknown }).book === "string" &&
			typeof (entry as { odds?: unknown }).odds === "number",
	);

	// Best book's own timestamp for accurate freshness display
	const bestBookTs = bookOdds.find((b) => b.book === bestBook)?.ts;
	const bestBookIso = bestBookTs ? new Date(bestBookTs * 1000).toISOString() : null;
	const bestBookFreshness = useTimeAgo(bestBookIso, {
		minGranularity: "seconds",
	});

	const isAiSupported = AI_SUPPORTED_SPORTS.includes(opportunity.sport_key);

	// Odds history for the chart (always fetch for details page)
	const {
		isLoading: historyLoading,
		error: historyError,
		availableBooks,
		chartData,
		bookColors,
		reconnect: historyReconnect,
	} = useOddsHistory({
		marketKey: opportunity.market_key,
		side: 0, // Track the side we're viewing
		enabled: true, // Always fetch when on details page
	});

	return (
		<TimeTickProvider intervalMs={5000}>
			<Pressable style={{ flex: 1, backgroundColor: cardBg }} onPress={Keyboard.dismiss}>
				<Stack.Screen options={{ headerShown: false }} />

				<DetailHeader
					title={headerTitle}
					subtitle={(
						SPORTS_CONFIG.find((s) => s.key === opportunity.sport_key)?.label || opportunity.sport_key
					).replace(/_/g, " ")}
					onBack={onBack}
					trailing={<TrackButton bet={opportunity} eventInfo={eventInfo} size="medium" />}
				>
					<DetailTabs
						activeTab={activeTab}
						onSelectTab={setActiveTab}
						showAiTab={tierHasFeature(profile?.tier, "ai") && isAiSupported}
					/>
				</DetailHeader>

				<View style={{ flex: 1, backgroundColor: pageBg }}>
					{activeTab === "details" ? (
						<OpportunityDetailsContent
							opportunity={opportunity}
							bestOdds={bestOdds}
							bestBook={bestBook}
							ev={ev}
							isPositive={isPositive}
							booksFreshness={booksFreshness}
							bestBookFreshness={bestBookFreshness}
							kalshiFreshness={kalshiFreshness}
							formattedDateTime={formattedDateTime}
							timeUntil={timeUntil}
							isLiveEvent={isLiveEvent}
							kellyResult={kellyResult}
							bookOdds={bookOdds}
							chartData={chartData}
							availableBooks={availableBooks}
							bookColors={bookColors}
							historyLoading={historyLoading}
							historyError={historyError}
							onHistoryRetry={historyReconnect}
						/>
					) : eventInfo ? (
						<AgentChat
							betContext={{ ...opportunity, ...eventInfo }}
							variant="fullscreen"
						/>
					) : null}
				</View>
			</Pressable>
		</TimeTickProvider>
	);
}
