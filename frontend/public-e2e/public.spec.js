import { test, expect } from "@playwright/test";

test("清除後即使新會話受限，也不留舊內容在畫面", async ({ page }) => {
  let creates = 0;
  await page.route("**/chainguard/api/session", async (route) => {
    const method = route.request().method();
    if (method === "GET")
      return route.fulfill({
        json: {
          analysis: {
            level: "unknown",
            title: "測試私密內容",
            summary: "測試私密摘要",
            mode: "rules_fallback",
            signals: [],
            links: [],
            addresses: [],
            data_gaps: [],
            content_status: "pasted_text",
          },
          messages: [],
        },
      });
    if (method === "POST" && ++creates > 1)
      return route.fulfill({ status: 429, json: { detail: "rate limit" } });
    return route.fulfill({ json: { ready: true } });
  });
  await page.goto("./");
  await expect(page.locator("#result")).toBeVisible();
  await page.locator("#clear").click();
  await page.locator("#clear-yes").click();
  await expect(page.locator("#result")).toBeHidden();
  await expect(page.locator("#notice")).toContainText("內容已清除");
  await expect(page.locator("#messages")).toContainText("已清除");
});

test("代理限流時顯示可理解的訊息", async ({ page }) => {
  await page.route("**/chainguard/api/chat", (route) =>
    route.fulfill({
      status: 429,
      contentType: "text/html",
      body: "<html>Too many requests</html>",
    }),
  );
  await page.goto("./");
  await expect(page.locator("#send")).toBeEnabled();
  await page.locator("#chat-input").fill("我很擔心");
  await page.locator("#send").click();
  await expect(page.locator("#chat-status")).toContainText("使用較頻繁");
  await expect(page.locator("#chat-status")).not.toContainText("Unexpected");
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
  if (!(await page.locator("#analysis-details").getAttribute("open"))) await page.locator("#analysis-details > summary").click();
  await expect(page.locator("#links")).toContainText("GoPlus");
  await expect(page.locator("#result-mode")).toContainText("AI 分析");
  await page.locator(".workspace").screenshot({
    path: "../aidlc/spaces/default/intents/261206-chainguard-mvp/verification/public-desktop.png",
  });
  const cookies = await page.context().cookies();
  const cookie = cookies.find((c) => c.name === "__Secure-cg_session");
  expect(cookie.httpOnly).toBe(true);
  expect(cookie.secure).toBe(true);
  expect(cookie.sameSite).toBe("Strict");
  expect(cookie.path).toBe("/chainguard/");
  await page
    .getByRole("button", { name: "想說說話", exact: true })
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
    .getByRole("button", { name: "報案與法律", exact: true })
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
  ).toContainText(/對話|訊息/);
  await expect(
    page.locator("#messages .message.assistant").last(),
  ).toContainText(/交易|付款/);
  await expect(
    page.locator("#messages .message.assistant").last(),
  ).toContainText(/報案|警方/);
  const stranger = await browser.newContext();
  const other = await stranger.newPage();
  await other.goto("https://panoviz.xyz/chainguard/");
  await expect(other.locator("#check-button")).toBeEnabled();
  await expect(other.locator("#result")).toBeHidden();
  await stranger.close();
  await page.locator("#clear").click();
  await page.locator("#clear-yes").click();
  await expect(page.locator("#result")).toBeHidden();
  await expect(page.locator("#messages")).toContainText("已清除");
  expect(errors).toEqual([]);
});

