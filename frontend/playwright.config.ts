import { defineConfig, devices } from "@playwright/test";

/** Runs against a running stack with real AI models: see TESTING_GUIDE.md. */
export default defineConfig({
  testDir: "./e2e",
  // Generous, because a laptop on battery runs the local model at a third of its usual speed.
  timeout: 360_000,
  expect: { timeout: 15_000 },
  retries: 0,
  // One local model answers every request, so parallel tests would only wait for each other.
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_URL ?? "http://localhost:5173",
    trace: "retain-on-failure",
    ...devices["Desktop Chrome"],
    // Set E2E_BROWSER=msedge or chrome to use an installed browser instead of downloading one.
    channel: process.env.E2E_BROWSER,
    viewport: { width: 1440, height: 900 },
  },
});
