import { Ionicons } from "@expo/vector-icons";
import React, { Component, ErrorInfo, ReactNode } from "react";
import { Appearance, StyleSheet, Text, TouchableOpacity, View } from "react-native";

import { Colors } from "@/constants/theme";

interface Props {
	children: ReactNode;
}

interface State {
	hasError: boolean;
	error: Error | null;
}

export class ErrorBoundary extends Component<Props, State> {
	public state: State = {
		hasError: false,
		error: null,
	};

	public static getDerivedStateFromError(error: Error): State {
		return { hasError: true, error };
	}

	public componentDidCatch(error: Error, errorInfo: ErrorInfo) {
		console.error("Uncaught error:", error, errorInfo);
		// Here we could log to a service like Sentry
	}

	private handleRetry = () => {
		this.setState({ hasError: false, error: null });
	};

	public render() {
		if (this.state.hasError) {
			const colorScheme = Appearance.getColorScheme() ?? "light";
			const theme = Colors[colorScheme];
			const buttonTextColor = colorScheme === "dark" ? theme.text : theme.background;

			return (
				<View style={[styles.container, { backgroundColor: theme.background }]}>
					<Ionicons name="alert-circle-outline" size={64} color={theme.liveRed} />
					<Text style={[styles.title, { color: theme.text }]}>Something went wrong</Text>
					<Text style={[styles.message, { color: theme.secondaryText }]}>
						{this.state.error?.message || "An unexpected error occurred"}
					</Text>
					<TouchableOpacity
						style={[styles.button, { backgroundColor: theme.tint }]}
						onPress={this.handleRetry}
					>
						<Text style={[styles.buttonText, { color: buttonTextColor }]}>Try Again</Text>
					</TouchableOpacity>
				</View>
			);
		}

		return this.props.children;
	}
}

const styles = StyleSheet.create({
	container: {
		flex: 1,
		alignItems: "center",
		justifyContent: "center",
		padding: 24,
	},
	title: {
		fontSize: 24,
		fontWeight: "bold",
		marginVertical: 12,
	},
	message: {
		fontSize: 16,
		textAlign: "center",
		marginBottom: 24,
	},
	button: {
		paddingHorizontal: 24,
		paddingVertical: 12,
		borderRadius: 8,
	},
	buttonText: {
		fontSize: 16,
		fontWeight: "600",
	},
});
