import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./public-e2e",
  timeout: 120000,
  workers: 1,
  use: {
    baseURL: "https://panoviz.xyz/chainguard/",
    browserName: "chromium",
    viewport: { width: 1440, height: 1000 },
  },
  reporter: "list",
  outputDir: "test-results/public",
});
