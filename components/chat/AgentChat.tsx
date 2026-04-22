import { MIN_TOUCH_TARGET, Radius, Spacing } from "@/constants/spacing";
import { Typography } from "@/constants/typography";
import { useAgentChat } from "@/hooks/useAgentChat";
import { useAccentTheme, useCardTheme, useEVTheme, useHighlightTheme, useSectionTheme } from "@/hooks/useBettingTheme";
import { BetDetail, EventInfo } from "@/types/betting";
import { Ionicons } from "@expo/vector-icons";
import React, { useEffect, useRef } from "react";
import {
	ActivityIndicator,
	Keyboard,
	Pressable,
	StyleSheet,
	Text,
	TextInput,
	TouchableOpacity,
	View,
	useColorScheme,
} from "react-native";
import { useKeyboardHandler } from "react-native-keyboard-controller";
import Reanimated, {
	scrollTo,
	useAnimatedRef,
	useAnimatedScrollHandler,
	useAnimatedStyle,
	useSharedValue,
} from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { scheduleOnRN } from "react-native-worklets";

interface AgentChatProps {
	betContext: BetDetail & EventInfo;
	variant?: "widget" | "fullscreen";
}

export function AgentChat({ betContext, variant = "widget" }: AgentChatProps) {
	const { cardBg, cardBorder, pageBg, primaryText, secondaryText, tertiaryText } = useCardTheme();
	const { background: sectionBg } = useSectionTheme();
	const { text: highlightText } = useHighlightTheme();
	const { liveRed, aiSparkle } = useAccentTheme();

	const betId = React.useMemo(() => {
		const eventId = betContext.event_id || "0";
		const marketKey = betContext.market_key || "unknown";
		const outcomeId = betContext.outcome_point
			? String(betContext.outcome_point)
			: betContext.outcome_name || "default";
		return `${eventId}:${marketKey}:${outcomeId}`;
	}, [betContext.event_id, betContext.market_key, betContext.outcome_point, betContext.outcome_name]);
	const mappedContext = React.useMemo(
		() => ({
			event_title: `${betContext.home_team} vs ${betContext.away_team}`,
			market_key: betContext.market_key,
			selection: `${betContext.outcome_name} (${betContext.outcome_point || ""})`,
			best_odds: betContext.best_odds, // Decimal odds
			fair_odds: betContext.books_fair_odds, // Vig-removed
			best_book: betContext.best_book,
			sport: betContext.sport_key, // e.g., 'NBA'
		}),
		[betContext],
	);

	const { messages, isLoading, sendMessage, retryMessage, removeMessage, cancelRequest } = useAgentChat(
		betId,
		mappedContext,
	);
	const [inputText, setInputText] = React.useState("");
	const [showScrollButton, setShowScrollButton] = React.useState(false);
	const [hasNewMessage, setHasNewMessage] = React.useState(false);

	const animatedScrollRef = useAnimatedRef<Reanimated.ScrollView>();
	const isAtBottom = useRef(true);
	const hasMounted = useRef(false);
	const lastMessageCount = useRef(messages.length);
	const isKeyboardAnimating = useRef(false);

	const insets = useSafeAreaInsets();
	const isFullScreen = variant === "fullscreen";
	const bottomInset = Math.max(insets.bottom, Spacing.xxl);
	const keyboardHeight = useSharedValue(0);
	const scrollY = useSharedValue(0);
	const contentH = useSharedValue(0);
	const layoutH = useSharedValue(0);
	const wasAtBottomWorklet = useSharedValue(true);
	const wasAtBottomWhenKbStarted = useSharedValue(false);

	const colorScheme = useColorScheme();
	const isDark = colorScheme === "dark";

	const scrollToBottom = React.useCallback(
		(animated = true) => {
			(animatedScrollRef.current as any)?.scrollToEnd?.({ animated });
		},
		[animatedScrollRef],
	);

	// JS-thread callback for scroll state updates (called via runOnJS from worklet)
	const onScrollJS = React.useCallback((atBottom: boolean) => {
		isAtBottom.current = atBottom;
		if (atBottom) {
			setShowScrollButton(false);
			setHasNewMessage(false);
		} else if (!isKeyboardAnimating.current) {
			setShowScrollButton(true);
		}
	}, []);

	const setKeyboardAnimatingJS = React.useCallback((val: boolean) => {
		isKeyboardAnimating.current = val;
	}, []);

	// UI-thread scroll handler: tracks position for frame-synced keyboard scrolling
	const scrollHandler = useAnimatedScrollHandler({
		onScroll: (event) => {
			scrollY.value = event.contentOffset.y;
			const atBottom = event.layoutMeasurement.height + event.contentOffset.y >= event.contentSize.height - 30;
			wasAtBottomWorklet.value = atBottom;
			scheduleOnRN(onScrollJS, atBottom);
		},
	});

	// Effect: Handle Auto-scroll rules & New Message detection
	useEffect(() => {
		// 1. Initial Load: Auto-scroll to bottom
		if (!hasMounted.current && messages.length > 0) {
			scrollToBottom(false);
			hasMounted.current = true;
			return;
		}

		// 2. New Message Detection
		if (messages.length > lastMessageCount.current) {
			// If user is NOT at bottom, show indicator
			if (!isAtBottom.current) {
				setHasNewMessage(true);
			}
			// Do NOT call scrollToBottom() here, even if isAtBottom is true.
			// Exception: handleSend (user action) forces scroll below.
		}

		lastMessageCount.current = messages.length;
	}, [messages, scrollToBottom]);

	// Track keyboard position frame-by-frame on the UI thread
	useKeyboardHandler(
		{
			onStart: (e) => {
				"worklet";
				wasAtBottomWhenKbStarted.value = wasAtBottomWorklet.value;
				scheduleOnRN(setKeyboardAnimatingJS, true);
			},
			onMove: (e) => {
				"worklet";
				const prev = keyboardHeight.value;
				keyboardHeight.value = e.height;
				// Scroll content in sync with keyboard when user was at bottom
				if (wasAtBottomWhenKbStarted.value && e.height > prev) {
					const delta = e.height - prev;
					const newY = scrollY.value + delta;
					scrollTo(animatedScrollRef, 0, newY, false);
					scrollY.value = newY;
				}
			},
			onEnd: (e) => {
				"worklet";
				keyboardHeight.value = e.height;
				scheduleOnRN(setKeyboardAnimatingJS, false);
			},
		},
		[],
	);

	// Animated style: smooth transition between safe area and keyboard
	const containerStyle = useAnimatedStyle(() => ({
		paddingBottom: Math.max(keyboardHeight.value, bottomInset),
	}));

	const handleSend = () => {
		if (!inputText.trim()) return;
		sendMessage(inputText);
		setInputText("");

		// Force scroll to bottom on user send
		setTimeout(() => scrollToBottom(true), 100);
		isAtBottom.current = true;
		setShowScrollButton(false);
		setHasNewMessage(false);
	};

	return (
		<Reanimated.View style={[styles.flex1, containerStyle]}>
			<View style={styles.chatOuter}>
				{!isFullScreen && (
					<View
						style={[
							styles.widgetHeader,
							{ backgroundColor: isDark ? "rgba(15, 23, 42, 0.5)" : pageBg, borderBottomColor: cardBg },
						]}
					>
						<Ionicons name="sparkles" size={18} color={aiSparkle} />
						<Text style={[styles.widgetHeaderText, { color: primaryText }]}>AI Analyst</Text>
					</View>
				)}

				{/* Chat Area */}
				<View style={styles.flex1}>
					{messages.length === 0 ? (
						isLoading ? (
							<View style={styles.centeredFlex}>
								<ActivityIndicator size="large" color={aiSparkle} />
							</View>
						) : (
							<Pressable style={styles.emptyState} onPress={Keyboard.dismiss}>
								<Ionicons name="chatbubbles-outline" size={48} color={tertiaryText} />
								<Text style={[styles.emptyHint, { color: tertiaryText }]}>
									Ask me about this bet...
								</Text>
								<View style={styles.suggestionsRow}>
									<SuggestionPill
										text="Analyze Value"
										isDark={isDark}
										onPress={() => {
											sendMessage(
												"Perform an independent analysis of this bet using stats and EV calculations. Do not rely on the bookmaker summary.",
											);
											// Manual trigger -> force scroll
											setTimeout(() => scrollToBottom(true), 100);
											isAtBottom.current = true;
											setShowScrollButton(false);
										}}
									/>
									<SuggestionPill
										text="Hit Rate"
										isDark={isDark}
										onPress={() => {
											sendMessage(
												"Calculate the hit rate for this specific line over the last 10 games.",
											);
											// Manual trigger -> force scroll
											setTimeout(() => scrollToBottom(true), 100);
											isAtBottom.current = true;
											setShowScrollButton(false);
										}}
									/>
								</View>
							</Pressable>
						)
					) : (
						<Reanimated.ScrollView
							ref={animatedScrollRef}
							style={styles.scrollView}
							contentContainerStyle={styles.scrollContent}
							onScroll={scrollHandler}
							scrollEventThrottle={16}
							keyboardDismissMode="interactive"
							keyboardShouldPersistTaps="handled"
							onContentSizeChange={(_w: number, h: number) => {
								contentH.value = h;
								// Auto-scroll when content grows while user is at bottom
								if (isAtBottom.current && layoutH.value > 0) {
									scrollToBottom(true);
								}
							}}
							onLayout={(e: any) => {
								layoutH.value = e.nativeEvent.layout.height;
								if (isAtBottom.current) {
									scrollToBottom(true);
								}
							}}
						>
							{messages.map((msg) => (
								<ChatMessageItem
									key={msg.id}
									msg={msg}
									retryMessage={retryMessage}
									removeMessage={removeMessage}
								/>
							))}
						</Reanimated.ScrollView>
					)}

					{/* Scroll to Bottom Button */}
					{showScrollButton && (
						<TouchableOpacity
							onPress={() => scrollToBottom(true)}
							style={[
								styles.scrollToBottomBtn,
								{ backgroundColor: isDark ? cardBorder : cardBg, borderColor: cardBorder },
							]}
						>
							<Ionicons name="arrow-down" size={20} color={secondaryText} />
							{hasNewMessage && (
								<View
									style={[styles.newMessageDot, { backgroundColor: liveRed, borderColor: cardBg }]}
								/>
							)}
						</TouchableOpacity>
					)}
				</View>

				{/* Cancel Button */}
				{isLoading && (
					<TouchableOpacity onPress={cancelRequest} style={[styles.cancelRow, { backgroundColor: pageBg }]}>
						<Ionicons name="close-circle" size={16} color={tertiaryText} />
						<Text style={[styles.cancelText, { color: tertiaryText }]}>Cancel</Text>
					</TouchableOpacity>
				)}

				{/* Input Area */}
				<View style={[styles.inputArea, { backgroundColor: pageBg, paddingBottom: Spacing.sm }]}>
					<TextInput
						style={[
							styles.textInput,
							{
								color: primaryText,
								backgroundColor: isLoading ? pageBg : isDark ? cardBg : sectionBg,
								opacity: isLoading ? 0.5 : 1,
							},
						]}
						placeholder="Ask a question..."
						placeholderTextColor={tertiaryText}
						value={inputText}
						onChangeText={setInputText}
						multiline
						textAlignVertical="top"
						onSubmitEditing={handleSend}
						returnKeyType="default"
						editable={!isLoading}
					/>
					<TouchableOpacity
						onPress={handleSend}
						disabled={!inputText.trim() || isLoading}
						style={[
							styles.sendButton,
							{
								backgroundColor:
									!inputText.trim() || isLoading ? (isDark ? cardBg : sectionBg) : highlightText,
							},
						]}
					>
						<Ionicons
							name="arrow-up"
							size={20}
							color={!inputText.trim() || isLoading ? tertiaryText : "white"}
						/>
					</TouchableOpacity>
				</View>
			</View>
		</Reanimated.View>
	);
}

