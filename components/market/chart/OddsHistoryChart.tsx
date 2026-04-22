import { Skeleton, SkeletonGroup } from "@/components/ui/Skeleton";
import { useAccentTheme, useCardTheme, useSectionTheme } from "@/hooks/useBettingTheme";
import type { ChartDataPoint } from "@/types/history";
import { Ionicons } from "@expo/vector-icons";
import { memo, useCallback, useEffect, useMemo, useState } from "react";
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from "react-native";
import { CartesianChart, Line } from "victory-native";
import { BookFilterPills } from "./BookFilterPills";

interface OddsHistoryChartProps {
	chartData: Map<string, ChartDataPoint[]>;
	availableBooks: string[];
	bookColors: Map<string, string>;
	isLoading: boolean;
	error: string | null;
	onRetry?: () => void;
	primaryText?: string;
}

/**
 * Victory Native chart showing odds history with book filtering.
 *
 * Features:
 * - Multi-line chart with one series per book
 * - "Fair" line always slightly thicker
 * - Book filter pills for toggling visibility
 * - Auto-scaling Y axis
 */
export const OddsHistoryChart = memo(function OddsHistoryChart({
	chartData,
	availableBooks,
	bookColors,
	isLoading,
	error,
	onRetry,
	primaryText: primaryTextProp,
}: OddsHistoryChartProps) {
	const { cardBorder, primaryText, secondaryText, tertiaryText } = useCardTheme();
	const { background: sectionBg } = useSectionTheme();
	const { liveRed, oddsBlue, oddsBlueBg } = useAccentTheme();

	const titleColor = primaryTextProp ?? primaryText;

	// Track which books are visible
	const [enabledBooks, setEnabledBooks] = useState<Set<string>>(() => new Set(availableBooks));

	// Update enabled books when available books change
	useEffect(() => {
		setEnabledBooks((prev) => {
			const next = new Set<string>();
			for (const book of availableBooks) {
				if (prev.has(book) || prev.size === 0) {
					next.add(book);
				}
			}
			// If nothing enabled, enable all
			return next.size > 0 ? next : new Set(availableBooks);
		});
	}, [availableBooks]);

	const handleToggleBook = useCallback((book: string) => {
		setEnabledBooks((prev) => {
			const next = new Set(prev);
			if (next.has(book)) {
				next.delete(book);
			} else {
				next.add(book);
			}
			return next;
		});
	}, []);

	// Transform data into Victory Native format: each book becomes a yKey
	// Data format: { x: timestamp, bookName1: odds, bookName2: odds, ... }
	const { transformedData, yKeys } = useMemo(() => {
		const enabledBooksList = [...enabledBooks];
		if (enabledBooksList.length === 0) {
			return { transformedData: [], yKeys: [] as string[] };
		}

		// Collect all unique timestamps
		const timestampMap = new Map<number, Record<string, number | null>>();

		for (const book of enabledBooksList) {
			const points = chartData.get(book);
			if (!points) continue;

			for (const point of points) {
				if (!timestampMap.has(point.x)) {
					timestampMap.set(point.x, { x: point.x });
				}
				timestampMap.get(point.x)![book] = point.y;
			}
		}

		// Convert to sorted array, fill in nulls for missing values
		const data = [...timestampMap.values()]
			.sort((a, b) => (a.x as number) - (b.x as number))
			.map((row) => {
				const result: Record<string, number | null> = { x: row.x as number };
				for (const book of enabledBooksList) {
					result[book] = row[book] ?? null;
				}
				return result;
			});

		return { transformedData: data, yKeys: enabledBooksList };
	}, [chartData, enabledBooks]);

	// Format axis labels
	const formatOdds = useCallback((value: number | null) => {
		if (value === null) return "";
		if (value > 0) return `+${Math.round(value)}`;
		return String(Math.round(value));
	}, []);

	const formatTime = useCallback((value: number | null) => {
		if (value === null) return "";
		const date = new Date(value);
		return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
	}, []);

	// Check if there's actual chart data available
	const hasChartData = chartData.size > 0;

	// Loading state
	if (isLoading) {
		return (
			<View style={styles.container}>
				<View style={styles.headerRow}>
					<Text style={[styles.sectionTitle, { color: titleColor }]}>Odds History</Text>
				</View>
				<SkeletonGroup>
					<View style={[styles.loadingContainer, { backgroundColor: sectionBg }]}>
						<Skeleton width="100%" height={140} borderRadius={8} />
						<View style={{ flexDirection: "row", gap: 8, width: "100%" }}>
							<Skeleton width={60} height={12} />
							<Skeleton width={60} height={12} />
							<Skeleton width={60} height={12} />
						</View>
					</View>
				</SkeletonGroup>
			</View>
		);
	}

	// Error state
	if (error) {
		return (
			<View style={styles.container}>
				<View style={styles.headerRow}>
					<Text style={[styles.sectionTitle, { color: titleColor }]}>Odds History</Text>
				</View>
				<View style={[styles.errorContainer, { backgroundColor: sectionBg }]}>
					<Ionicons name="alert-circle-outline" size={32} color={liveRed} />
					<Text style={[styles.errorTitle, { color: primaryText }]}>Unable to load history</Text>
					<Text style={[styles.errorMessage, { color: secondaryText }]}>{error}</Text>
					{onRetry && (
						<TouchableOpacity
							style={[styles.retryButton, { backgroundColor: oddsBlueBg }]}
							onPress={onRetry}
						>
							<Ionicons name="refresh" size={14} color={oddsBlue} />
							<Text style={[styles.retryButtonText, { color: oddsBlue }]}>Try Again</Text>
						</TouchableOpacity>
					)}
				</View>
			</View>
		);
	}

	// Empty state - no data at all
	if (!hasChartData || transformedData.length === 0 || yKeys.length === 0) {
		return (
			<View style={styles.container}>
				<View style={styles.headerRow}>
					<Text style={[styles.sectionTitle, { color: titleColor }]}>Odds History</Text>
				</View>
				<View style={[styles.emptyContainer, { backgroundColor: sectionBg }]}>
					<Ionicons name="analytics-outline" size={36} color={tertiaryText} />
					<Text style={[styles.emptyTitle, { color: secondaryText }]}>No data available</Text>
				</View>
			</View>
		);
	}

	return (
		<View style={styles.container}>
			{/* Header with title and book filters */}
			<View style={styles.headerRow}>
				<View style={styles.titleColumn}>
					<Text style={[styles.sectionTitle, { color: titleColor }]}>Odds History</Text>
					<Text style={[styles.legendHint, { color: tertiaryText }]}>Colors match sportsbooks below</Text>
				</View>
				<ScrollView
					horizontal
					showsHorizontalScrollIndicator={false}
					contentContainerStyle={styles.filtersContainer}
					style={styles.filtersScroll}
				>
					<BookFilterPills
						availableBooks={availableBooks}
						enabledBooks={enabledBooks}
						bookColors={bookColors}
						onToggleBook={handleToggleBook}
					/>
				</ScrollView>
			</View>

			<View style={[styles.chartContainer, { backgroundColor: sectionBg }]} pointerEvents="none">
				<CartesianChart
					// Victory Native has strict generic types; we use dynamic keys here
					data={transformedData as { x: number; [key: string]: number | null }[]}
					xKey="x"
					yKeys={yKeys as ["y"]} // Cast to satisfy type checker
					domainPadding={{ left: 10, right: 10, top: 20, bottom: 20 }}
					axisOptions={{
						formatXLabel: formatTime,
						formatYLabel: formatOdds,
						labelColor: tertiaryText,
						lineColor: cardBorder,
					}}
				>
					{({ points }) =>
						yKeys.map((book) => {
							const color = bookColors.get(book) ?? tertiaryText;
							const isFair = book === "fair";
							// Cast points to allow dynamic key access
							const pointsRecord = points as Record<string, typeof points.y>;
							const bookPoints = pointsRecord[book];

							if (!bookPoints || bookPoints.length === 0) return null;

							return (
								<Line
									key={book}
									points={bookPoints}
									color={color}
									strokeWidth={isFair ? 3 : 2}
									curveType="natural"
									connectMissingData={true}
								/>
							);
						})
					}
				</CartesianChart>
			</View>
		</View>
	);
});

