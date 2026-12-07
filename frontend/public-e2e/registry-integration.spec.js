import { test, expect } from "@playwright/test";
import fs from "node:fs/promises";
const site = process.env.UX_BASE_URL || "http://127.0.0.1:8779/";
test("報告使用已查核原文，不會改成使用者後來編輯的草稿", async ({ page }) => {
  const text = "已完成查核的原文甲：要求先繳稅才能出金";
  await page.route("**/api/session", (route) =>
    route.fulfill({
      json:
        route.request().method() === "GET"
          ? {
              analysis: {
                level: "high",
                title: "風險高",
                summary: "暫停付款",
                mode: "rules_fallback",
                signals: [],
                links: [],
                addresses: [],
                data_gaps: [],
                analyzed_text: text,
                content_status: "public_threads_metadata",
              },
              messages: [],
            }
          : { ready: true },
    }),
  );
  await page.goto(site);
  await expect(page.locator("#result")).toBeVisible();
  await page.locator("#post").fill("尚未查核的新草稿乙：完全不同內容");
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.locator("#result .report-button").click(),
  ]);
  const buffer = await fs.readFile(await download.path());
  const report = buffer.toString("utf8");
  expect(report).toContain(text);
  expect(report).not.toContain("尚未查核的新草稿乙");
  expect([...buffer.subarray(0, 3)]).toEqual([239, 187, 191]);
});
