import { defineConfig, devices } from "@playwright/test";

// The stack under test: docker compose -f docker-compose.yml
// -f docker-compose.mock.yml up (the app, the VoIP.ms mock and Mailpit).
export default defineConfig({
  testDir: "tests",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  retries: 0,
  workers: 1,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    trace: "retain-on-failure",
    ...devices["Desktop Chrome"],
    // E2E_SLOW_MO=1500 with --headed: slow enough to watch.
    launchOptions: { slowMo: Number(process.env.E2E_SLOW_MO ?? 0) },
  },
});
