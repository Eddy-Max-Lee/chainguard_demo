# 圖片OCR驗收（2026-12-07）

網站提供上傳／貼上圖片、預覽、同意後辨識、可編輯原文與手動送查核。支援單張PNG/JPEG/WebP，4 MiB、六百萬像素；不支援動畫、影片或圖片真偽鑑定，不解析任意網站截圖或QR碼。

## 實際辨識

[測試圖片](ocr-fixture.png) 是專用合成文字，沒有私人資料。安裝的Tesseract引擎確實辨識出：

```text
防詐測試 圖片辨識
先繳稅才能出金
TRANSFER USDT 7319
```

本機使用chi_tra、chi_sim、eng，不需要圖片模型key，不送原圖給Agicto。送出的OCR文字仍會進現有文字模型／GoPlus／事實查核流程（依使用者同意）。原圖不寫案件或知識庫，只暫存辨識文字24小時；查核原文保存七天。代理OCR路由已加入proxy_request_buffering off；其他API的32KB限制保留。

## 檢查範圍

- Python完整測試：169 passed。含格式、大小、像素、動畫、超時、方向、透明底、快取、下載限額、HTTPS Meta CDN與跳轉邊界。
- Bot圖片／輪播測試：圖片文字進入分析、圖片失敗保留原文、簽章圖片URL不進公開快照、長圖片均分額度，未涵蓋文字明示截短與partial。
- 獨立審查兩項問題已修正：長度限制不能默默遺失後面圖片的證據；代理不得把大圖請求緩衝到暫存檔。
- Threads原帳號讀取media_url／children欄位成功，最新可讀貼文都是TEXT_POST；沒有實際帶圖樣本，尚未宣稱真實第三方圖片權限與回覆鏈路已端到端通過。
- 不手動建立或發布測試Threads貼文；現有授權worker更新後依原有流程運作。

重跑：`.venv/bin/pytest -q`、`.venv/bin/ruff check sentinel tests`；在frontend執行`npx playwright test -c playwright.ux.config.js`。OCR依賴安裝方式見README。

完整瀏覽器UX回歸JSON：81 passed、1個預期skip、0 unexpected／flaky（Chromium＋WebKit，含桌機及手機）。本機記錄 `.tools/ocr-ux-report.json`。
