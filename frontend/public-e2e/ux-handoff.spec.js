import { test, expect } from '@playwright/test';
import fs from 'node:fs/promises';
const site = process.env.UX_BASE_URL || 'http://127.0.0.1:8779/';
const basic = {level:'medium',title:'需要查證',summary:'暫停並查證',mode:'rules_fallback',signals:[],links:[],addresses:[],data_gaps:[],content_status:'pasted_text'};
async function open(page, data = null, messages = []) {
  await page.route('**/api/report/draft', route => route.fulfill({json:{revision:1,fields:{},missing_fields:[]}}));
  await page.route('**/api/session', route => route.fulfill({json: route.request().method()==='GET' ? {analysis:data,messages} : {ready:true}}));
  await page.goto(site);
  await expect(page.locator('#check-button')).toBeEnabled();
}
for (const width of [1280,375]) test.describe(`UX ${width}px`, () => {
  test.use({viewport:{width,height:900}, isMobile:width===375, hasTouch:width===375, deviceScaleFactor:width===375?3:1});
  test('validates locally and shows network errors near action', async ({page}) => {
    await open(page);
    await page.locator('#check-button').click();
    await expect(page.locator('#form-error')).toContainText('請先貼上');
    await expect(page.locator('#post')).toBeFocused();
    await page.locator('#post').fill('查核這段文字');
    await page.locator('#check-button').click();
    await expect(page.locator('#consent')).toBeFocused();
    await expect(page.locator('#check-form .consent-row')).toHaveClass(/invalid/);
    await page.locator('#consent').check();
    await page.route('**/api/analyze', route=>route.abort());
    await page.locator('#check-button').click();
    await expect(page.locator('#form-error')).toContainText('連線');
    await expect(page.locator('#notice')).toBeHidden();
    await page.route('**/api/chat', route=>route.abort());
    await page.locator('#chat-input').fill('我擔心');
    await page.locator('#send').click();
    await expect(page.locator('#chat-status')).toContainText('連線');
  });
  test('high risk stage 4, paid tabs, report PDF and retained source', async ({page}) => {
    const quote='要求先繳稅才能出金';
    await open(page,{...basic,level:'high',analyzed_text:quote,scam_stages:[{id:'locked',quote}],final_summary:'綜合總結測試',fact_check:{status:'completed',verdict:'mixed',feedback:'查核回饋',sources:[]},addresses:[{address:'wallet-test',format_label:'格式測試'}],cache:{hit:true,checked_at:1796568634,expires_at:'2026-12-13T12:00:00Z'}});
    await expect(page.locator('#result-badge')).toContainText('風險高');
    await expect(page.locator('.risk-meter .on')).toHaveCount(3);
    await expect(page.locator('#stage-now')).toContainText('第 4 步');
    await expect(page.locator('#urgent')).toBeVisible();
    await expect(page.locator('#urgent a')).toHaveAttribute('href','tel:165');
    await page.locator('#analysis-details > summary').click();
    await expect(page.locator('#final-summary')).toHaveText('綜合總結測試');
    await expect(page.locator('#links')).toContainText('格式測試');
    await expect(page.locator('#fact-feedback')).toHaveText('查核回饋');
    await expect(page.locator('#cache-notice')).toContainText('重用');
    await page.locator('#urgent-paid').click();
    await expect(page.locator('#tab-paid')).toBeFocused();
    await expect(page.locator('#steps-paid')).toBeVisible();
    await page.keyboard.press('ArrowLeft');
    await expect(page.locator('#tab-unpaid')).toBeFocused();
    await page.keyboard.press('ArrowRight');
    await expect(page.locator('#tab-paid')).toHaveAttribute('aria-selected','true');
    await page.locator('.report-button').click();
    await page.locator('.report-original summary').click();
    await expect(page.locator('#report-original')).toHaveText(quote);
    await page.locator('#report-include-original').check();
    await page.evaluate(()=>{const create=window.createReportPdf;window.createReportPdf=(text,images)=>{window.exportedText=text;return create(text,images);};});
    const downloadPromise=page.waitForEvent('download');
    await page.locator('#report-download').click();
    const download=await downloadPromise;
    expect(download.suggestedFilename()).toMatch(/^ChainGuard報案資料-.*\.pdf$/);
    const bytes=await fs.readFile(await download.path());
    expect(bytes.subarray(0,5).toString()).toBe('%PDF-');
    const text=await page.evaluate(()=>window.exportedText);
    expect(text.indexOf('【本人填寫及來源摘錄（請核對）】')).toBeLessThan(text.indexOf('【報案時請準備】'));
    expect(text).toContain(quote);
    await page.locator('#report-close').click();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
    for(const id of ['post','chat-input']) expect(await page.locator('#'+id).evaluate(e=>parseFloat(getComputedStyle(e).fontSize))).toBeGreaterThanOrEqual(16);
  });
  for (const scenario of [
    {name:'no stages respected',scam_stages:[],analyzed_text:'保證獲利',expected:null},
    {name:'romance stage 1',scam_stages:[{id:'trust',variant:'romance',quote:'交友軟體認識但不能視訊'}],analyzed_text:'交友軟體認識但不能視訊',expected:'第 1 步'},
    {name:'profit stage 2',analyzed_text:'老師每天在群組免費帶單，穩賺不賠',expected:'第 2 步'},
    {name:'unrelated text',analyzed_text:'今天公園天氣晴朗',expected:null},
    {name:'normal romance not accused',analyzed_text:'寶貝早安，我們週末見面',expected:null},
  ]) test(scenario.name,async({page})=>{
    await open(page,{...basic,...scenario});
    if(scenario.expected) await expect(page.locator('#stage-now')).toContainText(scenario.expected);
    else await expect(page.locator('#stage-section')).toBeHidden();
    await expect(page.locator('#urgent')).toBeHidden();
    if(scenario.name==='romance stage 1') {
      await expect(page.locator('.romance-signs li')).toHaveCount(7);
      await expect(page.locator('.romance-signs')).toContainText('常傳自拍或生活照');
      await expect(page.locator('#stage-now')).toContainText('可能');
    }
  });
  test('readable text, touch targets, keyboard focus and public source labels',async({page})=>{
    await open(page,{...basic,scam_stages:[{id:'trust',quote:'請保密'},{id:'profit',quote:'保證獲利'}],analyzed_text:'請保密，保證獲利'},[{role:'user',source:'threads',content:'公開提問'},{role:'assistant',source:'threads',content:'公開回答'},{role:'user',content:'私人訊息'}]);
    await expect(page.locator('#messages')).toContainText('Threads 上的提問');
    await expect(page.locator('#messages')).toContainText('Threads 公開回覆');
    const problems=await page.evaluate(()=>{
      const rgb=s=>s.match(/[\d.]+/g)?.map(Number);
      const lum=c=>c.slice(0,3).map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4}).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0);
      return [...document.querySelectorAll('body *')].filter(e=>e.getClientRects().length&&[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim())).flatMap(e=>{
        const s=getComputedStyle(e);let ancestor=e,bg;
        while(ancestor){const c=rgb(getComputedStyle(ancestor).backgroundColor);if(c&&c[3]!==0){bg=c;break}ancestor=ancestor.parentElement}
        const x=lum(rgb(s.color)),y=lum(bg||[255,255,255]);const contrast=(Math.max(x,y)+.05)/(Math.min(x,y)+.05);
        return contrast<4.5 || parseFloat(s.fontSize)<12 ? [{text:e.textContent.slice(0,25),contrast,size:s.fontSize}] : [];
      });
    });
    expect(problems).toEqual([]);
    const smallTargets=await page.locator('button,a,select').evaluateAll(es=>es.filter(e=>e.getClientRects().length&&e.getBoundingClientRect().height<44).map(e=>e.textContent.trim()));
    expect(smallTargets).toEqual([]);
    await page.locator('#post').focus();
    await page.keyboard.press('Tab');
    await expect(page.locator('#image-add')).toBeFocused();
    expect(await page.locator('#image-add').evaluate(e=>getComputedStyle(e).outlineStyle)).not.toBe('none');
  });
  test('clear requires confirmation, cancels, expires and resets consent', async({page})=>{
    await open(page,{...basic,scam_stages:[]});
    await page.locator('#consent').check();
    await page.clock.install();
    await page.locator('#clear').click();
    await expect(page.locator('#clear-confirm')).toBeVisible();
    await expect(page.locator('#result')).toBeVisible();
    await page.locator('#clear-no').click();
    await expect(page.locator('#clear')).toBeFocused();
    await page.locator('#clear').click();
    await page.clock.fastForward(8100);
    await expect(page.locator('#clear-confirm')).toBeHidden();
    await page.locator('#clear').click();
    await page.locator('#clear-yes').click();
    await expect(page.locator('#result')).toBeHidden();
    await expect(page.locator('#consent')).not.toBeChecked();
  });
  test('loading steps stay tentative until API returns',async({page})=>{
    await open(page);
    await page.clock.install();
    let release;
    const waiting=new Promise(resolve=>release=resolve);
    await page.route('**/api/analyze',async route=>{await waiting;await route.fulfill({json:{...basic,scam_stages:[]}})});
    await page.locator('#example').selectOption('investment_claim');
    await page.locator('#consent').check();
    await page.locator('#check-button').click();
    await expect(page.locator('#result-loading')).toBeVisible();
    await expect(page.locator('#result-loading')).toContainText('預估');
    await page.clock.fastForward(19000);
    await expect(page.locator('.loading-steps li.active')).toContainText('整理');
    await expect(page.locator('.loading-steps li.done')).toHaveCount(0);
    release();
    await expect(page.locator('#result')).toBeVisible();
  });
});
