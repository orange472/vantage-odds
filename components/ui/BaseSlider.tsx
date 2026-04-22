import React, { useCallback, useRef, useState } from "react";
import { Animated, PanResponder, StyleSheet, Text, TouchableOpacity, View } from "react-native";

import { MIN_TOUCH_TARGET, Spacing } from "@/constants/spacing";
import { LetterSpacing, Typography } from "@/constants/typography";
import { useAccentTheme, useCardTheme, useSectionTheme } from "@/hooks/useBettingTheme";

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const THUMB_SIZE = 20;
const TRACK_HEIGHT = 4;
const TICK_HEIGHT = 8;

// ---------------------------------------------------------------------------
// Props
// ---------------------------------------------------------------------------

export interface BaseSliderProps {
	/** Step definitions with label and value */
	steps: { label: string; value: number | null }[];
	/** Current value */
	value: number | null;
	/** Callback when value changes */
	onValueChange: (value: number | null) => void;
	/** Map from value to step index */
	valueToIndex: (value: number | null) => number;
	/** Optional title above the slider */
	title?: string;
}

// ---------------------------------------------------------------------------
// Component
// ---------------------------------------------------------------------------

export function BaseSlider({ steps, value, onValueChange, valueToIndex, title }: BaseSliderProps) {
	const { cardBorder, secondaryText, tertiaryText } = useCardTheme();
	const { oddsBlue } = useAccentTheme();
	const { background: sectionBg } = useSectionTheme();

	// Track layout
	const [trackWidth, setTrackWidth] = useState(0);
	const trackWidthRef = useRef(0);

	// Thumb center ranges from THUMB_SIZE/2 to trackWidth - THUMB_SIZE/2
	// so the thumb circle stays visually within the track bounds.
	const thumbMin = THUMB_SIZE / 2;

	// Current step index (derived from value)
	const currentIndex = valueToIndex(value);
	const currentIndexRef = useRef(currentIndex);
	currentIndexRef.current = currentIndex;

	// Animated thumb position for smooth drag
	const thumbX = useRef(new Animated.Value(0)).current;
	const dragIndex = useRef(currentIndex);
	const onValueChangeRef = useRef(onValueChange);
	onValueChangeRef.current = onValueChange;

	// Keep steps in a ref for the PanResponder closure
	const stepsRef = useRef(steps);
	stepsRef.current = steps;

	// Sync thumb position when value or track width changes
	React.useEffect(() => {
		if (trackWidth > 0) {
			const usable = trackWidth - THUMB_SIZE;
			const pos = thumbMin + currentIndex * (usable / (steps.length - 1));
			thumbX.setValue(pos);
		}
	}, [currentIndex, trackWidth, thumbX, thumbMin, steps.length]);

	// Pan gesture handler -- reads from refs to avoid stale closures
	const panResponder = useRef(
		PanResponder.create({
			onStartShouldSetPanResponder: () => true,
			onMoveShouldSetPanResponder: () => true,
			onPanResponderTerminationRequest: () => false,
			onShouldBlockNativeResponder: () => true,
			onPanResponderGrant: () => {
				dragIndex.current = currentIndexRef.current;
			},
			onPanResponderMove: (_, gs) => {
				const tw = trackWidthRef.current;
				if (tw <= 0) return;
				const usable = tw - THUMB_SIZE;
				const tMin = THUMB_SIZE / 2;
				const tMax = tw - THUMB_SIZE / 2;
				const stepCount = stepsRef.current.length;
				const sw = usable / (stepCount - 1);
				const startX = tMin + dragIndex.current * sw;
				const newX = Math.max(tMin, Math.min(tMax, startX + gs.dx));
				thumbX.setValue(newX);
			},
			onPanResponderRelease: (_, gs) => {
				const tw = trackWidthRef.current;
				if (tw <= 0) return;
				const usable = tw - THUMB_SIZE;
				const tMin = THUMB_SIZE / 2;
				const tMax = tw - THUMB_SIZE / 2;
				const stepCount = stepsRef.current.length;
				const sw = usable / (stepCount - 1);
				const startX = tMin + dragIndex.current * sw;
				const finalX = Math.max(tMin, Math.min(tMax, startX + gs.dx));
				const snapped = Math.max(0, Math.min(stepCount - 1, Math.round((finalX - tMin) / sw)));

				Animated.spring(thumbX, {
					toValue: tMin + snapped * sw,
					useNativeDriver: false,
					friction: 7,
					tension: 100,
				}).start();

				onValueChangeRef.current(stepsRef.current[snapped].value);
			},
		}),
	).current;

	// Tap on a tick label to jump directly
	const handleTickPress = useCallback(
		(index: number) => {
			if (trackWidth <= 0) return;
			const usable = trackWidth - THUMB_SIZE;
			const pos = thumbMin + index * (usable / (steps.length - 1));
			Animated.spring(thumbX, {
				toValue: pos,
				useNativeDriver: false,
				friction: 7,
				tension: 100,
			}).start();
			onValueChange(steps[index].value);
		},
		[trackWidth, thumbX, onValueChange, thumbMin, steps],
	);

	const onTrackLayout = useCallback((e: { nativeEvent: { layout: { width: number } } }) => {
		const w = e.nativeEvent.layout.width;
		trackWidthRef.current = w;
		setTrackWidth(w);
	}, []);

	return (
		<View style={styles.container}>
			{title != null && <Text style={[styles.title, { color: tertiaryText }]}>{title}</Text>}

			{/* Slider track */}
			<View style={styles.sliderArea}>
				<View style={[styles.track, { backgroundColor: sectionBg }]} onLayout={onTrackLayout}>
					{/* Filled portion (left of thumb) */}
					<Animated.View style={[styles.trackFill, { backgroundColor: oddsBlue, width: thumbX }]} />

					{/* Tick marks */}
					{trackWidth > 0 &&
						steps.map((_, i) => {
							const usable = trackWidth - THUMB_SIZE;
							const pos = thumbMin + i * (usable / (steps.length - 1));
							return (
								<View key={i} style={[styles.tick, { backgroundColor: cardBorder, left: pos - 0.5 }]} />
							);
						})}

					{/* Draggable thumb with expanded hit area */}
					{trackWidth > 0 && (
						<Animated.View
							{...panResponder.panHandlers}
							style={[
								styles.thumbHitArea,
								{ transform: [{ translateX: Animated.subtract(thumbX, MIN_TOUCH_TARGET / 2) }] },
							]}
						>
							<View style={[styles.thumbVisual, { backgroundColor: oddsBlue, borderColor: oddsBlue }]} />
						</Animated.View>
					)}
				</View>

				{/* Tick labels */}
				<View style={styles.labelsRow}>
					{steps.map((step, i) => {
						const isActive = i === currentIndex;
						return (
							<TouchableOpacity
								key={step.label}
								onPress={() => handleTickPress(i)}
								activeOpacity={0.7}
								style={styles.labelTouchable}
							>
								<Text
									style={[
										styles.labelText,
										{
											color: isActive ? oddsBlue : secondaryText,
											fontWeight: isActive ? "700" : "400",
										},
									]}
								>
									{step.label}
								</Text>
							</TouchableOpacity>
						);
					})}
				</View>
			</View>
		</View>
	);
}

