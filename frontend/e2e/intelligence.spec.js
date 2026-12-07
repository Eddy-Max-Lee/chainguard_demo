import { test, expect } from "@playwright/test";

test("本機後台可依貼文帳號錢包網址查詢且呈現來源", async ({ page }) => {
  const requests = [];
  await page.route("**/api/intelligence/records?**", (route) => {
    const u = new URL(route.request().url());
    requests.push(u);
    return route.fulfill({
      json: {
        stats: {
          counts: { post: 1, account: 1, wallet: 1, url: 1 },
          cache_hits: 3,
        },
        records: [
          {
            kind: "post",
            value: "demo-content-hash",
            content: "【虛構查核】要求先繳稅才能出金",
            status: "high",
            last_checked: "2026-12-06T00:00:00Z",
            hit_count: 2,
            source_count: 1,
            sources: [
              {
                checked_at: "2026-12-06T00:00:00Z",
                source: {
                  permalink: "https://www.threads.com/@demo/post/EXAMPLE",
                },
              },
            ],
          },
        ],
      },
    });
  });
  await page.goto("./");
  await page.getByRole("button", { name: "查核紀錄", exact: true }).click();
  await expect(page.locator(".registry-table")).toContainText("先繳稅才能出金");
  await expect(page.locator(".registry-page")).toContainText("帳號紀錄只表示");
  await page.getByLabel("類型", { exact: true }).selectOption("wallet");
  await page.getByLabel("搜尋線索").fill("0x123");
  await page.getByRole("button", { name: "查詢紀錄", exact: true }).click();
  await expect
    .poll(() => requests.at(-1)?.searchParams.get("kind"))
    .toBe("wallet");
  expect(requests.at(-1).searchParams.get("query")).toBe("0x123");
});