function SuggestionPill({ text, onPress, isDark }: { text: string; onPress: () => void; isDark: boolean }) {
	const { cardBorder, secondaryText } = useCardTheme();
	const { background: sectionBg } = useSectionTheme();

	return (
		<TouchableOpacity
			onPress={onPress}
			style={[
				styles.suggestionPill,
				{ backgroundColor: isDark ? cardBorder : sectionBg, borderColor: cardBorder },
			]}
		>
			<Text style={[styles.suggestionText, { color: secondaryText }]}>{text}</Text>
		</TouchableOpacity>
	);
}

interface ChatMessageItemProps {
	msg: any;
	retryMessage: (id: string) => void;
	removeMessage: (id: string) => void;
}

const ChatMessageItem = React.memo(({ msg, retryMessage, removeMessage }: ChatMessageItemProps) => {
	const isUser = msg.role === "user";
	const isSending = msg.status === "sending";
	const isUserError = msg.status === "error";
	const isThinking = msg.status === "loading";
	const isPersistenceError = msg.persistenceError;

	const colorScheme = useColorScheme();
	const isDark = colorScheme === "dark";
	const { cardBg, primaryText, tertiaryText } = useCardTheme();
	const { background: sectionBg } = useSectionTheme();
	const { background: highlightBg, text: highlightText } = useHighlightTheme();
	const { liveRed, aiSparkle, aiSparkleBg, errorRetryBg, errorRetryBorder, persistenceWarning } = useAccentTheme();
	const { negativeBg, negativeText } = useEVTheme();

	return (
		<View style={[styles.messageRow, { justifyContent: isUser ? "flex-end" : "flex-start" }]}>
			{!isUser && (
				<View style={[styles.aiAvatar, { backgroundColor: aiSparkleBg }]}>
					<Ionicons name="sparkles" size={14} color={aiSparkle} />
				</View>
			)}

			<View style={[styles.messageColumn, { alignItems: isUser ? "flex-end" : "flex-start" }]}>
				<View style={{ position: "relative" }}>
					<View
						style={[
							styles.messageBubble,
							isUser
								? {
										backgroundColor: isUserError ? highlightBg : highlightText,
										borderTopRightRadius: 0,
										...(isUserError && {
											borderColor: negativeBg,
											borderWidth: 1,
											backgroundColor: negativeBg,
										}),
									}
								: { backgroundColor: isDark ? cardBg : sectionBg, borderTopLeftRadius: 0 },
							isSending && { opacity: 0.7 },
						]}
					>
						{isThinking ? (
							<View style={styles.thinkingRow}>
								<ActivityIndicator size="small" color={tertiaryText} />
								<Text style={[styles.thinkingText, { color: tertiaryText }]}>Thinking...</Text>
							</View>
						) : (
							<TextInput
								editable={false}
								multiline
								scrollEnabled={false}
								value={msg.text}
								style={[
									styles.messageText,
									{ color: isUser ? (isUserError ? negativeText : "white") : primaryText },
								]}
							/>
						)}

						{/* Error Banner with Details */}
						{isUserError && msg.errorMessage && (
							<View
								style={[
									styles.errorBanner,
									{ backgroundColor: isDark ? "rgba(0, 0, 0, 0.35)" : "rgba(255, 255, 255, 0.7)" },
								]}
							>
								<Text
									style={[
										styles.errorBannerText,
										{ color: isDark ? "rgba(255, 180, 180, 0.9)" : negativeText },
									]}
								>
									{msg.errorCode === "timeout" ? "Request timed out. Try again?" : msg.errorMessage}
								</Text>
							</View>
						)}

						{/* Integrated Retry Button for Errors */}
						{isUserError && (
							<View style={styles.retryRow}>
								{isUser && (
									<TouchableOpacity onPress={() => removeMessage(msg.id)} style={styles.trashButton}>
										<Ionicons
											name="trash-outline"
											size={16}
											color={liveRed}
											style={{ opacity: 0.6 }}
										/>
									</TouchableOpacity>
								)}

								<TouchableOpacity
									onPress={() => retryMessage(msg.id)}
									style={[
										styles.retryButton,
										{ backgroundColor: errorRetryBg, borderColor: errorRetryBorder },
									]}
								>
									<Text style={[styles.retryText, { color: negativeText }]}>Retry</Text>
									<Ionicons name="refresh" size={11} color={liveRed} />
								</TouchableOpacity>
							</View>
						)}
					</View>
				</View>

				{/* Persistence Warning */}
				{isPersistenceError && (
					<View style={styles.persistenceRow}>
						<Ionicons name="cloud-offline-outline" size={10} color={persistenceWarning} />
						<Text style={[styles.persistenceText, { color: persistenceWarning }]}>
							Not saved to history
						</Text>
					</View>
				)}

				{/* Sending Status */}
				{isUser && isSending && (
					<Text
						style={[
							styles.statusText,
							{ color: tertiaryText, alignSelf: "flex-end", marginRight: Spacing.xs },
						]}
					>
						Sending...
					</Text>
				)}

				{/* Canceled Status */}
				{msg.status === "canceled" && (
					<Text
						style={[
							styles.statusText,
							{
								color: tertiaryText,
								fontStyle: "italic",
								alignSelf: isUser ? "flex-end" : "flex-start",
								marginRight: isUser ? Spacing.xs : 0,
								marginLeft: isUser ? 0 : Spacing.xs,
							},
						]}
					>
						Canceled
					</Text>
				)}
			</View>
		</View>
	);
});

