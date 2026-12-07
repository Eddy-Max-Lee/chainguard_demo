# 手冊版 UI 與社群查詢驗收

日期：2026-12-07（UTC）。來源為本目錄 HANDOFF.md（原始 ZIP 本身不入 Git）。使用者決策：直接移植新版 UI、保留 Google Fonts、補齊相關後端，既有額外功能安排收合。

## UI 對照

| 交付項目 | 實作與驗收 |
| --- | --- |
| 暖色手冊風 | 使用交付包根目錄 HTML/CSS、hero 與三步驟 SVG，保留 Noto Serif TC Google Fonts；不使用 demo/ 假後端 |
| 原有額外功能 | 「詳細查核與資料來源」預設收合，內含事實查核／引用、綜合總結、資料缺口、待查項目、地址格式與真正供應商時間、快取說明 |
| 階段進度與感情詐騙 | 保留逐字原文證據與較窄模式，六項感情詐騙提醒不宣稱僅憑早安／視訊就能定論；正常提領／問候不誤標，空陣列不自行補階段 |
| 高風險與行動 | 高風險或有證據的第 4 階段顯示緊急區；tel:165、已付款切換、左右鍵與焦點正常 |
| 報告 | UTF-8 BOM TXT，重點摘要先行、報案清單與 TxID、詳細證據及聊天；取已查核原文，未送出草稿不混入 |
| 載入與錯誤 | 定時進度明示預估，不能當作完成；同意與長度驗證、聊天及查核錯誤就近保留 |
| 清除 | 確認／取消／八秒收回；清私人會話及本頁查詢、Email、申訴輸入；明示七天查核紀錄及三十天提交資料不因此刪除 |
| 無障礙 | 桌面 1280、手機 375 檢查對比、12px 最小字級、16px 輸入框、44px 點擊範圍、Tab／焦點、無水平溢出；品牌連結也已補足44px |
| Threads 延續 | 案件快照、公開與網站私人訊息來源標示保留，私人聊天不寫回公開快照 |

## 新增後端及實際邊界

- `POST /api/lookup`：一次單一實體，型別可自動或指定。社群 @handle 不誤當 LINE；LINE、台灣電話、銀行帳號保留必要格式，URL 與錢包使用既有正規化／校驗。模糊字串需指定類型。
- lookup 不使用 LLM，支援的 EVM 地址查 GoPlus 的 BNB Chain 範圍，URL 使用既有供應商快取；回傳真實標籤、來源與時間，不提供假分數。其他鏈標示未支援，查詢失敗不是安全。
- 官方資料尚未接入，固定誠實揭露 `official_status=not_connected`，不聲稱已查遍165或官方沒有公告。
- `POST /api/report`：僅接受目前會話內已完成 high 案件與其中擷取實體；不信任前端 level/case/任意帳號。案件綁定、同案件去重與簽章瀏覽器識別去重；三則起公開未經查證的有效回報數，不叫「人數」。清除 Cookie 仍不能重計同一次案件。
- `POST /api/appeal` 與 `/api/appeal/status`：說明加選填 Email；追蹤碼不包含個資，狀態查詢不返回聯絡資料或申訴內容。沒有假 Email 回覆承諾。
- 本機後台「回報與申訴」及 `/api/community/items`、`/api/community/review`：loopback 限制、同源寫入、必填審核依據；可撤除回報、接受或駁回申訴。收到申訴不自動下架，人工接受後暫停公開回報數，顯示 suppressed 狀態。
- `CommunityStore` 分離於七天知識庫；AES-GCM 加密提交內容／聯絡資料／審核說明、HMAC 實體與識別索引，保存三十天。key 需與 DB 一起備份。共用服務首次建立金鑰有跨進程鎖；重開既有 DB 不嘗試變更其他服務所有的檔案權限。
- 同源、會話、內容大小、各類操作限流與查詢並行上限保留。Google Fonts 的兩個來源精確解除阻擋，不全面放開第三方腳本。
- 既有知識庫與 Level4 圖譜保留；公開單筆查詢不公開本機管理清單或私人對話。

## 本地檢查證據

- 基準 Python：116 passed；最終新版 Python：142 passed（含加密、去重、權限、申訴與共用資料庫權限回歸）。
- 完整新版 UX：59 passed、1 個預期 skip、0 flaky、0 unexpected（Chromium 與 WebKit，1280／375）。JSON 記錄保存在忽略的本機 `.tools/handbook-ux-report.json`。
- 額外錢包標籤／空 Email 申訴回歸：Chromium 與 WebKit 各 1 項通過（共2）；覆蓋獨立審查發現並修正的介面契約問題。
- 後台審核瀏覽器流程：1 passed，含未填依據阻擋與提交後狀態更新。
- `npm run build` 通過；`node --check public_site/app.js`、Ruff、`git diff --check` 通過。

重跑命令：

```sh
.venv/bin/pytest -q
.venv/bin/ruff check sentinel tests
node --check public_site/app.js
cd frontend
npm run build
npx playwright test -c playwright.ux.config.js
npx playwright test -c playwright.config.js
```

UX config 自動啟動靜態驗收服務，功能資料由測試 mock；API 測試使用隔離的臨時資料庫及 provider fixture。後台 E2E 預設本機8765，可用 `OPERATOR_BASE_URL` 指定隔離服務。不得以合成回報建立正式資料庫內容。

## 人工驗收限制

WebKit 為 iPhone 瀏覽器模擬，不宣稱已完成實體 iPhone Safari 操作。TXT 已檢查下載與 BOM／UTF-8，未直接操作 Windows 記事本。公開回報依瀏覽器識別而非身份驗證，回報數不等於不同人的數量；仍需人工審核。

## 正式站檢查（2026-12-07）

- 公開頁、健康檢查、hero／步驟插圖、會話、社群帳號與錢包 lookup 均 HTTP 200。
- 真實錢包查詢回應保留 GoPlus 的 `honeypot_related_address`、`phishing_activities` 與原供應商時間；畫面顯示「命中供應商風險標籤」，沒有將它改成未命中。
- Chromium 實際載入 Google Fonts：Noto Serif TC 四個匹配字型 face 都為 loaded；清除不必要的行內樣式後，securitypolicyviolation 為空。
- 本機後台健康與待審清單 HTTP 200；同樣清單與 intelligence records 在公開站 HTTP 404。
- 三個 systemd 服務 active；社群資料庫、加密 key、初始化 lock 均 0660 且屬 chainguard-handoffs 群組。
- 正式公開站完整瀏覽器回歸：8 passed，0 unexpected／flaky。
- 正式後台完整瀏覽器回歸：10 passed（含回報／申訴人工審核）。未建立正式示範回報或申訴資料。
- 畫面：[桌面](public-desktop.png)、[手機](public-mobile.png)。為正式站空白起始頁，沒有私人內容。
