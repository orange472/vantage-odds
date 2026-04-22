import { useAccentTheme, useCardTheme, useSectionTheme } from "@/hooks/useBettingTheme";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { Animated, PanResponder, StyleSheet, Text, View } from "react-native";

const KELLY_STEPS = [
	0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 1.0,
];

const THUMB_SIZE = 20;
const THUMB_HIT = 44; // Apple-recommended minimum touch target
const TRACK_HEIGHT = 4;

function kellyToIndex(value: number): number {
	let closest = 0;
	let minDist = Math.abs(KELLY_STEPS[0] - value);
	for (let i = 1; i < KELLY_STEPS.length; i++) {
		const d = Math.abs(KELLY_STEPS[i] - value);
		if (d < minDist) {
			minDist = d;
			closest = i;
		}
	}
	return closest;
}

interface KellySliderProps {
	value: number;
	onChange: (v: number) => void;
	onDragStart?: () => void;
	onDragEnd?: () => void;
}

/**
 * Custom slider for Kelly Criterion fraction (5%–100%).
 *
 * Uses PanResponder for smooth dragging with snap-to-step behavior.
 * Thumb visual is 20px but hit area is 44px (Apple HIG).
 */
export function KellySlider({ value, onChange, onDragStart, onDragEnd }: KellySliderProps) {
	const { oddsBlue } = useAccentTheme();
	const { cardBorder } = useCardTheme();
	const { background: sectionBg } = useSectionTheme();

	const [trackWidth, setTrackWidth] = useState(0);
	const trackWidthRef = useRef(0);
	const [isDragging, setIsDragging] = useState(false);
	const [liveValue, setLiveValue] = useState(value);

	const currentIndex = kellyToIndex(value);
	const currentIndexRef = useRef(currentIndex);
	currentIndexRef.current = currentIndex;

	const thumbX = useRef(new Animated.Value(0)).current;
	const dragIndex = useRef(currentIndex);
	const onChangeRef = useRef(onChange);
	onChangeRef.current = onChange;
	const onDragStartRef = useRef(onDragStart);
	onDragStartRef.current = onDragStart;
	const onDragEndRef = useRef(onDragEnd);
	onDragEndRef.current = onDragEnd;

	const thumbMin = THUMB_SIZE / 2;

	useEffect(() => {
		if (trackWidth > 0 && !isDragging) {
			const usable = trackWidth - THUMB_SIZE;
			const pos = thumbMin + currentIndex * (usable / (KELLY_STEPS.length - 1));
			thumbX.setValue(pos);
		}
	}, [currentIndex, thumbMin, trackWidth, thumbX, isDragging]);

	const panResponder = useRef(
		PanResponder.create({
			onStartShouldSetPanResponder: () => true,
			onMoveShouldSetPanResponder: () => true,
			onPanResponderTerminationRequest: () => false,
			onShouldBlockNativeResponder: () => true,
			onPanResponderGrant: () => {
				dragIndex.current = currentIndexRef.current;
				setIsDragging(true);
				onDragStartRef.current?.();
			},
			onPanResponderMove: (_, gs) => {
				const tw = trackWidthRef.current;
				if (tw <= 0) return;
				const usable = tw - THUMB_SIZE;
				const tMin = THUMB_SIZE / 2;
				const tMax = tw - THUMB_SIZE / 2;
				const sw = usable / (KELLY_STEPS.length - 1);
				const startX = tMin + dragIndex.current * sw;
				const newX = Math.max(tMin, Math.min(tMax, startX + gs.dx));
				thumbX.setValue(newX);
				const previewIndex = Math.max(0, Math.min(KELLY_STEPS.length - 1, Math.round((newX - tMin) / sw)));
				setLiveValue(KELLY_STEPS[previewIndex]);
			},
			onPanResponderRelease: (_, gs) => {
				const tw = trackWidthRef.current;
				if (tw <= 0) return;
				const usable = tw - THUMB_SIZE;
				const tMin = THUMB_SIZE / 2;
				const tMax = tw - THUMB_SIZE / 2;
				const sw = usable / (KELLY_STEPS.length - 1);
				const startX = tMin + dragIndex.current * sw;
				const finalX = Math.max(tMin, Math.min(tMax, startX + gs.dx));
				const snapped = Math.max(0, Math.min(KELLY_STEPS.length - 1, Math.round((finalX - tMin) / sw)));
				Animated.spring(thumbX, {
					toValue: tMin + snapped * sw,
					useNativeDriver: false,
					friction: 7,
					tension: 100,
				}).start();
				onChangeRef.current(KELLY_STEPS[snapped]);
				setIsDragging(false);
				setLiveValue(KELLY_STEPS[snapped]);
				onDragEndRef.current?.();
			},
		}),
	).current;

	const onTrackLayout = useCallback((e: { nativeEvent: { layout: { width: number } } }) => {
		const w = e.nativeEvent.layout.width;
		trackWidthRef.current = w;
		setTrackWidth(w);
	}, []);

	const displayValue = isDragging ? liveValue : value;

	return (
		<View style={styles.wrapper}>
			<View style={[styles.track, { backgroundColor: sectionBg }]} onLayout={onTrackLayout}>
				<Animated.View style={[styles.trackFill, { backgroundColor: oddsBlue, width: thumbX }]} />
				{trackWidth > 0 &&
					[0, 4, 9, 14, 19].map((i) => {
						const usable = trackWidth - THUMB_SIZE;
						const pos = THUMB_SIZE / 2 + i * (usable / (KELLY_STEPS.length - 1));
						return (
							<View
								key={i}
								style={[
									styles.tick,
									{
										backgroundColor: cardBorder,
										left: pos - 0.5,
									},
								]}
							/>
						);
					})}
				{trackWidth > 0 && (
					<Animated.View
						{...panResponder.panHandlers}
						style={[
							styles.thumbHitArea,
							{
								transform: [
									{
										translateX: Animated.subtract(thumbX, THUMB_HIT / 2),
									},
								],
							},
						]}
					>
						<View
							style={[
								styles.thumbVisual,
								{
									backgroundColor: oddsBlue,
									borderColor: oddsBlue,
								},
							]}
						/>
					</Animated.View>
				)}
			</View>
			<View style={styles.labelsRow}>
				<Text style={[styles.labelValue, { color: oddsBlue }]}>{Math.round(displayValue * 100)}% Kelly</Text>
			</View>
		</View>
	);
}

const styles = StyleSheet.create({
	wrapper: { paddingVertical: 4, gap: 14 },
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
		height: 8,
		top: -(8 - TRACK_HEIGHT) / 2,
	},
	thumbHitArea: {
		position: "absolute",
		width: THUMB_HIT,
		height: THUMB_HIT,
		top: -(THUMB_HIT - TRACK_HEIGHT) / 2,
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
		alignItems: "center",
	},
	labelValue: { fontSize: 13, fontWeight: "600" },
});