test("手機頁面、鍵盤可操作與無水平溢出", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("./");
  await expect(page.locator("#check-button")).toBeEnabled();
  await page.locator("#example").selectOption("fraud_domain");
  await expect(page.locator("#post")).toHaveValue(/tickmilleas\[\.\]com/);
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

test("案件連結帶入原文與開場，清除後不再自動匯入", async ({ page }) => {
  const original = "出金前先繳費 0x9c86f79d79dc6ef4f7b9ac6c28a836a7474cf0b0";
  let imports = 0;
  await page.route("**/chainguard/api/session", (route) =>
    route.fulfill({
      json:
        route.request().method() === "GET"
          ? { analysis: null, messages: [] }
          : { ready: true },
    }),
  );
  await page.route("**/chainguard/api/continue", (route) => {
    imports++;
    expect(route.request().postDataJSON()).toEqual({ case_id: "a".repeat(43) });
    return route.fulfill({
      json: {
        original_text: original,
        created_at: 1796568634,
        expires_at: 1797173434,
        analysis: {
          level: "high",
          title: "有明顯風險訊號",
          summary: "出金前要求繳費",
          signals: [],
          links: [],
          addresses: [
            { address: original.split(" ")[1], status: "unavailable" },
          ],
          data_gaps: [],
          pending_checks: ["確認實際轉帳所在的鏈", "補查地址情報"],
          content_status: "pasted_text",
          mode: "llm",
          model: "test",
          analyzed_text: original,
        },
        messages: [
          {
            role: "assistant",
            mode: "scripted",
            content:
              "接續剛才的查核，我們先確認 0x9c86…f0b0 所在的鏈與相關情報。",
          },
        ],
      },
    });
  });
  await page.goto("./#case=" + "a".repeat(43));
  await expect(page.locator("#post")).toHaveValue(original);
  await expect(page.locator("#continuation-note")).toBeVisible();
  await expect(page.locator("#messages")).toContainText("接續剛才的查核");
  await page.locator("#analysis-details > summary").click();
  await expect(page.locator("#pending-checks")).toContainText(
    "確認實際轉帳所在的鏈",
  );
  await expect(page.locator("#result")).toBeVisible();
  expect(page.url()).not.toContain("0x9c86");
  await page.locator("#clear").click();
  await page.locator("#clear-yes").click();
  await expect(page.locator("#continuation-note")).toBeHidden();
  expect(page.url()).not.toContain("case=");
  expect(imports).toBe(1);
});

test("失效案件顯示明確提示，仍可開始新查核", async ({ page }) => {
  await page.route("**/chainguard/api/continue", (route) =>
    route.fulfill({
      status: 404,
      json: { detail: "這次查核連結已過期或不存在，請重新貼上原文開始查核。" },
    }),
  );
  await page.goto("./#case=" + "b".repeat(43));
  await expect(page.locator("#notice")).toContainText("已過期或不存在");
  await expect(page.locator("#check-button")).toBeEnabled();
});

test("延續 Threads 公開追問並清楚區分網站私人訊息", async ({ page }) => {
  await page.route("**/chainguard/api/session", (route) =>
    route.fulfill({
      json:
        route.request().method() === "GET"
          ? { analysis: null, messages: [] }
          : { ready: true },
    }),
  );
  await page.route("**/chainguard/api/continue", (route) =>
    route.fulfill({
      json: {
        original_text: "公開原文測試",
        created_at: 1796568634,
        expires_at: 1797173434,
        analysis: {
          level: "high",
          title: "有風險",
          summary: "先保存證據",
          mode: "llm",
          model: "test",
          signals: [],
          links: [],
          addresses: [],
          data_gaps: [],
          pending_checks: [],
          content_status: "pasted_text",
        },
        messages: [
          {
            role: "assistant",
            mode: "scripted",
            content: "已接續 Threads 上這段公開對話。",
          },
          { role: "user", source: "threads", content: "我可以告他嗎？" },
          {
            role: "assistant",
            source: "threads",
            mode: "grounded_information",
            content: "能否提告需依所在地與具體事實確認。",
          },
        ],
      },
    }),
  );
  await page.goto("./#case=" + "c".repeat(43));
  await expect(page.locator("#messages")).toContainText("我可以告他嗎？");
  await expect(page.locator("#messages")).toContainText("能否提告");
  await expect(page.locator("#messages")).toContainText("Threads 上的提問");
  await expect(page.locator("#messages")).toContainText("Threads 公開回覆");
  await expect(page.locator("#continuation-note")).toContainText(
    /私人(?:聊天|對話)不會(?:被)?分享/,
  );
});

test("多種地址、事實查核證據與最後總結分開呈現", async ({ page }) => {
  await page.route("**/chainguard/api/session", (route) =>
    route.fulfill({
      json:
        route.request().method() === "GET"
          ? {
              analysis: {
                level: "high",
                title: "風險待查",
                summary: "文字風險初篩",
                mode: "llm",
                model: "test",
                signals: [],
                links: [],
                addresses: [
                  {
                    address: "TJRabPrwbZy45sbavfcjinPJC18kjpRTv8",
                    kind: "tron",
                    format_label: "TRON Base58Check",
                    status: "unsupported",
                    provider: "格式辨識",
                    notice: "此鏈風險查詢尚未支援",
                  },
                ],
                data_gaps: ["部分地址尚未查核"],
                content_status: "pasted_text",
                final_summary:
                  "辨識 1 個地址，情報查核未完成。事實查核：證據反駁（服務判斷）。",
                fact_check: {
                  status: "completed",
                  verdict: "refuted",
                  reported_verdict: "refuted",
                  evidence_available: true,
                  factuality: 0.1,
                  confidence: 0.9,
                  feedback: "有可引用證據，仍需核對脈絡。",
                  sources: [
                    {
                      url: "https://cofacts.tw/article/example",
                      type: "cofacts_human",
                    },
                  ],
                },
              },
              messages: [],
            }
          : { ready: true },
    }),
  );
  await page.goto("./");
  await page.locator("#analysis-details > summary").click();
  await expect(page.locator("#links")).toContainText("TJRabPr");
  await expect(page.locator("#links")).toContainText("尚未支援");
  await expect(page.locator("#fact-section")).toContainText("證據反駁");
  await expect(page.locator("#fact-sources a")).toHaveAttribute(
    "href",
    "https://cofacts.tw/article/example",
  );
  await expect(page.locator("#fact-scores")).toContainText("不是真實機率");
  await expect(page.locator("#final-summary")).toContainText("辨識 1 個地址");
});
