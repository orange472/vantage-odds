import { Radius } from "@/constants/spacing";
import { Ionicons } from "@expo/vector-icons";
import { StyleSheet } from "react-native";
import Animated, { interpolate, type SharedValue, useAnimatedStyle } from "react-native-reanimated";

interface SwipeTrackActionProps {
	dragX: SharedValue<number>;
	isTracked: boolean;
	backgroundColor: string;
	iconColor: string;
	/** If true, adds borderRadius and a left margin gap (for card layout). */
	rounded?: boolean;
}

export function SwipeTrackAction({ dragX, isTracked, backgroundColor, iconColor, rounded }: SwipeTrackActionProps) {
	const animStyle = useAnimatedStyle(() => ({
		opacity: interpolate(dragX.value, [0, -40], [0, 1], "clamp"),
		transform: [{ scale: interpolate(dragX.value, [0, -40], [0.5, 1], "clamp") }],
	}));
	return (
		<Animated.View
			style={[styles.trackAction, rounded && styles.trackActionRounded, { backgroundColor }, animStyle]}
		>
			<Ionicons name={isTracked ? "bookmark" : "bookmark-outline"} size={18} color={iconColor} />
		</Animated.View>
	);
}

const styles = StyleSheet.create({
	trackAction: {
		justifyContent: "center",
		alignItems: "center",
		width: 50,
	},
	trackActionRounded: {
		marginLeft: 8,
		borderRadius: Radius.lg,
	},
});
