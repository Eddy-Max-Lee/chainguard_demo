import { test, expect } from "@playwright/test";
import fs from "node:fs/promises";
const site = process.env.UX_BASE_URL || "http://127.0.0.1:8779/";

async function reportScreen(page) {
  await page.route("**/api/session", (route) => route.fulfill({json: route.request().method() === "GET" ? {analysis: {level: "high", case_id: "saved-case", accounts: [{type: "line", value: "test_teacher"}], title: "風險高", summary: "暫停付款", signals: [], links: [], addresses: []}, messages: []} : {ready: true}}));
  await page.goto(site);
  await expect(page.locator("#flag-section")).toBeVisible();
  await page.locator("#flag-consent").check();
}

test("回報成功顯示已保存而非只收到", async ({page}) => {
  await page.route("**/api/report", (route) => route.fulfill({json: {ok: true, added: 1, duplicates: 0, status: "added", notice: "已保存 1 個帳號的回報。"}}));
  await reportScreen(page);
  await page.locator("#flag-button").click();
  await expect(page.locator("#flag-done")).toContainText("已保存 1 個帳號");
});

test("重複回報明確顯示本次未新增", async ({page}) => {
  await page.route("**/api/report", (route) => route.fulfill({json: {ok: true, added: 0, duplicates: 1, status: "already_reported", notice: "先前已回報，本次未新增。"}}));
  await reportScreen(page);
  await page.locator("#flag-button").click();
  await expect(page.locator("#flag-done")).toContainText("先前已回報，本次未新增");
});

test("未達公開門檻不顯示為零則回報", async ({page}) => {
  await page.route("**/api/lookup", (route) => route.fulfill({json: {type: "line", value: "test_teacher", reports: {count: 0, status: "below_threshold"}, official: [], official_status: "not_connected"}}));
  await reportScreen(page);
  await page.locator("#lookup-input").fill("test_teacher");
  await page.locator("#lookup-kind").selectOption("line");
  await page.locator("#lookup-button").click();
  await expect(page.locator("#lookup-result")).toContainText("已有回報，尚未達公開門檻");
  await expect(page.locator("#lookup-result")).not.toContainText("0 則有效回報");
});

test("保存失敗保留回報表單並允許重試", async ({page}) => {
  let attempts = 0;
  await page.route("**/api/report", (route) => { attempts++; return route.fulfill(attempts === 1 ? {status: 503, json: {detail: "回報暫時無法保存，請稍後重試"}} : {json: {ok: true, added: 1, notice: "已保存 1 個帳號的回報。"}}); });
  await reportScreen(page);
  await page.locator("#flag-button").click();
  await expect(page.locator("#flag-error")).toContainText("無法保存");
  await expect(page.locator("#flag-done")).toBeHidden();
  await page.locator("#flag-button").click();
  await expect(page.locator("#flag-done")).toContainText("已保存");
});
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
  await page.locator("#result .report-button").click();
  await page.locator(".report-original summary").click();
  await expect(page.locator("#report-original")).toHaveText(text);
  await page.locator("#report-include-original").check();
  await page.evaluate(()=>{const create=window.createReportPdf;window.createReportPdf=(text,images)=>{window.exportedText=text;return create(text,images);};});
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.locator("#report-download").click(),
  ]);
  const buffer = await fs.readFile(await download.path());
  const report = await page.evaluate(()=>window.exportedText);
  expect(report).toContain(text);
  expect(report).not.toContain("尚未查核的新草稿乙");
  expect(buffer.subarray(0, 5).toString()).toBe('%PDF-');
});
