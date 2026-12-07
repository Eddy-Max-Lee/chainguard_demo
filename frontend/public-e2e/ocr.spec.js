import { test, expect } from "@playwright/test";
const site = process.env.UX_BASE_URL || "http://127.0.0.1:8779/";
const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jWZkAAAAASUVORK5CYII=", "base64");
const image = { name: "post.png", mimeType: "image/png", buffer: png };
async function open(page, result = { status: "completed", text: "保證獲利，先繳稅才能出金", engine: "Tesseract" }) {
  const calls = { ocr: 0, analyze: 0 };
  await page.route("**/api/session", r => r.fulfill({ json: r.request().method() === "GET" ? { messages: [] } : { ready: true } }));
  await page.route("**/api/ocr", r => {
    calls.ocr++;
    expect(r.request().postDataJSON()).toMatchObject({ consent: true, image: expect.stringMatching(/^data:image\/png;base64,/) });
    return r.fulfill({ json: result });
  });
  await page.route("**/api/analyze", r => { calls.analyze++; return r.fulfill({ json: {} }); });
  await page.goto(site);
  await expect(page.locator("#check-button")).toBeEnabled();
  return calls;
}
test("file preview stays local and recognition requires consent", async ({ page }) => {
  const calls = await open(page);
  await page.locator("#image-input").setInputFiles(image);
  await expect(page.locator("#image-preview")).toBeVisible();
  await page.locator("#image-ocr-button").click();
  await expect(page.locator("#ocr-error")).toContainText("同意");
  expect(calls).toEqual({ ocr: 0, analyze: 0 });
});
test("recognition appends editable labeled text without analyzing", async ({ page }) => {
  const calls = await open(page);
  await page.locator("#post").fill("原本手動輸入的內容");
  await page.locator("#image-input").setInputFiles(image);
  await page.locator("#consent").check();
  await page.locator("#image-ocr-button").click();
  await expect(page.locator("#post")).toHaveValue("原本手動輸入的內容\n\n【圖片 OCR 辨識文字，請核對】\n保證獲利，先繳稅才能出金");
  await expect(page.locator("#image-ocr-status")).toContainText("請核對文字與地址，再送出查核");
  await page.locator("#post").fill("已核對並修正地址的文字");
  expect(calls).toEqual({ ocr: 1, analyze: 0 });
});
for (const status of ["empty", "unavailable"]) test(`${status} does not imply safety`, async ({ page }) => {
  const calls = await open(page, { status, text: "", engine: "Tesseract" });
  await page.locator("#image-input").setInputFiles(image);
  await page.locator("#consent").check();
  await page.locator("#image-ocr-button").click();
  await expect(page.locator("#ocr-error")).toContainText("不代表安全");
  await expect(page.locator("#post")).toHaveValue("");
  expect(calls.analyze).toBe(0);
});
test("oversized upload is rejected without network calls", async ({ page }) => {
  const calls = await open(page);
  await page.locator("#image-input").setInputFiles({ ...image, buffer: Buffer.alloc(4 * 1024 * 1024 + 1) });
  await expect(page.locator("#ocr-error")).toContainText("4 MiB");
  await expect(page.locator("#image-preview")).toBeHidden();
  expect(calls.ocr).toBe(0);
});
test("overflow keeps all recognized text available for manual copy", async ({ page }) => {
  await open(page, { status: "completed", text: "辨識結果".repeat(2000), engine: "Tesseract" });
  await page.locator("#post").fill("保留原文");
  await page.locator("#image-input").setInputFiles(image);
  await page.locator("#consent").check();
  await page.locator("#image-ocr-button").click();
  await expect(page.locator("#ocr-error")).toContainText("8,000");
  await expect(page.locator("#post")).toHaveValue("保留原文");
  await expect(page.locator("#image-ocr-text")).toHaveValue("辨識結果".repeat(2000));
});
test("remove and clear erase image data and recognized text", async ({ page }) => {
  await open(page);
  await page.locator("#image-input").setInputFiles(image);
  await page.locator("#image-remove").click();
  await expect(page.locator("#image-preview")).not.toHaveAttribute("src");
  await page.locator("#image-input").setInputFiles(image);
  await page.locator("#consent").check();
  await page.locator("#image-ocr-button").click();
  await expect(page.locator("#image-ocr-status")).toContainText("請核對");
  await page.locator("#clear").click();
  await page.locator("#clear-yes").click();
  await expect(page.locator("#post")).toHaveValue("");
  await expect(page.locator("#image-preview")).not.toHaveAttribute("src");
  await expect(page.locator("#image-ocr-text")).toHaveValue("");
  await expect(page.locator("#image-input")).toHaveValue("");
});
test("clipboard image supports mobile without horizontal overflow", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 900 });
  const calls = await open(page);
  await page.locator("#post").evaluate((element, base64) => {
    const bytes = Uint8Array.from(atob(base64), c => c.charCodeAt(0));
    const clipboard = new DataTransfer();
    clipboard.items.add(new File([bytes], "clipboard.png", { type: "image/png" }));
    element.dispatchEvent(new ClipboardEvent("paste", { clipboardData: clipboard, bubbles: true, cancelable: true }));
  }, png.toString("base64"));
  await expect(page.locator("#image-preview")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect(calls).toEqual({ ocr: 0, analyze: 0 });
});
test("progress locks actions and network errors stay by OCR controls", async ({ page }) => {
  const calls = await open(page);
  let finish;
  const gate = new Promise(resolve => { finish = resolve; });
  await page.route("**/api/ocr", async r => {
    await gate;
    return r.fulfill({ status: 503, json: { detail: "辨識服務暫時無法使用，請手動輸入。" } });
  });
  await page.locator("#image-input").setInputFiles(image);
  await page.locator("#consent").check();
  await page.locator("#image-ocr-button").click();
  await expect(page.locator("#image-ocr-status")).toContainText("正在辨識");
  await expect(page.locator("#check-button")).toBeDisabled();
  await expect(page.locator("#image-remove")).toBeDisabled();
  await expect(page.locator("#image-ocr-button")).toBeDisabled();
  finish();
  await expect(page.locator("#ocr-error")).toContainText("請手動輸入");
  await expect(page.locator("#notice")).toBeHidden();
  await expect(page.locator("#image-ocr-button")).toBeEnabled();
  expect(calls.analyze).toBe(0);
});
test("Threads image OCR scope and partial coverage remain explicit", async ({ page }) => {
  await open(page);
  await page.route("**/api/session", r => r.fulfill({ json: r.request().method() === "GET" ? {
    messages: [],
    analysis: { level: "unknown", title: "仍需查證", summary: "辨識結果有限", signals: [],
      content_status: "text_and_image_ocr", ocr: { status: "partial", total: 3, attempted: 2, completed: 1, engine: "Tesseract" } },
  } : { ready: true } }));
  await page.reload();
  await expect(page.locator("#content-note")).toContainText("貼文文字與圖片 OCR");
  await page.locator("#analysis-details summary").click();
  await expect(page.locator("#image-ocr-provenance")).toContainText("共 3 張圖片，已嘗試 2 張、成功辨識 1 張");
  await expect(page.locator("#image-ocr-provenance")).toContainText("未取得文字");
  await expect(page.locator("#image-ocr-provenance")).toContainText("不代表已查證圖片真偽");
});
