import { useCallback, useRef, useState } from "react";
import { Animated } from "react-native";

type OpacityMap<K extends string> = Record<K, Animated.Value>;

export function useDropdownMenu<K extends string>(keys: readonly K[]) {
	const [activeKey, setActiveKey] = useState<K | null>(null);
	const isAnimating = useRef(false);
	const opacitiesRef = useRef<OpacityMap<K> | null>(null);

	if (!opacitiesRef.current) {
		const map = {} as OpacityMap<K>;
		keys.forEach((key) => {
			map[key] = new Animated.Value(0);
		});
		opacitiesRef.current = map;
	}
	const opacities = opacitiesRef.current as OpacityMap<K>;

	const close = useCallback(() => {
		if (!activeKey) return;
		const opacity = opacities[activeKey];
		isAnimating.current = true;
		Animated.timing(opacity, {
			toValue: 0,
			duration: 150,
			useNativeDriver: true,
		}).start(() => {
			setActiveKey(null);
			isAnimating.current = false;
		});
	}, [activeKey, opacities]);

	const toggle = useCallback(
		(key: K) => {
			if (isAnimating.current) return;

			if (activeKey === key) {
				close();
				return;
			}

			if (activeKey) {
				opacities[activeKey].setValue(0);
			}

			setActiveKey(key);
			const opacity = opacities[key];
			opacity.setValue(0);
			isAnimating.current = true;
			Animated.timing(opacity, {
				toValue: 1,
				duration: 250,
				useNativeDriver: true,
			}).start(() => {
				isAnimating.current = false;
			});
		},
		[activeKey, close, opacities],
	);

	return { activeKey, close, toggle, opacities };
}
