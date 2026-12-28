import { defineConfig, devices } from "@playwright/test";

const baseURL = process.env.E2E_URL ?? "http://127.0.0.1:58281/claimgraph/";
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  expect: { timeout: 20_000 },
  workers: Number(process.env.E2E_WORKERS ?? 2),
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  reporter: [["list"]],
  use: { baseURL, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", testIgnore: /live|mobile/, use: { ...devices["Desktop Chrome"], viewport: { width: 1360, height: 900 } } },
    { name: "mobile", testMatch: /mobile/, use: { ...devices["Pixel 7"] } },
    // Against a stack with a real model. Costs money or CPU, so never part of CI.
    { name: "live", testMatch: /live/, timeout: 900_000, use: { ...devices["Desktop Chrome"], viewport: { width: 1360, height: 900 } } },
  ],
});
