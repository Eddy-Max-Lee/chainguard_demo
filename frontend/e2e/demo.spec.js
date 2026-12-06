import { test, expect } from "@playwright/test";
test("完整 Demo：出金、關懷、人工處置、稽核驗證與竄改", async ({ page }) => {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await expect(page.getByText("在出金之前，看見風險。")).toBeVisible();
  await page.getByRole("button", { name: "情境 A：正常出金" }).click();
  await expect(page.locator(".risk-score")).toContainText("低風險");
  await page.getByRole("button", { name: "情境 B：可疑出金" }).click();
  await expect(page.locator(".risk-score")).toContainText("高風險");
  await page.screenshot({
    path: "../aidlc/spaces/default/intents/261206-chainguard-mvp/verification/dashboard.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "動態關懷", exact: true }).click();
  await page
    .getByRole("button", { name: "測試假投資情境", exact: true })
    .click();
  await page.getByRole("button", { name: "送出關懷回覆" }).click();
  await expect(page.locator(".signal-tags")).toContainText("出金前繳費", {
    timeout: 40000,
  });
  await expect(page.locator(".message-label").last()).toContainText(
    /AI 關懷|規則式備援/,
  );
  await page.getByRole("button", { name: "人工複核", exact: true }).click();
  await page
    .getByLabel("處置原因")
    .fill("使用者提及保證收益與出金前繳費，暫緩模擬轉帳並安排獨立查證。");
  await page.getByRole("button", { name: "暫緩出金", exact: true }).click();
  await expect(page.locator(".review-history")).toContainText("暫緩模擬出金");
  await page.getByRole("button", { name: "證據與驗證", exact: true }).click();
  await page.getByRole("button", { name: "驗證報告", exact: true }).click();
  await expect(page.locator(".verify-result")).toContainText("均通過驗證");
  await page.getByRole("button", { name: "竄改測試", exact: true }).click();
  await expect(page.locator(".verify-result")).toContainText(
    "驗證失敗（預期）",
  );
  await page.screenshot({
    path: "../aidlc/spaces/default/intents/261206-chainguard-mvp/verification/audit.png",
    fullPage: true,
  });
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("button", { name: "匯出 JSON", exact: true }).click();
  expect((await downloadPromise).suggestedFilename()).toMatch(
    /^sentinel-.*\.json$/,
  );
  expect(errors).toEqual([]);
});
test("手機版可操作且無水平溢出", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "情境 B：可疑出金" }).click();
  await expect(page.locator(".risk-score")).toContainText("高風險");
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(overflow).toBe(false);
  await page.screenshot({
    path: "../aidlc/spaces/default/intents/261206-chainguard-mvp/verification/mobile.png",
    fullPage: true,
  });
});