// ---------------------------------------------------------------------------
// Styles
// ---------------------------------------------------------------------------

const styles = StyleSheet.create({
	container: {
		gap: Spacing.md,
	},
	title: {
		...Typography.captionMedium,
		fontWeight: "500",
		letterSpacing: LetterSpacing.tight,
	},
	sliderArea: {
		paddingVertical: Spacing.sm,
		gap: Spacing.md,
	},
	track: {
		height: TRACK_HEIGHT,
		borderRadius: TRACK_HEIGHT / 2,
		position: "relative",
		justifyContent: "center",
	},
	trackFill: {
		position: "absolute",
		left: 0,
		top: 0,
		bottom: 0,
		borderRadius: TRACK_HEIGHT / 2,
	},
	tick: {
		position: "absolute",
		width: 1,
		height: TICK_HEIGHT,
		top: -(TICK_HEIGHT - TRACK_HEIGHT) / 2,
	},
	thumbHitArea: {
		position: "absolute",
		width: MIN_TOUCH_TARGET,
		height: MIN_TOUCH_TARGET,
		top: -(MIN_TOUCH_TARGET - TRACK_HEIGHT) / 2,
		alignItems: "center",
		justifyContent: "center",
	},
	thumbVisual: {
		width: THUMB_SIZE,
		height: THUMB_SIZE,
		borderRadius: THUMB_SIZE / 2,
		borderWidth: 2,
		elevation: 3,
		shadowColor: "#000",
		shadowOffset: { width: 0, height: 2 },
		shadowOpacity: 0.2,
		shadowRadius: 3,
	},
	labelsRow: {
		flexDirection: "row",
		justifyContent: "space-between",
	},
	labelTouchable: {
		alignItems: "center",
		paddingVertical: Spacing.xxs,
		minWidth: 28,
	},
	labelText: {
		...Typography.captionSmall,
		textAlign: "center",
	},
});
