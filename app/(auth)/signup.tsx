import { Link } from "expo-router";
import React, { useState } from "react";
import {
	ActivityIndicator,
	KeyboardAvoidingView,
	Platform,
	ScrollView,
	StyleSheet,
	Text,
	TextInput,
	TouchableOpacity,
	View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { useAccentTheme, useCardTheme } from "@/hooks/useBettingTheme";
import { supabase } from "@/lib/supabase";

export default function SignUpScreen() {
	const { pageBg, primaryText, secondaryText, tertiaryText, cardBorder } = useCardTheme();
	const { oddsBlue, liveRed } = useAccentTheme();
	const [email, setEmail] = useState("");
	const [password, setPassword] = useState("");
	const [username, setUsername] = useState("");
	const [errorMsg, setErrorMsg] = useState("");
	const [loading, setLoading] = useState(false);

	async function signUpWithEmail() {
		setErrorMsg("");

		const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
		if (!emailRegex.test(email)) {
			setErrorMsg("Please enter a valid email address.");
			return;
		}

		setLoading(true);
		const {
			data: { session },
			error,
		} = await supabase.auth.signUp({
			email,
			password,
			options: { data: { username } },
		});

		if (error) {
			setErrorMsg(error.message);
			setLoading(false);
			return;
		}

		if (!session) {
			setErrorMsg("Please check your inbox for verified sign up link!");
			setLoading(false);
			return;
		}
	}

	return (
		<SafeAreaView style={[styles.container, { backgroundColor: pageBg }]}>
			<KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={styles.flex}>
				<ScrollView contentContainerStyle={styles.scrollContent} keyboardShouldPersistTaps="handled">
					<View style={styles.header}>
						<Text style={[styles.title, { color: primaryText }]}>Create Account</Text>
						<Text style={[styles.subtitle, { color: secondaryText }]}>
							Join Spartan to start finding value.
						</Text>
					</View>

					{errorMsg ? <Text style={[styles.errorText, { color: liveRed }]}>{errorMsg}</Text> : null}

					<View style={styles.formGroup}>
						<View style={[styles.inputContainer, { borderColor: cardBorder }]}>
							<TextInput
								style={[styles.input, { color: primaryText }]}
								placeholder="Username"
								placeholderTextColor={tertiaryText}
								value={username}
								onChangeText={setUsername}
								autoCapitalize="none"
								autoCorrect={false}
								autoComplete="off"
							/>
						</View>
						<View style={[styles.inputContainer, { borderColor: cardBorder }]}>
							<TextInput
								style={[styles.input, { color: primaryText }]}
								placeholder="Email"
								placeholderTextColor={tertiaryText}
								value={email}
								onChangeText={setEmail}
								autoCapitalize="none"
								autoCorrect={false}
								keyboardType="email-address"
								autoComplete="off"
							/>
						</View>
						<View style={[styles.inputContainer, { borderColor: cardBorder }]}>
							<TextInput
								style={[styles.input, { color: primaryText }]}
								placeholder="Password"
								placeholderTextColor={tertiaryText}
								value={password}
								onChangeText={setPassword}
								secureTextEntry
								autoComplete="off"
								textContentType="none"
							/>
						</View>

						<TouchableOpacity
							onPress={signUpWithEmail}
							disabled={loading}
							style={[styles.submitButton, { backgroundColor: oddsBlue, opacity: loading ? 0.7 : 1 }]}
						>
							{loading ? (
								<ActivityIndicator color="white" />
							) : (
								<Text style={styles.submitButtonText}>Sign Up</Text>
							)}
						</TouchableOpacity>
					</View>

					<View style={styles.footer}>
						<Text style={{ color: secondaryText }}>Already have an account?</Text>
						<Link href="/(auth)/login" asChild>
							<TouchableOpacity>
								<Text style={[styles.linkText, { color: oddsBlue }]}>Sign In</Text>
							</TouchableOpacity>
						</Link>
					</View>
				</ScrollView>
			</KeyboardAvoidingView>
		</SafeAreaView>
	);
}

const styles = StyleSheet.create({
	container: {
		flex: 1,
	},
	flex: {
		flex: 1,
	},
	scrollContent: {
		flexGrow: 1,
		paddingTop: 128,
		paddingHorizontal: 32,
	},
	header: {
		marginBottom: 32,
	},
	title: {
		fontSize: 30,
		fontWeight: "900",
		marginBottom: 8,
	},
	subtitle: {
		fontSize: 16,
	},
	errorText: {
		fontWeight: "500",
		marginBottom: 16,
		textAlign: "center",
	},
	formGroup: {
		gap: 16,
	},
	inputContainer: {
		borderWidth: 1,
		borderRadius: 12,
		paddingHorizontal: 16,
		height: 56,
		justifyContent: "center",
	},
	input: {
		flex: 1,
		fontSize: 16,
		paddingVertical: 0,
	},
	submitButton: {
		borderRadius: 12,
		height: 56,
		justifyContent: "center",
		alignItems: "center",
	},
	submitButtonText: {
		color: "#fff",
		fontWeight: "700",
		fontSize: 18,
	},
	footer: {
		marginTop: 24,
		flexDirection: "row",
		justifyContent: "center",
		gap: 4,
	},
	linkText: {
		fontWeight: "700",
	},
});
