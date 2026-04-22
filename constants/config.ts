import { Platform } from "react-native";

const LOCALHOST = Platform.OS === "android" ? "http://10.0.2.2:8000" : "http://localhost:8000";
// Use the exposed Expo env var, or fallback to localhost for simulator
export const API_URL = process.env.EXPO_PUBLIC_API_URL || "http://127.0.0.1:8000";

// For physical devices, use LAN_IP. For Simulators, use LOCALHOST.
// Currently hardcoded to LAN_IP for your iPhone testing.
