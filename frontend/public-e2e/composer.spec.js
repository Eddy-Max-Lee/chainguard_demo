import {test,expect} from '@playwright/test';
const site=process.env.UX_BASE_URL||'http://127.0.0.1:8779/';
const png=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jWZkAAAAASUVORK5CYII=','base64');
for(const width of [1280,375]) test.describe(`combined composer ${width}`,()=>{
 test.use({viewport:{width,height:900},screen:{width,height:900},deviceScaleFactor:width===375?3:1,isMobile:width===375,hasTouch:width===375});
 async function open(page){
  await page.route('**/api/session',r=>r.fulfill({json:r.request().method()==='GET'?{analysis:{level:'high',title:'有風險訊號',summary:'請暫停查證',signals:[{label:'陌生人／網路投資老師引導',quote:'稳赚不赔，先缴税才能出金'}],analyzed_text:'稳赚不赔，先缴税才能出金',links:[],addresses:[],data_gaps:[],mode:'rules_fallback'},messages:[]}:{ready:true}}));
  await page.goto(site);await expect(page.locator('#check-button')).toBeEnabled();
 }
 test('image plus and paste stay inside the original text composer',async({page})=>{
  await open(page);
  await expect(page.locator('.image-ocr')).toHaveCount(0);
  await expect(page.locator('.post-composer #post')).toHaveCount(1);
  const chooser=page.waitForEvent('filechooser');await page.getByRole('button',{name:'加入圖片',exact:true}).click();
  await (await chooser).setFiles({name:'post.png',mimeType:'image/png',buffer:png});
  await expect(page.locator('.post-composer #image-preview')).toBeVisible();
  await page.locator('#image-remove').click();
  await page.locator('#post').evaluate((el,data)=>{const bin=atob(data),arr=Uint8Array.from(bin,c=>c.charCodeAt(0));const transfer=new DataTransfer();transfer.items.add(new File([arr],'paste.png',{type:'image/png'}));el.dispatchEvent(new ClipboardEvent('paste',{clipboardData:transfer,bubbles:true,cancelable:true}));},png.toString('base64'));
  await expect(page.locator('.post-composer #image-preview')).toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
 });
 test('risk signal narrative gets a full column and keeps original quote',async({page})=>{
  await open(page);const row=page.locator('.signal').first();
  await expect(row.locator('strong')).toHaveText('陌生人／網路投資老師引導');
  await expect(row.locator('p')).toContainText('稳赚不赔');
  const box=await row.boundingBox(),title=await row.locator('strong').boundingBox();
  expect(title.width).toBeGreaterThan(box.width*.65);expect(title.height).toBeLessThan(75);
  expect(await row.locator('.signal-icon').count()).toBe(0);
 });
});
