import { test, expect } from '@playwright/test';
import fs from 'node:fs/promises';
const site = process.env.UX_BASE_URL || 'http://127.0.0.1:8779/';
const analysis = { level: 'high', title: '風險高', summary: 'AI風險摘要不可當報案事實', mode: 'rules_fallback', signals: [], links: [{url:'https://example.com/source',status:'unavailable'}], addresses: [], data_gaps: [], analyzed_text: '第三人公開貼文：對方要求先付解凍費。' };
const draft = { revision: 1, ready: true, missing_fields: ['reference'], fields: { contact: {value:'LINE',source:'user:0',quote:'在LINE認識網友'}, payment_status:{value:'尚未付款',source:'user:0',quote:'我還沒付款'}, incident:{value:'對方以「解凍費」名義要求付款。\n對方未再回覆或已失聯。',source:'user:0',quote:'對方要求解凍費，後來失聯'} } };
async function setup(page, state=analysis, report=draft) {
  await page.route('https://fonts.googleapis.com/**', r=>r.fulfill({contentType:'text/css',body:''}));
  await page.route('**/api/session', r=>r.fulfill({json:r.request().method()==='GET'?{analysis:state,messages:[]}:{ready:true}}));
  await page.route('**/api/report/draft', r=>r.fulfill({json:report}));
  await page.goto(site); await expect(page.locator('#check-button')).toBeEnabled();
}
async function openReport(page) { await page.locator('#download').click(); await expect(page.locator('#police-report')).toBeVisible(); }
async function capture(page) { await page.evaluate(()=>{const original=window.createReportPdf;window.createReportPdf=(text,images)=>{window.reportText=text;window.reportImages=images.map(file=>file.name);return original(text,images);};}); }
async function download(page) { const promise=page.waitForEvent('download');await page.locator('#report-download').click();return promise; }
async function image(page, name='截圖.png', width=200, height=300) {
  const base64=await page.evaluate(({width,height})=>{const c=document.createElement('canvas');c.width=width;c.height=height;const ctx=c.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,width,height);ctx.fillStyle='#263d28';ctx.fillRect(10,10,width-20,5);return c.toDataURL('image/png').split(',')[1];},{width,height});
  return {name,mimeType:'image/png',buffer:Buffer.from(base64,'base64')};
}
test('兩個入口共用草稿、Escape 與關閉後焦點恢復',async({page})=>{
  await setup(page);await page.locator('#result .report-button').click();
  await expect(page.locator('#report-close')).toBeFocused();await expect(page.locator('#police-timeline')).toHaveValue(draft.fields.incident.value);
  await page.locator('#police-timeline').fill('我手動核對的事件');await page.keyboard.press('Escape');
  await expect(page.locator('#result .report-button')).toBeFocused();await openReport(page);await expect(page.locator('#police-timeline')).toHaveValue('我手動核對的事件');
});
test('事件草稿與未付款狀態有來源，PDF 不含AI風險或情緒對話',async({page})=>{
  await setup(page);await openReport(page);await expect(page.locator('#police-paid')).toHaveValue('尚未付款');
  await expect(page.locator('#source-incident')).toContainText('待核對');await capture(page);
  const file=await download(page);expect(file.suggestedFilename()).toMatch(/\.pdf$/);expect((await fs.readFile(await file.path())).subarray(0,5).toString()).toBe('%PDF-');
  const text=await page.evaluate(()=>window.reportText);expect(text).toContain('尚未付款');expect(text).toContain(draft.fields.incident.value);expect(text).not.toContain(analysis.summary);expect(text).not.toContain(analysis.analyzed_text);
});
test('欄位呈現中性事實，來源原話單獨展開，促銷文不進時間欄',async({page})=>{
  const quote='今天只剩最後10個名額，保證獲利！LINE帳號：teacher123，對方要求先繳稅才能出金。';
  const normalized={revision:1,missing_fields:['occurred_at','payment_status'],fields:{contact:{value:'LINE；teacher123',quote,source:'original'},incident:{value:'對方以「稅金」名義要求付款，並稱付款後才能出金。',quote,source:'original'}}};
  await setup(page,{...analysis,analyzed_text:quote},normalized);await openReport(page);
  await expect(page.locator('#police-channel')).toHaveValue('LINE；teacher123');await expect(page.locator('#police-when')).toHaveValue('');
  await expect(page.locator('#police-timeline')).not.toHaveValue(/今天只剩|保證獲利/);
  await page.locator('#source-contact button').click();await expect(page.locator('#source-contact .report-source-quote')).toHaveText(/今天只剩最後10個名額/);
  await capture(page);await download(page);const text=await page.evaluate(()=>window.reportText);expect(text).not.toContain('今天只剩');expect(text).toContain('依查核原文整理');
});
test('原文只引用已查核版本，附入PDF需主動選擇',async({page})=>{
  await setup(page);await page.locator('#post').fill('尚未查核的新草稿');await openReport(page);
  await page.locator('.report-original summary').click();await expect(page.locator('#report-original')).toHaveText(analysis.analyzed_text);
  await page.locator('#report-include-original').check();await capture(page);await download(page);
  const text=await page.evaluate(()=>window.reportText);expect(text).toContain('不是本人陳述');expect(text).toContain(analysis.analyzed_text);expect(text).not.toContain('尚未查核的新草稿');
});
test('聊天更新需採用且不覆蓋手動修改',async({page})=>{
  await setup(page);await openReport(page);await page.locator('#police-timeline').fill('手動版本');await page.locator('#report-close').click();
  const updated={...draft,revision:2,fields:{...draft.fields,contact:{value:'LINE @updated',source:'user:2',quote:'LINE @updated'},incident:{value:'新事件內容',source:'user:2',quote:'新事件內容'}}};
  await page.route('**/api/chat',r=>r.fulfill({json:{reply:'可以整理草稿。',mode:'llm',sources:[],report_draft:updated}}));
  await page.locator('#chat-input').fill('補充對方帳號');await page.locator('#send').click();await expect(page.locator('#messages')).toContainText('可以整理草稿');
  await page.route('**/api/report/draft',r=>r.fulfill({json:updated}));await openReport(page);await expect(page.locator('#report-update')).toBeVisible();await page.locator('#report-apply').click();
  await expect(page.locator('#police-channel')).toHaveValue('LINE @updated');await expect(page.locator('#police-timeline')).toHaveValue('手動版本');
});
test('自動整理失敗仍能空白手填下載，個資不進API',async({page})=>{
  await setup(page,null);await page.route('**/api/report/draft',r=>r.abort());let payload='';page.on('request',r=>{if(r.url().includes('/api/'))payload+=r.postData()||'';});
  await openReport(page);await expect(page.locator('#report-status')).toContainText('手動填寫');await page.locator('#police-name').fill('僅本機姓名');await page.locator('#police-contact').fill('僅本機電話');await page.locator('#police-timeline').fill('手動事件經過');await capture(page);await download(page);
  expect(payload).not.toContain('僅本機');expect(await page.evaluate(()=>window.reportText)).toContain('僅本機姓名');
});
test('附件包含長圖可生成PDF，能移除並拒絕損壞與非圖片',async({page})=>{
  await setup(page);await openReport(page);
  await page.locator('#evidence-files').setInputFiles({name:'file.txt',mimeType:'text/plain',buffer:Buffer.from('x')});await expect(page.locator('#evidence-error')).toContainText('不是支援');
  await page.locator('#evidence-files').setInputFiles({name:'broken.png',mimeType:'image/png',buffer:Buffer.from('broken')});await expect(page.locator('#evidence-error')).toContainText('無法讀取');
  await page.locator('#evidence-files').setInputFiles([await image(page,'長圖.png',800,5200),await image(page,'一般.png')]);await expect(page.locator('#evidence-list li')).toHaveCount(2);await capture(page);
  const file=await download(page);expect((await fs.readFile(await file.path())).subarray(0,5).toString()).toBe('%PDF-');expect(await page.evaluate(()=>window.reportImages)).toEqual(['長圖.png','一般.png']);
  await page.getByRole('button',{name:'移除附件 一般.png'}).click();await expect(page.locator('#evidence-list li')).toHaveCount(1);
});
test('附件張數與大小限制且清除後不保留草稿個資附件',async({page})=>{
  await setup(page);await openReport(page);await page.locator('#police-name').fill('暫存姓名');
  await page.locator('#evidence-files').setInputFiles({name:'huge.png',mimeType:'image/png',buffer:Buffer.alloc(4*1024*1024+1)});await expect(page.locator('#evidence-error')).toContainText('4 MiB');
  const files=[];for(let i=0;i<7;i++) files.push(await image(page,`${i}.png`));await page.locator('#evidence-files').setInputFiles(files);await expect(page.locator('#evidence-list li')).toHaveCount(6);await expect(page.locator('#evidence-error')).toContainText('最多');
  await page.locator('#report-close').click();await page.locator('#clear').click();await page.locator('#clear-yes').click();await expect(page.locator('#messages')).toContainText('已清除');await openReport(page);await expect(page.locator('#police-name')).toHaveValue('');await expect(page.locator('#evidence-list li')).toHaveCount(0);
});
test('清除後遲到的草稿回應不復原舊案件',async({page})=>{
  await setup(page);let release;const waiting=new Promise(resolve=>release=resolve);await page.route('**/api/report/draft',async r=>{await waiting;await r.fulfill({json:draft});});
  await openReport(page);await page.locator('#report-close').click();await page.locator('#clear').click();await page.locator('#clear-yes').click();await expect(page.locator('#messages')).toContainText('已清除');release();
  await expect(page.locator('#police-timeline')).toHaveValue('');
});
for(const width of [1280,375])test(`視窗${width}px無橫向溢出並保留可讀表單`,async({page})=>{
  await page.setViewportSize({width,height:900});await setup(page);await openReport(page);await expect(page.locator('#police-timeline')).toHaveValue(draft.fields.incident.value);
  expect(await page.locator('#police-report').evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true);
  await page.screenshot({path:`aidlc/spaces/default/intents/261206-chainguard-mvp/construction/code-generation/verification/report-${width}.png`});
});
