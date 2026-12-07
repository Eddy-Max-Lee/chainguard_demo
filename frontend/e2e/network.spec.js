import { test, expect } from "@playwright/test";
const evidence = {
  permalink: "https://www.threads.com/@first/post/REAL1",
  post_id: "REAL1",
  analysis_key: "analysis-one",
  checked_at: "2026-12-07T09:30:00Z",
  indicator: "https://example.org/reported/path?campaign=observed",
  provider: "GoPlus",
  provider_scope: "url_domain",
  provider_checked_at: "2026-12-01T06:00:00Z",
  provider_flags: ["malicious_address"],
};
const graph = {
  nodes: [
    {
      id: "a",
      kind: "account",
      value: "first",
      label: "@first",
      risk: "observed",
      account_count: 1,
      evidence: [evidence],
    },
    {
      id: "b",
      kind: "account",
      value: "second",
      label: "@second",
      risk: "observed",
      account_count: 1,
      evidence: [],
    },
    {
      id: "w",
      kind: "wallet",
      value: "0x1234567890123456789012345678901234567890",
      label: "共享錢包",
      risk: "flagged",
      account_count: 2,
      evidence: [evidence],
    },
    {
      id: "d",
      kind: "domain",
      value: "example.org",
      label: "example.org",
      risk: "unknown",
      account_count: 1,
      evidence: [],
    },
  ],
  edges: [
    {
      id: "aw",
      source: "a",
      target: "w",
      relation: "mentions",
      risk: "flagged",
      evidence: [evidence],
    },
    {
      id: "bw",
      source: "b",
      target: "w",
      relation: "mentions",
      risk: "flagged",
      evidence: [{ ...evidence, permalink: "javascript:alert(1)" }],
    },
    {
      id: "ad",
      source: "a",
      target: "d",
      relation: "links_to",
      risk: "unknown",
      evidence: [evidence],
    },
  ],
  clusters: [],
  stats: { accounts: 2, shared_indicators: 1, links: 3, posts: 1 },
  truncated: false,
  notice: "共同指標僅代表關聯，不等於詐騙定論。",
};
async function open(page, response = graph) {
  const requests = [];
  await page.route("**/api/intelligence/graph?**", (route) => {
    requests.push(new URL(route.request().url()));
    return route.fulfill({ json: response });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "關聯調查", exact: true }).click();
  return requests;
}
for (const width of [1280, 375])
  test.describe(`network ${width}`, () => {
    test.use({ viewport: { width, height: 900 } });
    test("real API graph selection, evidence, filters and mobile layout", async ({
      page,
    }) => {
      const requests = await open(page);
      await expect(page.locator(".intelligence-network")).toContainText(
        "Level 4",
      );
      await expect(page.locator(".network-node")).toHaveCount(4);
      await page.locator('.network-node[data-node-id="w"]').focus();
      await page.keyboard.press("Enter");
      await expect(page.locator(".network-detail")).toContainText(
        graph.nodes[2].value,
      );
      await expect(page.locator(".network-detail")).toContainText("2026");
      await expect(page.locator(".network-detail a").first()).toHaveAttribute(
        "href",
        evidence.permalink,
      );
      await expect(
        page.locator('.network-detail a[href^="javascript:"]'),
      ).toHaveCount(0);
      await expect(page.locator(".network-detail")).toContainText(
        "命中風險標籤",
      );
      await expect(page.locator(".network-detail")).toContainText("GoPlus");
      await expect(page.locator(".network-detail")).toContainText(
        evidence.indicator,
      );
      await expect(page.locator(".network-detail")).toContainText("url_domain");
      await expect(page.locator(".network-detail")).toContainText(
        "malicious_address",
      );
      await expect(page.locator(".network-detail")).toContainText(
        "供應商查詢時間",
      );
      await expect(page.locator(".network-detail")).toContainText("2026/12/1");
      await page.getByLabel("只看共同指標").check();
      await expect
        .poll(() => requests.at(-1)?.searchParams.get("shared_only"))
        .toBe("true");
      await page.getByLabel("只看情報風險標籤").check();
      await expect
        .poll(() => requests.at(-1)?.searchParams.get("risk_only"))
        .toBe("true");
      await page.getByLabel("搜尋關聯線索").fill("0x123");
      await page.getByRole("button", { name: "查詢關聯", exact: true }).click();
      await expect
        .poll(() => requests.at(-1)?.searchParams.get("query"))
        .toBe("0x123");
      await page.getByRole("button", { name: "重設篩選", exact: true }).click();
      await expect
        .poll(() => requests.at(-1)?.searchParams.get("query"))
        .toBe("");
      await expect(page.getByLabel("只看共同指標")).not.toBeChecked();
      await expect(page.locator(".network-legend")).toContainText("全部關聯");
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
      await page.getByRole("button", { name: "清單檢視", exact: true }).click();
      await expect(page.locator(".network-node-list")).toBeVisible();
      await page.locator(".network-node-list button").first().focus();
      await page.keyboard.press("Space");
      await expect(page.locator(".network-detail")).toContainText("first");
    });
    test("empty is explicit without invented risk statistics", async ({
      page,
    }) => {
      await open(page, {
        nodes: [],
        edges: [],
        clusters: [],
        stats: { accounts: 0, shared_indicators: 0, links: 0, posts: 0 },
        truncated: false,
        notice: "無紀錄",
      });
      await expect(page.locator(".network-empty")).toContainText(
        "沒有符合條件",
      );
      await expect(page.locator(".network-node")).toHaveCount(0);
      await expect(page.locator(".intelligence-network")).not.toContainText(
        "HIGH",
      );
    });
    test("loading and failure are separate states, with retry", async ({
      page,
    }) => {
      await page.route("**/api/intelligence/graph?**", (route) =>
        route.fulfill({ status: 503, json: { detail: "情報服務暫時離線" } }),
      );
      await page.goto("/");
      await page.getByRole("button", { name: "關聯調查", exact: true }).click();
      await expect(page.locator(".network-error")).toContainText(
        "情報服務暫時離線",
      );
      await expect(page.locator(".network-empty")).toHaveCount(0);
      let release;
      const waiting = new Promise((r) => (release = r));
      await page.route("**/api/intelligence/graph?**", async (route) => {
        await waiting;
        await route.fulfill({ json: graph });
      });
      await page
        .getByRole("button", { name: "重新載入關聯", exact: true })
        .click();
      await expect(page.locator(".network-loading")).toContainText("讀取");
      release();
      await expect(page.locator(".network-node")).toHaveCount(4);
    });
  });
