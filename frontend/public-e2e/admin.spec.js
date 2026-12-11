import { test, expect } from "@playwright/test";

test("新版後台讀回公開回報並保存審核依據", async ({page, request}) => {
  const headers = {Origin: "http://127.0.0.1:8877", "X-ChainGuard-Request": "1"};
  await request.post("api/session", {headers});
  const analyzed = await request.post("api/analyze", {headers, data: {content: "保證獲利 LINE ID: browser_teacher"}});
  const data = await analyzed.json();
  const saved = await request.post("api/report", {headers, data: {accounts: data.accounts, case_id: data.case_id}});
  expect(saved.ok()).toBeTruthy();
  await page.goto("admin");
  await page.locator("#password").fill("ntpu_12");
  await page.getByRole("button", {name: "登入後台"}).click();
  await page.getByRole("button", {name: "回報與申訴", exact: true}).click();
  const card = page.locator(".community-item").filter({hasText: "browser_teacher"}).first();
  await expect(card).toContainText("待審核");
  await card.getByRole("textbox", {name: "審核依據（必填）"}).fill("已核對合成測試證據");
  await card.getByRole("button", {name: "保留回報", exact: true}).click();
  await expect(card).toContainText("審核依據：已核對合成測試證據");
  await page.reload();
  await page.getByRole("button", {name: "回報與申訴", exact: true}).click();
  await expect(page.locator(".community-item").filter({hasText: "browser_teacher"}).first()).toContainText("保留回報");
});

test("回報清單讀取失敗與空清單分開顯示並可重試", async ({page}) => {
  let fail = true;
  await page.route("**/api/admin/community/items", (route) => route.fulfill(fail ? {status: 503, json: {detail: "資料庫暫時不可用"}} : {json: {reports: [], appeals: []}}));
  await page.goto("admin");
  await page.locator("#password").fill("ntpu_12");
  await page.getByRole("button", {name: "登入後台"}).click();
  await page.getByRole("button", {name: "回報與申訴", exact: true}).click();
  await expect(page.locator("#community-status")).toContainText("讀取失敗");
  fail = false;
  await page.getByRole("button", {name: "重新整理", exact: true}).click();
  await expect(page.locator("#community-status")).toContainText("目前沒有保存期限內");
});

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
  await expect(page.locator(".trace-inspector")).toContainText("flagged");
  await expect(page.locator(".detail")).not.toContainText("8 STEPS");
  await expect(
    page.locator('.trace-node[data-node="input:image:0"]'),
  ).toHaveCount(1);
  await expect(
    page.locator(
      '.trace-edge[data-source="entity:url:0"][data-target="check:url:0:local"]',
    ),
  ).toHaveCount(1);
  await page
    .locator(".trace-extracted button")
    .filter({ hasText: "甲投資公司" })
    .click();
  await expect(page.locator(".trace-inspector")).toContainText("甲投資公司");
  await page.locator('.trace-node[data-node="query:name:0"]').click();
  await expect(page.locator(".trace-inspector")).toContainText(
    "甲投資公司 詐騙",
  );
  await page.getByRole("button", { name: "符合寬度", exact: true }).click();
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
  await page.locator('.trace-node[data-node="integration"]').click();
  await expect(page.locator(".trace-inspector")).toContainText("歷史風險證據");
  await page.getByRole("button", { name: "新增查核" }).click();
  await page.locator("#sample").fill("保證收益，每日三倍，立即匯款");
  await page.getByRole("button", { name: "開始查核" }).click();
  await expect(page.locator("#dialog")).not.toBeVisible();
  await expect(page.locator("#tasks .task")).toHaveCount(3);
  await expect(page.locator("#tasks .task").first()).toContainText("已完成", {
    timeout: 15000,
  });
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

test("branch graph supports keyboard selection, zoom and narrow screens", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("admin/");
  await page.locator("#password").fill("ntpu_12");
  await page.getByRole("button", { name: "登入後台" }).click();
  await page.locator("#tasks .task").filter({ hasText: "alice" }).click();
  const image = page.locator('.trace-node[data-node="image:read:0"]');
  await image.focus();
  await image.press("Enter");
  await expect(page.locator(".trace-inspector")).toContainText("Vision model");
  await expect(page.locator(".trace-inspector")).toContainText(
    "圖片中的風險投資",
  );
  const svg = page.locator(".trace-svg");
  const before = Number(await svg.getAttribute("width"));
  await page.getByRole("button", { name: "放大資料流", exact: true }).click();
  expect(Number(await svg.getAttribute("width"))).toBeGreaterThan(before);
  await page.getByRole("button", { name: "符合寬度", exact: true }).click();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: "test-results/admin-branches-mobile.png",
    fullPage: true,
  });
});

test("Overview opens the shared HTML and live task graph survives reload", async ({
  page,
}) => {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("admin");
  await page.locator("#password").fill("ntpu_12");
  await page.getByRole("button", { name: "登入後台" }).click();
  const popupPromise = page.waitForEvent("popup");
  await page.getByRole("button", { name: "Overview", exact: true }).click();
  const overview = await popupPromise;
  await overview.waitForLoadState("networkidle");
  await expect(overview.locator("h1")).toContainText("REQUEST");
  expect(
    await overview.evaluate(
      () => ChainGuardWorkflow.build("full").nodes.length,
    ),
  ).toBeGreaterThan(100);
  await overview.close();
  await page.getByRole("button", { name: "新增查核" }).click();
  await page.locator("#sample").fill("即時公司宣稱保證收益，請查核");
  await page.getByRole("button", { name: "開始查核", exact: true }).click();
  await expect(page.locator(".trace-node.trace-ai.trace-running")).toHaveCount(
    1,
    { timeout: 10000 },
  );
  const key = await page
    .locator("#tasks .task")
    .first()
    .getAttribute("data-key");
  await page.reload();
  await expect(page.locator(`#tasks .task[data-key="${key}"]`)).toBeVisible();
  await page.locator(`#tasks .task[data-key="${key}"]`).click();
  await expect(page.locator(`#tasks .task[data-key="${key}"]`)).toContainText(
    "已完成",
    { timeout: 15000 },
  );
  await expect(page.locator(".trace-extracted")).toContainText("即時公司");
  await expect(page.locator(".trace-node.trace-running")).toHaveCount(0);
  const templates = await page
    .locator(".trace-node")
    .evaluateAll((nodes) => nodes.map((n) => n.dataset.workflow));
  expect(templates).not.toContain("ai-synthesis");
  expect(errors).toEqual([]);
});
