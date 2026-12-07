import { test, expect } from "@playwright/test";
test("local operator reviews appeals with a reason", async ({page}) => {
  let reviewed = false;
  await page.route("**/api/health", r => r.fulfill({json:{sandbox:true}}));
  await page.route("**/api/cases", r => r.fulfill({json:[]}));
  await page.route("**/api/community/items", r => r.fulfill({json:{reports:[],appeals:[{id:"demo-appeal",entity:{type:"line",value:"demo_teacher"},status:reviewed?"accepted":"pending",created_at:"2026-12-07T00:00:00Z",text:"請核對原始帳號",contact:"",note:reviewed?"已核對來源證據":""}]}}));
  await page.route("**/api/community/review", r => {
    expect(r.request().postDataJSON()).toEqual({kind:"appeal",id:"demo-appeal",decision:"accepted",note:"已核對來源證據"});
    reviewed = true;
    return r.fulfill({json:{ok:true}});
  });
  await page.goto("/");
  await page.getByRole("button", {name:"回報與申訴",exact:true}).first().click();
  await expect(page.locator(".moderation-item")).toContainText("待審核");
  await page.getByRole("button", {name:"申訴成立／暫停公開",exact:true}).click();
  await expect(page.getByRole("alert")).toContainText("至少四字");
  await page.getByRole("textbox", {name:"審核依據 demo-appeal"}).fill("已核對來源證據");
  await page.getByRole("button", {name:"申訴成立／暫停公開",exact:true}).click();
  await expect(page.locator(".moderation-item")).toContainText("申訴成立");
  expect(reviewed).toBe(true);
});
