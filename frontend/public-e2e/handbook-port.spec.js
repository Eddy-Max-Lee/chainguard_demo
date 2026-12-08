import { test, expect } from "@playwright/test";
const site = process.env.UX_BASE_URL || "http://127.0.0.1:8779/";
const basic = {
  level: "high",
  title: "暫停查證",
  summary: "有風險訊號",
  mode: "cached_intelligence",
  analyzed_text: "要求先繳稅才能出金",
  scam_stages: [{ id: "locked", quote: "要求先繳稅才能出金" }],
  signals: [],
  links: [],
  addresses: [
    {
      address: "wallet-test",
      format_label: "格式測試",
      provider: "GoPlus",
      retrieved_at: 1796568634,
    },
  ],
  fact_check: { status: "completed", feedback: "查核回饋", sources: [] },
  final_summary: "綜合總結",
  cache: { hit: true, checked_at: 1796568634 },
  accounts: [{ type: "social", value: "@example" }],
  case_id: "private-ticket",
};
async function open(page, data = basic) {
  // Evidence behavior tests should not wait on external font network requests.
  await page.route('https://fonts.googleapis.com/**', r => r.fulfill({contentType:'text/css', body:''}));
  await page.route('https://fonts.gstatic.com/**', r => r.abort());
  await page.route("**/api/session", (r) =>
    r.fulfill({
      json:
        r.request().method() === "GET"
          ? { analysis: data, messages: [] }
          : { ready: true },
    }),
  );
  await page.goto(site);
  await expect(page.locator("#check-button")).toBeEnabled();
}
test("context names, linked search evidence and report preserve literal text", async ({
  page,
}) => {
  const hostile = '<img src=x onerror="window.injected=1">';
  await open(page, {
    ...basic,
    named_entities: [
      {
        id: "e1",
        type: "exchange",
        mention: "星河交易所",
        canonical_name: "候選名稱",
        quote: "原文稱星河交易所可出金",
        context_role: "原文稱為交易所",
      },
    ],
    search_check: {
      status: "completed",
      provider: "Tavily",
      checked_at: "2026-12-07T12:00:00+00:00",
      notice: "僅依搜尋摘要，身分尚未確認。",
      queries: [
        { entity_id: "e1", query: "星河交易所 交易所 官方 公告", status: "ok" },
      ],
      findings: [{ entity_id: "e1", summary: hostile, source_ids: ["s1"] }],
      sources: [
        {
          id: "s1",
          title: "搜尋來源",
          url: "https://example.com/evidence",
          content: "來源摘要",
        },
      ],
    },
  });
  await expect(page.locator("#analysis-details")).not.toHaveAttribute("open", "");
  await expect(page.locator("#names-section")).toBeVisible();
  await expect(page.locator("#search-findings")).toBeVisible();
  await expect(page.locator("#named-entities")).toContainText("星河交易所");
  await expect(page.locator("#named-entities")).toContainText("候選名稱");
  await expect(page.locator("#search-findings")).toContainText(hostile);
  await expect(page.locator("#search-findings img")).toHaveCount(0);
  await page.locator("#search-source-details summary").click();
  await expect(page.locator("#search-sources a")).toHaveAttribute(
    "href",
    "https://example.com/evidence",
  );
  const text = await page.evaluate(() => buildReport().text);
  expect(text).toContain("星河交易所");
  expect(text).toContain("https://example.com/evidence");
  expect(text).toContain("2026-12-07T12:00:00+00:00");
  await page.setViewportSize({ width: 375, height: 900 });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
});
test('author notice is visible with source attribution and original statement', async ({page})=>{
  await open(page,{...basic,repost_check:{status:'author_notice',source_author:'@andregodoy251',claimed_author:'@megstock2023',author_source:'post_url',
    notice:'原作者已公開點名此帳號；引用原作者聲明，非警方認定。',
    evidence:[{url:'https://www.threads.com/@megstock2023/post/Dgo57I4GFiv',quote:'目前發現的假帳號：@andregodoy251',checked_at:'2026-12-07'}]}});
  await expect(page.locator('#repost-section')).toBeVisible();
  await expect(page.locator('#repost-accounts')).toContainText('@andregodoy251');
  await expect(page.locator('#repost-status')).toContainText('原作者');
  await expect(page.locator('#repost-evidence a')).toHaveAttribute('href','https://www.threads.com/@megstock2023/post/Dgo57I4GFiv');
  expect(await page.evaluate(()=>buildReport().text)).toContain('Dgo57I4GFiv');
});
test('structured accounts and retrieval conclusions show roles and literal evidence',async({page})=>{
  await open(page,{...basic,account_entities:[
    {id:'a1',handle:'test_writer',platform:'threads',display_name:'',role:'source_author',quote:'@test_writer',origin:'source_url'},
    {id:'a2',handle:'quoted_creator',platform:'unknown',display_name:'',role:'quoted_author',quote:'quoted_creator',origin:'text_candidate'}],
    account_check:{status:'completed',notice:'依實際帳號檢索，未命中不代表安全。',queries:[{query:'"test_writer" 冒用 詐騙'}],
      assessments:[{account_id:'a1',verdict:'impersonation_reported',summary:'原作者公開提出冒用指稱。',evidence:[{source_id:'s1',quote:'@test_writer 冒用本人身分'}]}],
      sources:[{id:'s1',title:'作者聲明',url:'https://example.com/statement',content:'@test_writer 冒用本人身分'}]}});
  await expect(page.locator('#account-research-section')).toBeVisible();
  await expect(page.locator('#account-entities')).toContainText('@test_writer');
  await expect(page.locator('#account-entities')).toContainText('被引用／原作者');
  await expect(page.locator('#account-assessments')).toContainText('來源有冒用指稱');
  await expect(page.locator('#account-assessments')).toContainText('@test_writer 冒用本人身分');
  expect(await page.evaluate(()=>buildReport().text)).toContain('https://example.com/statement');
});
for (const width of [1280, 375])
  test.describe(`handbook ${width}`, () => {
    test.use({ viewport: { width, height: 900 } });
    test("keeps exact handbook art and collapses complete evidence", async ({
      page,
    }) => {
      await open(page);
      await expect(page.locator(".hero-art")).toHaveAttribute(
        "src",
        "./assets/hero.svg",
      );
      const details = page.locator("#analysis-details");
      await expect(details).not.toHaveAttribute("open", "");
      await details.locator("summary").click();
      await expect(page.locator("#fact-feedback")).toHaveText("查核回饋");
      await expect(page.locator("#final-summary")).toHaveText("綜合總結");
      await expect(page.locator("#cache-notice")).toContainText("重用");
      await expect(page.locator("#links")).toContainText("格式測試");
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBe(true);
    });
    test("lookup reports true source status and appeal ticket", async ({
      page,
    }) => {
      await open(page);
      await page.route("**/api/lookup", (r) =>
        r.fulfill({
          json: {
            type: "social",
            value: "@example",
            official: [],
            official_status: "not_connected",
            reports: { count: 3, status: "published" },
            chain_risk: {
              score: null,
              status: "unsupported",
              provider: "GoPlus",
              reasons: [],
            },
          },
        }),
      );
      await page.locator("#lookup-input").fill("@example");
      await page.locator("#lookup-kind").selectOption("social");
      await page.locator("#lookup-button").click();
      await expect(page.locator("#lookup-result")).toContainText(
        "3 則有效回報",
      );
      await expect(page.locator("#lookup-sources")).toContainText("尚未串接");
      await expect(page.locator("#chain-block")).not.toContainText("/100");
      await page.locator(".appeal summary").click();
      await page.locator("#appeal-text").fill("這是我的帳號，請重新查證。");
      await page.locator("#appeal-contact").fill("test@example.com");
      await page.route("**/api/appeal", (r) =>
        r.fulfill({
          json: { ok: true, ticket: "appeal-123", status: "pending" },
        }),
      );
      await page.locator("#appeal-form button").click();
      await expect(page.locator("#appeal-done")).toContainText("appeal-123");
      await expect(page.locator("#appeal-done")).not.toContainText(
        "Email 回覆",
      );
      await page.route("**/api/appeal/status", (r) =>
        r.fulfill({
          json: {
            ticket: "appeal-123",
            status: "pending",
            created_at: 1796568634,
          },
        }),
      );
      await page.locator("#appeal-status-button").click();
      await expect(page.locator("#appeal-status-result")).toContainText(
        "等待人工復核",
      );
    });
    test("report sends only server accounts and clear erases local lookup inputs", async ({
      page,
    }) => {
      await open(page);
      await page.locator("#flag-consent").check();
      await page.route("**/api/report", async (r) => {
        expect(r.request().postDataJSON()).toEqual({
          accounts: [{ type: "social", value: "@example" }],
          case_id: "private-ticket",
          level: "high",
        });
        await r.fulfill({
          json: { ok: true, added: 1, notice: "已收到回報，未經官方查證。" },
        });
      });
      await page.locator("#flag-button").click();
      await expect(page.locator("#flag-done")).toContainText("已收到回報");
      await page.locator("#lookup-input").fill("私人查詢");
      await page.locator("#clear").click();
      await page.locator("#clear-yes").click();
      await expect(page.locator("#lookup-input")).toHaveValue("");
      await expect(page.locator("#messages")).toContainText("七天");
    });
  });

