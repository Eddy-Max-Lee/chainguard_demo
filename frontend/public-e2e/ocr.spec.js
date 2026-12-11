import { test, expect } from '@playwright/test';
const site = process.env.UX_BASE_URL || 'http://127.0.0.1:8779/';
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jWZkAAAAASUVORK5CYII=','base64');
const image = {name:'post.png',mimeType:'image/png',buffer:png};
const recognized = '保證獲利，先繳稅才能出金';
async function open(page, result={status:'completed',text:recognized,engine:'Tesseract',ocr_id:'receipt-for-this-session'}) {
 const calls={ocr:0,analyze:0,bodies:[]};
 await page.route('https://fonts.googleapis.com/**',r=>r.fulfill({contentType:'text/css',body:''}));
 await page.route('https://fonts.gstatic.com/**',r=>r.abort());
 await page.route('**/api/session',r=>r.fulfill({json:r.request().method()==='GET'?{messages:[]}:{ready:true}}));
 await page.route('**/api/ocr',r=>{calls.ocr++;return r.fulfill({json:result});});
 await page.route('**/api/analyze',r=>{
  calls.analyze++;const body=r.request().postDataJSON();calls.bodies.push(body);
  const included=!!body.ocr_id;
  return r.fulfill({json:{level:'unknown',title:'需查證',summary:'測試結果',signals:[],links:[],addresses:[],
   content_status:included?(body.content?'text_and_image_ocr':'image_ocr_text'):'pasted_text',
   analyzed_text:body.content+(included?'\n'+recognized:''),
   input_evidence:{submitted_text:body.content,analyzed_text:body.content+(included?'\n'+recognized:''),
    images:included?[{included:true,status:'completed',text:recognized,engine:'Tesseract'}]:[]}}});
 });
 await page.goto(site,{waitUntil:'domcontentloaded'});await expect(page.locator('#check-button')).toBeEnabled();return calls;
}
test('one submit recognizes and analyzes text plus image, with collapsed input evidence',async({page})=>{
 const calls=await open(page);await page.locator('#post').fill('原本手動輸入的內容');
 await page.locator('#image-input').setInputFiles(image);await expect(page.locator('#image-preview')).toBeVisible();
 await expect(page.locator('#image-ocr-button')).toHaveCount(0);expect(calls.ocr).toBe(0);
 await page.locator('#consent').check();await page.getByRole('button',{name:'開始審查',exact:true}).click();
 await expect(page.locator('#result')).toBeVisible();expect(calls.ocr).toBe(1);expect(calls.analyze).toBe(1);
 expect(calls.bodies[0]).toEqual({content:'原本手動輸入的內容',ocr_id:'receipt-for-this-session'});
 await expect(page.locator('#post')).toHaveValue('原本手動輸入的內容');
 await expect(page.locator('#input-evidence')).not.toHaveAttribute('open','');
 await page.locator('#input-evidence summary').click();
 await expect(page.locator('#input-evidence-body')).toContainText('原本手動輸入的內容');
 await expect(page.locator('#input-evidence-summary')).toContainText('1 張');
 await expect(page.locator('#input-evidence-body')).toContainText(recognized);
 await page.locator('#download').click();await page.locator('.report-original summary').click();
 await expect(page.locator('#report-original')).toContainText(recognized);
});
test('image only is accepted but consent is required before any upload',async({page})=>{
 const calls=await open(page);await page.locator('#image-input').setInputFiles(image);await expect(page.locator('#image-preview')).toBeVisible();
 await page.locator('#check-button').click();await expect(page.locator('#form-error')).toContainText('同意');
 expect(calls.ocr).toBe(0);await page.locator('#consent').check();await page.locator('#check-button').click();
 await expect(page.locator('#result')).toBeVisible();expect(calls.bodies[0].content).toBe('');
 await expect(page.locator('#content-note')).toContainText('圖片 OCR');
});
for(const status of ['empty','unavailable']) test(`${status} stops analysis instead of omitting image`,async({page})=>{
 const calls=await open(page,{status,text:'',engine:'Tesseract'});await page.locator('#post').fill('保留手動原文');
 await page.locator('#image-input').setInputFiles(image);await page.locator('#consent').check();await page.locator('#check-button').click();
 await expect(page.locator('#ocr-error')).toContainText('未送出查核');expect(calls.analyze).toBe(0);
 await expect(page.locator('#post')).toHaveValue('保留手動原文');
});
test('oversized image is rejected locally',async({page})=>{
 const calls=await open(page);await page.locator('#image-input').setInputFiles({...image,buffer:Buffer.alloc(4*1024*1024+1)});
 await expect(page.locator('#ocr-error')).toContainText('4 MiB');expect(calls.ocr).toBe(0);
});
test('overflow preserves OCR copy and does not silently truncate or analyze',async({page})=>{
 const calls=await open(page,{status:'completed',text:'辨識結果'.repeat(2000),engine:'Tesseract',ocr_id:'receipt-for-this-session'});
 await page.locator('#post').fill('保留原文');await page.locator('#image-input').setInputFiles(image);
 await page.locator('#consent').check();await page.locator('#check-button').click();
 await expect(page.locator('#ocr-error')).toContainText('8,000');expect(calls.analyze).toBe(0);
 await expect(page.locator('#image-ocr-text')).toHaveValue('辨識結果'.repeat(2000));
});
test('busy locks image and text edits; network failure stays by image controls',async({page})=>{
 const calls=await open(page);let finish;const gate=new Promise(resolve=>finish=resolve);
 await page.route('**/api/ocr',async r=>{await gate;return r.fulfill({status:503,json:{detail:'圖片辨識服務暫時不可用，請重試。'}});});
 await page.locator('#image-input').setInputFiles(image);await page.locator('#consent').check();await page.locator('#check-button').click();
 await expect(page.locator('#image-ocr-status')).toContainText('正在辨識');
 await expect(page.locator('#check-button')).toBeDisabled();await expect(page.locator('#image-remove')).toBeDisabled();
 await expect(page.locator('#post')).toBeDisabled();finish();
 await expect(page.locator('#ocr-error')).toContainText('請重試');await expect(page.locator('#check-button')).toBeEnabled();expect(calls.analyze).toBe(0);
});
test('text only explicitly shows no attached image',async({page})=>{
 const calls=await open(page);await page.locator('#post').fill('只有文字的內容');await page.locator('#consent').check();await page.locator('#check-button').click();
 await expect(page.locator('#result')).toBeVisible();expect(calls.ocr).toBe(0);
 await page.locator('#input-evidence summary').click();await expect(page.locator('#input-evidence-body')).toContainText('未附加圖片');
});
test('clipboard image fits mobile and remove/clear erase local image',async({page})=>{
 await page.setViewportSize({width:375,height:900});const calls=await open(page);
 await page.locator('#post').evaluate((el,data)=>{const bytes=Uint8Array.from(atob(data),c=>c.charCodeAt(0));const dt=new DataTransfer();dt.items.add(new File([bytes],'clipboard.png',{type:'image/png'}));el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:dt,bubbles:true,cancelable:true}));},png.toString('base64'));
 await expect(page.locator('#image-preview')).toBeVisible();expect(calls.ocr).toBe(0);
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 await page.locator('#image-remove').click();await expect(page.locator('#image-preview')).not.toHaveAttribute('src');
 await page.locator('#image-input').setInputFiles(image);await page.locator('#clear').click();await page.locator('#clear-yes').click();
 await expect(page.locator('#image-input')).toHaveValue('');await expect(page.locator('#image-ocr-text')).toHaveValue('');
});