ChatMessageItem.displayName = "ChatMessageItem";

const styles = StyleSheet.create({
	flex1: {
		flex: 1,
	},
	kavContent: {
		paddingTop: Spacing.xxxl,
		paddingBottom: 80,
	},
	chatOuter: {
		flex: 1,
		position: "relative",
	},
	widgetHeader: {
		paddingHorizontal: Spacing.lg,
		paddingVertical: Spacing.md,
		borderBottomWidth: 1,
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.sm,
	},
	widgetHeaderText: {
		...Typography.bodyMedium,
		fontWeight: "700",
		textTransform: "uppercase",
		letterSpacing: 1.5,
	},
	centeredFlex: {
		flex: 1,
		justifyContent: "center",
		alignItems: "center",
	},
	emptyState: {
		flex: 1,
		justifyContent: "center",
		alignItems: "center",
		padding: Spacing.xxxl,
		opacity: 0.5,
	},
	emptyHint: {
		...Typography.bodyMedium,
		textAlign: "center",
		marginTop: Spacing.sm,
	},
	suggestionsRow: {
		flexDirection: "row",
		gap: Spacing.sm,
		marginTop: Spacing.lg,
		flexWrap: "wrap",
		justifyContent: "center",
	},
	suggestionPill: {
		paddingHorizontal: Spacing.md,
		paddingVertical: Spacing.sm,
		borderRadius: Radius.full,
		borderWidth: 1,
	},
	suggestionText: {
		...Typography.captionMedium,
	},
	scrollView: {
		flex: 1,
		paddingHorizontal: Spacing.lg,
	},
	scrollContent: {
		paddingTop: Spacing.xl,
		paddingBottom: Spacing.xl,
	},
	scrollToBottomBtn: {
		position: "absolute",
		bottom: Spacing.lg,
		left: "50%",
		transform: [{ translateX: -(MIN_TOUCH_TARGET / 2) }],
		width: MIN_TOUCH_TARGET,
		height: MIN_TOUCH_TARGET,
		borderRadius: MIN_TOUCH_TARGET / 2,
		alignItems: "center",
		justifyContent: "center",
		borderWidth: 1,
		zIndex: 10,
	},
	newMessageDot: {
		position: "absolute",
		top: -4,
		right: -4,
		width: Spacing.lg,
		height: Spacing.lg,
		borderRadius: Spacing.sm,
		borderWidth: 2,
	},
	cancelRow: {
		flexDirection: "row",
		alignItems: "center",
		justifyContent: "center",
		paddingVertical: Spacing.sm,
	},
	cancelText: {
		...Typography.bodySmall,
		marginLeft: Spacing.xs,
	},
	inputArea: {
		paddingHorizontal: Spacing.md,
		paddingTop: Spacing.sm,
		flexDirection: "row",
		alignItems: "flex-end",
		gap: Spacing.sm,
	},
	textInput: {
		...Typography.bodyMedium,
		flex: 1,
		paddingHorizontal: Spacing.lg,
		paddingVertical: Spacing.md,
		borderRadius: Spacing.lg,
		maxHeight: 100,
	},
	sendButton: {
		width: MIN_TOUCH_TARGET,
		height: MIN_TOUCH_TARGET,
		borderRadius: MIN_TOUCH_TARGET / 2,
		alignItems: "center",
		justifyContent: "center",
		marginBottom: 2,
	},
	// --- ChatMessageItem styles ---
	messageRow: {
		marginBottom: Spacing.lg,
		width: "100%",
		flexDirection: "row",
	},
	aiAvatar: {
		width: Spacing.xxxl,
		height: Spacing.xxxl,
		borderRadius: Spacing.lg,
		alignItems: "center",
		justifyContent: "center",
		marginRight: Spacing.sm,
		marginTop: Spacing.xs,
	},
	messageColumn: {
		flexDirection: "column",
		maxWidth: "85%",
	},
	messageBubble: {
		paddingHorizontal: Spacing.lg,
		paddingVertical: Spacing.md,
		borderRadius: Spacing.lg,
	},
	thinkingRow: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.sm,
	},
	thinkingText: {
		...Typography.bodyMedium,
		fontStyle: "italic",
	},
	messageText: {
		...Typography.bodyMedium,
		padding: 0,
	},
	errorBanner: {
		marginTop: Spacing.sm,
		borderRadius: Spacing.sm,
		paddingHorizontal: 10,
		paddingVertical: Spacing.sm,
	},
	errorBannerText: {
		...Typography.captionSmall,
		lineHeight: 16,
	},
	retryRow: {
		marginTop: Spacing.sm,
		flexDirection: "row",
		justifyContent: "flex-end",
		alignItems: "center",
		gap: Spacing.sm,
	},
	trashButton: {
		padding: Spacing.xs,
	},
	retryButton: {
		flexDirection: "row",
		alignItems: "center",
		paddingHorizontal: 10,
		paddingVertical: Spacing.xs,
		borderRadius: Radius.full,
		borderWidth: 1,
	},
	retryText: {
		...Typography.captionSmall,
		fontWeight: "600",
		marginRight: Spacing.xs,
	},
	persistenceRow: {
		flexDirection: "row",
		alignItems: "center",
		gap: Spacing.xs,
		marginTop: Spacing.xs,
		opacity: 0.8,
		alignSelf: "flex-end",
		marginRight: Spacing.xs,
	},
	persistenceText: {
		...Typography.captionSmall,
		fontWeight: "500",
	},
	statusText: {
		...Typography.captionSmall,
		marginTop: Spacing.xs,
	},
});
