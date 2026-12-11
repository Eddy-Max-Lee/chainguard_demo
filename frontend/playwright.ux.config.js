import { defineConfig, devices } from "@playwright/test";
export default defineConfig({
  testDir: "./public-e2e",
  testMatch: [
    "**/report.spec.js",
    "**/ux-handoff.spec.js",
    "**/registry-integration.spec.js",
    "**/webkit-focus.spec.js",
    "**/handbook-port.spec.js",
    "**/ocr.spec.js",
    "**/composer.spec.js",
    "**/tx-lookup.spec.js",
  ],
  workers: 1,
  timeout: 60000,
  reporter: "list",
  outputDir: "test-results/ux",
  projects: [
    {
      name: "chromium",
      use: { browserName: "chromium", viewport: { width: 1280, height: 900 } },
    },
    {
      name: "webkit-iphone",
      use: { ...devices["iPhone 13 Mini"], browserName: "webkit" },
    },
  ],
  webServer: process.env.UX_BASE_URL
    ? undefined
    : {
        command:
          "python3 -m http.server 8779 --bind 127.0.0.1 --directory ../public_site",
        url: "http://127.0.0.1:8779",
        reuseExistingServer: !process.env.CI,
      },
});
