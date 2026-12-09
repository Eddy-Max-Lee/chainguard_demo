import { test, expect } from '@playwright/test';
import fs from 'node:fs/promises';

const site = process.env.UX_BASE_URL || 'http://127.0.0.1:8779/';
const txid = '0x' + 'ab'.repeat(32);
const analysis = {
  level: 'high',
  title: '有明顯風險訊號',
  summary: '請先停止付款並保留證據。',
  mode: 'rules_fallback',
  content_status: 'pasted_text',
  analyzed_text: '虛構測試：出金前要求先繳稅。',
  signals: [],
  links: [],
  addresses: [],
  data_gaps: [],
};
const transaction = {
  chain: 'BNB Chain',
  txid,
  from_address: '0x' + '11'.repeat(20),
  to_address: '0x' + '22'.repeat(20),
  native_value_bnb: '0.5955',
  execution_status: 'success',
  interaction_kind: 'native_transfer',
  block_number: 16,
  block_time: '2026-12-08T00:00:00Z',
  checked_at: '2026-12-08T00:00:00Z',
  bscscan_url: `https://bscscan.com/tx/${txid}`,
};

// Keep these state/layout regressions independent of the external font network.
test.beforeEach(async ({ page }) => {
  await page.route('https://fonts.googleapis.com/**', route =>
    route.fulfill({ contentType: 'text/css', body: '' }),
  );
});

async function open(page, failNewSession = false) {
  let sessions = 0;
  await page.route('**/api/session', route => {
    const method = route.request().method();
    if (method === 'POST' && ++sessions > 1 && failNewSession) {
      return route.fulfill({ status: 429, json: { detail: '暫時無法建立會話' } });
    }
    return route.fulfill({ json: method === 'GET' ? { analysis: null, messages: [] } : { ready: true } });
  });
  await page.route('**/api/analyze', route => route.fulfill({ json: analysis }));
  await page.route('**/api/tx/lookup', route => route.fulfill({ json: transaction }));
  await page.goto(site);
  await expect(page.locator('#check-button')).toBeEnabled({ timeout: 15000 });
}

async function analyze(page) {
  await page.locator('#post').fill(analysis.analyzed_text);
  await page.locator('#consent').check();
  await page.locator('#check-button').click();
  await expect(page.locator('#result')).toBeVisible();
}

async function lookup(page, failNewSession = false) {
  await open(page, failNewSession);
  await analyze(page);
  await page.locator('#tx-input').fill(txid);
  await page.locator('#tx-button').click();
  await expect(page.locator('#tx-result')).toBeVisible();
  await expect(page.locator('#tx-result')).toContainText(txid);
}

async function imageFile(page, name, width, height, mimeType = 'image/png') {
  const base64 = await page.evaluate(({ width, height, mimeType, transparent }) => {
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext('2d');
    if (!transparent) {
      ctx.fillStyle = '#fff';
      ctx.fillRect(0, 0, width, height);
    }
    ctx.fillStyle = '#254b38';
    for (let y = 30; y < height; y += 100) ctx.fillRect(20, y, width - 40, 5);
    return canvas.toDataURL(mimeType).split(',')[1];
  }, { width, height, mimeType, transparent: name.includes('透明') });
  return { name, mimeType, buffer: Buffer.from(base64, 'base64') };
}

test('開始查核後顯示報案資料，已付款第 4 點連到報案欄位', async ({ page }) => {
  await open(page);
  await expect(page.locator('#tx-form')).toBeHidden();
  await expect(page.locator('#police-report')).toBeHidden();
  await analyze(page);
  await expect(page.locator('#tx-form')).toBeVisible();
  await expect(page.locator('#police-report')).toBeVisible();
  await expect(page.locator('#police-report input').first()).toHaveAttribute('id', 'tx-input');
  await expect(page.getByText('已經轉出加密貨幣？查證交易編號')).toHaveCount(0);
  expect(await page.evaluate(() => Boolean(
    document.querySelector('#flag-section').compareDocumentPosition(document.querySelector('#police-report')) & Node.DOCUMENT_POSITION_FOLLOWING,
  ))).toBe(true);
  await page.locator('#tx-input').fill(txid);
  await page.locator('#tx-button').click();
  await expect(page.locator('#tx-result')).toContainText(txid);
  await expect(page.locator('#police-auto')).toHaveCount(0);
  await expect(page.locator('#tx-result')).toContainText('0.5955 BNB');
  await expect(page.locator('#police-payment')).toHaveValue(/0\.5955 BNB/);
  await expect(page.locator('#police-recipient')).toHaveValue(transaction.to_address);
  await expect(page.locator('#police-reference')).toHaveValue(txid);
  await expect(page.locator('#police-when')).not.toHaveValue('');
  await expect(page.locator('#tab-unpaid')).toHaveAttribute('aria-selected', 'true');
  await page.locator('#tab-paid').click();
  await expect(page.locator('#steps-paid a[href="#tx-lookup"]')).toHaveCount(0);
  await page.locator('#steps-paid a[href="#police-report"]').click();
  await expect(page).toHaveURL(/#police-report$/);
  await page.locator('#tab-unpaid').click();
  await expect(page.locator('#tx-form')).toBeVisible();
  await page.locator('#urgent-paid').click();
  await expect(page.locator('#tab-paid')).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('#tx-form')).toBeVisible();
});

