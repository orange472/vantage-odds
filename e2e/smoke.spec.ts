import { test, expect } from "@playwright/test";

test("app loads and renders root layout", async ({ page }) => {
  await page.goto("/");
  // Expo web serves the app at root — verify it renders something
  // beyond a blank page (not just "Loading...")
  await expect(page.locator("body")).not.toBeEmpty();
  await expect(page.locator("body")).not.toHaveText(/Loading\.\.\./);
});
