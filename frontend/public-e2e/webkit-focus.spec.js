import { test, expect } from "@playwright/test";
test("WebKit 手機輸入框保持16px與縮放比例", async ({ page, browserName }) => {
  test.skip(browserName !== "webkit");
  await page.route("**/api/session", (route) =>
    route.fulfill({
      json:
        route.request().method() === "GET"
          ? { analysis: null, messages: [] }
          : { ready: true },
    }),
  );
  await page.goto(process.env.UX_BASE_URL || "http://127.0.0.1:8779/");
  for (const id of ["post", "chat-input"]) {
    const input = page.locator("#" + id);
    await expect(input).toHaveCSS("font-size", "16px");
    const before = await page.evaluate(() => visualViewport.scale);
    await input.focus();
    const after = await page.evaluate(() => visualViewport.scale);
    expect(after).toBe(before);
  }
});
