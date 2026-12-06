import { test, expect } from "@playwright/test";

test("清除後即使新會話受限，也不留舊內容在畫面", async ({page}) => {
  let creates=0;
  await page.route('**/chainguard/api/session', async route=>{
    const method=route.request().method();
    if(method==='GET') return route.fulfill({json:{analysis:{level:'unknown',title:'測試私密內容',summary:'測試私密摘要',mode:'rules_fallback',signals:[],links:[],addresses:[],data_gaps:[],content_status:'pasted_text'},messages:[]}});
    if(method==='POST' && ++creates>1) return route.fulfill({status:429,json:{detail:'rate limit'}});
    return route.fulfill({json:{ready:true}});
  });
  await page.goto('./');
  await expect(page.locator('#result')).toBeVisible();
  await page.locator('#clear').click();
  await expect(page.locator('#result')).toBeHidden();
  await expect(page.locator('#notice')).toContainText('內容已清除');
  await expect(page.locator('#messages')).toContainText('已清除');
});

test("代理限流時顯示可理解的訊息", async ({ page }) => {
  await page.route('**/chainguard/api/chat', route => route.fulfill({status:429,contentType:'text/html',body:'<html>Too many requests</html>'}));
  await page.goto('./');
  await expect(page.locator('#send')).toBeEnabled();
  await page.locator('#chat-input').fill('我很擔心');
  await page.locator('#send').click();
  await expect(page.locator('#notice')).toContainText('使用較頻繁');
  await expect(page.locator('#notice')).not.toContainText('Unexpected');
});

test("公開網站：真實查核、情緒支持、法律資訊、會話隔離與清除", async ({
  page,
  browser,
}) => {
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("./");
  await expect(page.locator("#check-button")).toBeEnabled();
  await page
    .locator("#post")
    .fill(
      "網路投資老師提供專屬地址，保證獲利，每日穩定收益3%，今天限量10個名額。要先繳稅才能出金，請保密。網址：https://example.com",
    );
  await page.locator("#consent").check();
  await page.locator("#check-button").click();
  await expect(page.locator("#result")).toBeVisible({ timeout: 90000 });
  await expect(page.locator("#result-title")).toContainText("風險");
  await expect(page.locator("#links")).toContainText("GoPlus");
  await expect(page.locator("#result-mode")).toContainText("AI 分析");
  await page.screenshot({
    path: "../aidlc/spaces/default/intents/261206-chainguard-mvp/verification/public-desktop.png",
    fullPage: true,
  });
  const cookies = await page.context().cookies();
  const cookie = cookies.find((c) => c.name === "__Secure-cg_session");
  expect(cookie.httpOnly).toBe(true);
  expect(cookie.secure).toBe(true);
  expect(cookie.sameSite).toBe("Strict");
  expect(cookie.path).toBe("/chainguard/");
  await page
    .getByRole("button", { name: "我需要情緒支持", exact: true })
    .click();
  await page
    .locator("#chat-input")
    .fill("我好像被騙了，現在很害怕，也很自責，不知道要怎麼跟家人說。");
  await page.locator("#send").click();
  await expect(page.locator("#messages .message.assistant")).toHaveCount(2, {
    timeout: 90000,
  });
  await expect(
    page.locator("#messages .message.assistant").last(),
  ).toContainText("AI");
  await page
    .getByRole("button", { name: "我想了解法律求助", exact: true })
    .click();
  await page
    .locator("#chat-input")
    .fill("我在台灣，想知道報案要準備什麼證據。");
  await page.locator("#send").click();
  await expect(page.locator("#messages .message.assistant")).toHaveCount(3);
  await expect(
    page.locator("#messages .message.assistant").last(),
  ).toContainText("已核對的法律求助資訊");
  await expect(
    page.locator("#messages .message.assistant").last(),
  ).toContainText("保存");
  const stranger = await browser.newContext();
  const other = await stranger.newPage();
  await other.goto("https://panoviz.xyz/chainguard/");
  await expect(other.locator("#check-button")).toBeEnabled();
  await expect(other.locator("#result")).toBeHidden();
  await stranger.close();
  await page.locator("#clear").click();
  await expect(page.locator("#result")).toBeHidden();
  await expect(page.locator("#messages")).toContainText("已清除");
  expect(errors).toEqual([]);
});

test("手機頁面、鍵盤可操作與無水平溢出", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("./");
  await expect(page.locator("#check-button")).toBeEnabled();
  await page.locator("#example").click();
  await expect(page.locator("#post")).toHaveValue(/純屬虛構/);
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth > innerWidth,
    ),
  ).toBe(false);
  await page.screenshot({
    path: "../aidlc/spaces/default/intents/261206-chainguard-mvp/verification/public-mobile.png",
    fullPage: true,
  });
});
