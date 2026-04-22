import { fireEvent, render, waitFor } from "@testing-library/react-native";
import { router } from "expo-router";
import React from "react";
import PlansScreen from "../plans";

// Mock Expo Router
jest.mock("expo-router", () => ({
	router: {
		dismiss: jest.fn(),
		back: jest.fn(),
		push: jest.fn(),
	},
	Stack: {
		Screen: () => null,
	},
}));

// Mock Supabase
jest.mock("@/lib/supabase", () => ({
	supabase: {
		from: jest.fn(() => ({
			update: jest.fn(() => ({
				eq: jest.fn(() => Promise.resolve({ error: null })),
			})),
		})),
	},
}));

// Mock Auth Store
const mockRefreshProfile = jest.fn();
jest.mock("@/stores/authStore", () => ({
	useAuthStore: jest.fn(() => ({
		user: { id: "test-user-id" },
		profile: { tier: "basic" },
		refreshProfile: mockRefreshProfile,
	})),
}));

describe("PlansScreen", () => {
	it("renders correctly", () => {
		const { getByText } = render(<PlansScreen />);
		expect(getByText("Manage Plan")).toBeTruthy();
		expect(getByText("Basic")).toBeTruthy();
		expect(getByText("Pro")).toBeTruthy();
	});

	it("handles plan switch logic successfully", async () => {
		const { getByText } = render(<PlansScreen />);

		const proButton = getByText("Pro");
		fireEvent.press(proButton);

		// Expect loading or success message interactions if needed
		// Assuming optimistic updates or quick resolution in mock:

		await waitFor(() => {
			// In the component, successful update sets successMsg
			// and renders the "Plan Updated!" view.
			expect(getByText("Plan Updated!")).toBeTruthy();
		});
	});

	it("calls router.dismiss() when closing or returning", async () => {
		const { getByText } = render(<PlansScreen />);

		// Simulate success state first to access "Return to Profile"
		const proButton = getByText("Pro");
		fireEvent.press(proButton);

		await waitFor(() => {
			expect(getByText("Return to Profile")).toBeTruthy();
		});

		const returnButton = getByText("Return to Profile");
		fireEvent.press(returnButton);

		expect(router.dismiss).toHaveBeenCalled();
	});
});