test('更換 TxID 時清除先前自動帶入的鏈上資料', async ({ page }) => {
  await lookup(page);
  await page.locator('#tx-input').fill('0x' + 'cd'.repeat(32));
  await expect(page.locator('#tx-result')).toBeHidden();
  await expect(page.locator('#police-payment')).toHaveValue('');
  await expect(page.locator('#police-recipient')).toHaveValue('');
  await expect(page.locator('#police-reference')).toHaveValue('');
  await expect(page.locator('#police-when')).toHaveValue('');
});

test('範例 TxID 一鍵填入，並清除先前交易資料', async ({ page }) => {
  await lookup(page);
  await page.locator('#tx-example').click();
  await expect(page.locator('#tx-input')).toHaveValue('0x0cdafbade31be8d0ad1532fed6cfcf72533f68d462969881f9788ef74c3ace35');
  await expect(page.locator('#tx-result')).toBeHidden();
  await expect(page.locator('#police-payment')).toHaveValue('');
});

test('完成查核後只輸入 TxID 就能下載帶入鏈上資料的 PDF', async ({ page }) => {
  await lookup(page);
  await page.evaluate(() => {
    const render = window.createReportPdf;
    window.createReportPdf = text => {
      window.__reportText = text;
      return render(text);
    };
  });
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.locator('#police-report [data-download]').click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/\.pdf$/);
  const report = await page.evaluate(() => window.__reportText);
  expect(report).toContain(txid);
  expect(report).toContain('0.5955 BNB');
  expect(report).toContain(transaction.to_address);
  expect(report).toContain('鏈上自動帶入，待本人核對');
  expect(report).toContain('報案人姓名：未填寫，請本人補充');
});

test('一般、長、橫向與透明圖片都可附入 PDF，長圖分頁不變形', async ({ page }) => {
  await open(page);
  await analyze(page);
  const files = [
    await imageFile(page, '對話.png', 900, 1400),
    await imageFile(page, '長對話.png', 800, 5200),
    await imageFile(page, '匯款橫圖.png', 1800, 600),
    await imageFile(page, '透明截圖.webp', 600, 700, 'image/webp'),
  ];
  await expect(page.locator('#police-timeline')).toBeVisible();
  await expect(page.locator('#evidence-files')).toBeVisible();
  await page.locator('#evidence-files').setInputFiles(files);
  await expect(page.locator('#evidence-list li')).toHaveCount(4);
  await expect.poll(() => page.locator('#evidence-list img').evaluateAll(images =>
    images.every(image => image.complete && image.naturalWidth > 0),
  )).toBe(true);
  await page.evaluate(() => {
    const render = window.createReportPdf;
    window.createReportPdf = (text, images) => {
      window.__reportText = text;
      window.__reportImageNames = images.map(image => image.name);
      return render(text, images);
    };
  });
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.locator('#police-report [data-download]').click(),
  ]);
  const bytes = await fs.readFile(await download.path());
  expect(bytes.subarray(0, 5).toString()).toBe('%PDF-');
  const match = bytes.toString('latin1').match(/\/Type \/Pages \/Kids \[[^\]]+\] \/Count (\d+)/);
  expect(match).not.toBeNull();
  expect(Number(match[1])).toBeGreaterThanOrEqual(5);
  expect(Number(match[1])).toBeLessThanOrEqual(7);
  expect(await page.evaluate(() => window.__reportImageNames)).toEqual(files.map(file => file.name));
  expect(await page.evaluate(() => window.__reportText)).not.toContain('【原始證據清單】');
  expect(await page.evaluate(() => window.__reportText)).not.toContain('長對話.png');
  await page.getByRole('button', { name: '移除附件 長對話.png' }).click();
  await expect(page.locator('#evidence-list li')).toHaveCount(3);
});

test('拒絕非圖片、損壞圖片、過大檔案，清除時移除附件', async ({ page }) => {
  await open(page);
  await analyze(page);
  await page.locator('#evidence-files').setInputFiles({ name: 'wrong.txt', mimeType: 'text/plain', buffer: Buffer.from('x') });
  await expect(page.locator('#evidence-error')).toContainText('不是支援的圖片');
  await expect(page.locator('#evidence-list li')).toHaveCount(0);
  await page.locator('#evidence-files').setInputFiles({ name: 'broken.png', mimeType: 'image/png', buffer: Buffer.from('not png') });
  await expect(page.locator('#evidence-error')).toContainText('無法讀取');
  await page.locator('#evidence-files').setInputFiles({ name: 'huge.png', mimeType: 'image/png', buffer: Buffer.alloc(4 * 1024 * 1024 + 1) });
  await expect(page.locator('#evidence-error')).toContainText('超過 4 MiB');
  await page.locator('#evidence-files').setInputFiles(await imageFile(page, 'valid.png', 800, 1200));
  await expect(page.locator('#evidence-list li')).toHaveCount(1);
  await page.locator('#clear').click();
  await page.locator('#clear-yes').click();
  await expect(page.locator('#evidence-list li')).toHaveCount(0);
});

