import { test, expect } from "@playwright/test";
import fs from "node:fs/promises";
const site = process.env.UX_BASE_URL || "http://127.0.0.1:8779/";
test("報案 PDF 只保留報案資料與查證欄位，不附 AI 原文或未查核草稿", async ({ page }) => {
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
  await page.evaluate(() => {
    const render = window.createReportPdf;
    window.createReportPdf = text => {
      window.__reportText = text;
      return render(text);
    };
  });
  await page.locator("#post").fill("尚未查核的新草稿乙：完全不同內容");
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.locator("#police-report .report-button").click(),
  ]);
  const buffer = await fs.readFile(await download.path());
  const report = await page.evaluate(() => window.__reportText);
  expect(report).not.toContain(text);
  expect(report).not.toContain("尚未查核的新草稿乙");
  expect([...report.matchAll(/【([^】]+)】/g)].map(match => match[1])).toEqual([
    "本人提供與鏈上帶入資料（請核對來源）",
    "BNB Chain 鏈上查證（外部資料，非收款安全證明）",
    "報案時請準備",
  ]);
  expect(buffer.subarray(0, 5).toString()).toBe("%PDF-");
});
