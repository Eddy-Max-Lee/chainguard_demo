import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./public-e2e",
  testMatch: "admin.spec.js",
  workers: 1,
  timeout: 30000,
  use: {
    baseURL: "http://127.0.0.1:8877/chainguard/",
    browserName: "chromium",
  },
  webServer: {
    command:
      "PYTHONPATH=.. ../.venv/bin/python -m uvicorn admin_browser_app:app --app-dir ../tests --host 127.0.0.1 --port 8877",
    url: "http://127.0.0.1:8877/chainguard/admin",
    reuseExistingServer: false,
  },
});
