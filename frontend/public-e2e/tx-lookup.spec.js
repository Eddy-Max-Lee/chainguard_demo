import { test, expect } from '@playwright/test';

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
  await page.route('**/api/report/draft', route => route.fulfill({json:{revision:1,fields:{},missing_fields:[]}}));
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
  await page.locator('#tab-paid').click();
  await page.locator('#download').click();
  await page.locator('#tx-input').fill(txid);
  await page.locator('#tx-button').click();
  await expect(page.locator('#tx-result')).toBeVisible();
  await expect(page.locator('#tx-result')).toContainText(txid);
}

test('交易輸入在共用報告視窗，兩個入口都能開啟', async ({ page }) => {
  await open(page);
  await expect(page.locator('#tx-lookup')).toBeHidden();
  await analyze(page);
  await expect(page.locator('#tab-unpaid')).toHaveAttribute('aria-selected', 'true');
  await expect(page.locator('#tx-lookup')).toBeHidden();
  await page.locator('#tab-paid').click();
  await page.locator('#result .report-button').click();
  await expect(page.locator('#police-report #tx-input')).toBeVisible();
  await page.locator('#report-close').click();
  await page.locator('#tab-unpaid').click();
  await expect(page.locator('#tx-lookup')).toBeHidden();
  await page.locator('#urgent-paid').click();
  await expect(page.locator('#tab-paid')).toHaveAttribute('aria-selected', 'true');
  await page.locator('#download').click();
  await expect(page.locator('#police-report #tx-input')).toBeVisible();
});

for (const failNewSession of [false, true]) {
  test(`清除交易資料，新會話${failNewSession ? '建立失敗也不保留舊資料' : '可繼續使用'}`, async ({ page }) => {
    await lookup(page, failNewSession);
    await page.locator('#report-close').click();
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
      await analyze(page);
      await page.locator('#tab-paid').click();
      await page.locator('#download').click();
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