test('附件張數與解析度上限，下載後仍可調整附件', async ({ page }) => {
  await open(page);
  await analyze(page);
  const small = await Promise.all(Array.from({ length: 7 }, (_, index) =>
    imageFile(page, `截圖-${index + 1}.png`, 200, 200),
  ));
  await page.locator('#evidence-files').setInputFiles(small);
  await expect(page.locator('#evidence-list li')).toHaveCount(6);
  await expect(page.locator('#evidence-error')).toContainText('最多只能附上 6 張');
  await page.getByRole('button', { name: '移除附件 截圖-1.png' }).click();
  await expect(page.locator('#evidence-list li')).toHaveCount(5);
  await page.locator('#evidence-files').setInputFiles(await imageFile(page, '超高解析度.png', 4000, 4000));
  await expect(page.locator('#evidence-error')).toContainText('解析度過大');
  await expect(page.locator('#evidence-list li')).toHaveCount(5);
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.locator('#police-report [data-download]').click(),
  ]);
  const bytes = await fs.readFile(await download.path());
  expect(bytes.subarray(0, 5).toString()).toBe('%PDF-');
  await expect(page.locator('#evidence-files')).toBeEnabled();
});

test('下載報案資料含自行填寫內容與已查證交易，且不聲稱完成報案', async ({ page }) => {
  await lookup(page);
  await page.evaluate(() => {
    const render = window.createReportPdf;
    window.createReportPdf = text => {
      window.__reportText = text;
      return render(text);
    };
  });
  await page.locator('#police-channel').fill('LINE：example-id');
  await page.locator('#police-payment').fill('交易所提領 0.5955 BNB');
  await page.locator('#police-timeline').fill('12 月 8 日對方要求轉帳，之後無法聯繫。');
  await expect(page.locator('#police-evidence')).toBeVisible();
  await page.locator('#police-evidence').fill('LINE 對話截圖、交易所提領頁面');
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.locator('#police-report [data-download]').click(),
  ]);
  const bytes = await fs.readFile(await download.path());
  expect(bytes.subarray(0, 5).toString()).toBe('%PDF-');
  expect(download.suggestedFilename()).toMatch(/\.pdf$/);
  const content = await page.evaluate(() => window.__reportText);
  expect(content).toContain('LINE：example-id');
  expect(content).toContain('交易所提領 0.5955 BNB');
  expect(content).toContain(txid);
  expect(content).toContain('鏈上執行成功');
  expect(content).toContain('非警察機關正式筆錄');
  expect(content).toContain('LINE 對話截圖、交易所提領頁面');
});

for (const failNewSession of [false, true]) {
  test(`清除交易資料，新會話${failNewSession ? '建立失敗也不保留舊資料' : '可繼續使用'}`, async ({ page }) => {
    await lookup(page, failNewSession);
    await page.locator('#clear').click();
    await page.locator('#clear-yes').click();
    await expect(page.locator('#clear')).toBeEnabled();
    await expect(page.locator('#messages')).toContainText('已清除');
    await expect(page.locator('#tx-input')).toHaveValue('');
    await expect(page.locator('#tx-result')).toBeHidden();
    await expect(page.locator('#tx-result')).toBeEmpty();
    await expect(page.locator('#tx-status')).toBeHidden();
    await expect(page.locator('#tx-status')).toBeEmpty();
    await expect(page.locator('#tx-error')).toBeHidden();
    if (failNewSession) {
      await expect(page.locator('#notice')).toContainText('新會話暫時無法建立');
    } else {
      await expect(page.locator('#police-report')).toBeHidden();
      await analyze(page);
      await page.locator('#tx-input').fill(txid);
      await page.locator('#tx-button').click();
      await expect(page.locator('#tx-result')).toBeVisible();
      await expect(page.locator('#tx-result')).toContainText(txid);
    }
  });
}

for (const width of [375, 390, 1280]) {
  test.describe(`交易證據 ${width}px`, () => {
    test.use({
      viewport: { width, height: 900 },
      screen: { width, height: 900 },
      deviceScaleFactor: width < 768 ? 3 : 1,
      isMobile: width < 768,
      hasTouch: width < 768,
    });
    test('完整交易編號與地址可閱讀且頁面不橫向溢出', async ({ page }) => {
      await lookup(page);
      const values = page.locator('#tx-result dd');
      await expect(values.nth(1)).toHaveText(txid);
      await expect(values.nth(2)).toHaveText(transaction.from_address);
      await expect(values.nth(3)).toHaveText(transaction.to_address);
      const layout = await page.evaluate(() => ({
        viewport: innerWidth,
        page: document.documentElement.scrollWidth,
        fields: [...document.querySelectorAll('#tx-result dd')].map(el => ({
          content: el.scrollWidth,
          width: el.clientWidth,
        })),
      }));
      expect(layout.page).toBeLessThanOrEqual(layout.viewport);
      for (const field of layout.fields) expect(field.content).toBeLessThanOrEqual(field.width + 1);
    });
  });
}