test("strict evidence, immutable report, Threads labels and preserved chat error", async ({
  page,
}) => {
  await page.route("**/api/session", (r) =>
    r.fulfill({
      json:
        r.request().method() === "GET"
          ? {
              analysis: {
                ...basic,
                level: "medium",
                analyzed_text:
                  "我今天要提領自己的存款。早安，今天晚餐想吃什麼？",
                scam_stages: [{ id: "locked", quote: "原文不存在的假證據" }],
              },
              messages: [
                { role: "user", content: "公開問題", source: "threads" },
                { role: "assistant", content: "公開回答", source: "threads" },
              ],
            }
          : { ready: true },
    }),
  );
  await page.goto(site);
  await expect(page.locator("#check-button")).toBeEnabled();
  await expect(page.locator("#stage-section")).toBeHidden();
  await expect(page.locator("#urgent")).toBeHidden();
  await expect(page.locator("#messages")).toContainText("Threads 上的提問");
  await expect(page.locator("#messages")).toContainText("Threads 公開回覆");
  await page.locator("#post").fill("尚未送出的草稿內容");
  const downloaded = page.waitForEvent("download");
  await page.locator(".report-button").click();
  const report = await downloaded;
  const stream = await report.createReadStream();
  let text = "";
  for await (const chunk of stream) text += chunk.toString();
  expect(text).toContain("我今天要提領自己的存款");
  expect(text).not.toContain("尚未送出的草稿內容");
  await page.route("**/api/chat", (r) => r.abort());
  await page.locator("#chat-input").fill("我需要幫忙");
  await page.locator("#send").click();
  await expect(page.locator("#chat-status")).toContainText("連線");
  await expect(page.locator("#send")).toBeEnabled();
  await expect(page.locator("#chat-status")).toContainText("連線");
});
test("URL lookup preserves cached provider flags, query time and scope", async ({
  page,
}) => {
  await open(page);
  await page.route("**/api/lookup", (r) =>
    r.fulfill({
      json: {
        type: "url",
        value: "https://example.com",
        official: [],
        official_status: "not_connected",
        reports: { count: 0, status: "not_reported" },
        url_risk: {
          status: "ok",
          flags: ["phishing"],
          provider: "GoPlus",
          cache: { hit: true, checked_at: 1796568634 },
        },
      },
    }),
  );
  await page.locator("#lookup-input").fill("https://example.com");
  await page.locator("#lookup-button").click();
  await expect(page.locator("#chain-block")).toContainText("phishing");
  await expect(page.locator("#chain-block")).toContainText("GoPlus");
  await expect(page.locator("#chain-block")).toContainText("歷史情報");
  await expect(page.locator("#chain-block")).toContainText("查詢時間");
});

test("flagged wallet is never labeled unflagged and blank Email appeal is allowed", async ({page}) => {
  await open(page);
  await page.route("**/api/lookup", route => route.fulfill({json:{type:"wallet", value:"0x"+"1".repeat(40), official:[], official_status:"not_connected", reports:{count:0,status:"not_reported"}, chain_risk:{status:"ok",level:"high",score:null,flags:["phishing_activities"],reasons:["phishing_activities"],provider:"GoPlus",scope:"BNB Chain（chain_id=56）"}}}));
  await page.locator("#lookup-input").fill("0x"+"1".repeat(40));
  await page.locator("#lookup-button").click();
  await expect(page.locator("#chain-level")).toContainText("命中供應商風險標籤");
  await expect(page.locator("#chain-level")).not.toContainText("未命中");
  await page.locator(".appeal summary").click();
  await page.locator("#appeal-text").fill("請核對地址與原文來源。");
  await page.route("**/api/appeal", route => {
    expect(route.request().postDataJSON().contact).toBe("");
    return route.fulfill({json:{ok:true,ticket:"private-appeal-ticket",status:"pending"}});
  });
  await page.locator("#appeal-button").click();
  await expect(page.locator("#appeal-done")).toContainText("private-appeal-ticket");
});