const styles = StyleSheet.create({
	container: {
		flex: 1,
		paddingBottom: 16,
	},
	headerRow: {
		flexDirection: "row",
		alignItems: "center",
		justifyContent: "space-between",
		minHeight: 44,
		padding: 16,
	},
	titleColumn: {
		flexShrink: 0,
	},
	sectionTitle: {
		fontSize: 16,
		fontWeight: "700",
	},
	legendHint: {
		fontSize: 11,
		fontWeight: "400",
		marginTop: 1,
	},
	filtersScroll: {
		flexShrink: 1,
		marginLeft: 16,
	},
	filtersContainer: {
		flexDirection: "row",
		alignItems: "center",
		paddingRight: 16,
	},
	chartContainer: {
		// flex: 1,
		minHeight: 250,
		paddingHorizontal: 8,
	},
	loadingContainer: {
		flex: 1,
		justifyContent: "center",
		alignItems: "center",
		gap: 12,
		minHeight: 200,
		paddingHorizontal: 12,
	},
	loadingText: {
		fontSize: 14,
	},
	errorContainer: {
		flex: 1,
		justifyContent: "center",
		alignItems: "center",
		padding: 24,
		gap: 8,
		minHeight: 200,
	},
	errorTitle: {
		fontSize: 16,
		fontWeight: "600",
		marginTop: 4,
	},
	errorMessage: {
		fontSize: 13,
		textAlign: "center",
	},
	retryButton: {
		flexDirection: "row" as const,
		alignItems: "center" as const,
		gap: 6,
		paddingHorizontal: 16,
		paddingVertical: 8,
		borderRadius: 8,
	},
	retryButtonText: {
		fontSize: 14,
		fontWeight: "600" as const,
	},
	emptyContainer: {
		flex: 1,
		justifyContent: "center",
		alignItems: "center",
		padding: 24,
		gap: 12,
		minHeight: 200,
	},
	emptyTitle: {
		fontSize: 14,
		fontWeight: "600",
	},
});
