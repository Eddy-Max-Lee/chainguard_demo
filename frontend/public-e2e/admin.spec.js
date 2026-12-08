import { test, expect } from "@playwright/test";

test("password login, real evidence, filters, graph navigation and manual analysis", async ({
  page,
}) => {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (
      message.type() === "error" &&
      message.text().includes("Content Security Policy")
    )
      errors.push(message.text());
  });
  await page.goto("admin");
  await expect(page.locator("#loginpanel")).toBeVisible();
  await expect(page.locator("#workspace")).toBeHidden();
  await page.locator("#password").fill("incorrect");
  await page.getByRole("button", { name: "登入後台" }).click();
  await expect(page.locator("#loginerror")).toContainText("密碼不正確");
  await page.locator("#password").fill("ntpu_12");
  await page.getByRole("button", { name: "登入後台" }).click();
  await expect(page.locator("#tasks .task")).toHaveCount(2);
  await page.locator("#tasks .task").filter({ hasText: "alice" }).click();
  await expect(page.locator(".detail pre")).toContainText("flagged");
  await page.getByRole("button", { name: "執行異常" }).click();
  await expect(page.locator("#tasks .task")).toHaveCount(1);
  await expect(page.locator("#tasks .task")).toContainText("bob");
  await page.getByRole("button", { name: "跨帳號威脅圖譜" }).click();
  await expect(page.locator("#nodes .node")).toHaveCount(4);
  await expect(page.locator("#graphcount")).toContainText("2 個帳號");
  await page.getByRole("button", { name: "只看共同指標" }).click();
  await expect(page.locator("#nodes .node")).toHaveCount(4);
  await page.locator('#nodes [aria-label="@alice"]').click();
  await expect(page.locator("#graphdetail")).toContainText("alice");
  await page.locator("#graphdetail .casejump").first().click();
  await expect(page.locator("#operations")).toBeVisible();
  await expect(page.locator("#tasks .task")).toHaveCount(1);
  await page.getByRole("button", { name: /07 \/ EVIDENCE/ }).click();
  await expect(page.locator(".detail pre")).toContainText("歷史風險證據");
  await page.getByRole("button", { name: "新增查核" }).click();
  await page.locator("#sample").fill("保證收益，每日三倍，立即匯款");
  await page.getByRole("button", { name: "開始查核" }).click();
  await expect(page.locator("#analysisresult")).toContainText("請先查證");
  await page.getByRole("button", { name: "取消", exact: true }).click();
  await expect(page.locator("#tasks .task")).toHaveCount(3);
  await page.reload();
  await expect(page.locator("#workspace")).toBeVisible();
  await page.getByRole("button", { name: "登出", exact: true }).click();
  await expect(page.locator("#loginpanel")).toBeVisible();
  expect(errors).toEqual([]);
});

test("trailing slash and mobile navigation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("admin/");
  await page.locator("#password").fill("ntpu_12");
  await page.getByRole("button", { name: "登入後台" }).click();
  await expect(
    page.locator("#tasks .task").filter({ hasText: "alice" }),
  ).toHaveCount(1);
  await page.getByRole("button", { name: "跨帳號威脅圖譜" }).click();
  await expect(page.locator("#intel")).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
});
