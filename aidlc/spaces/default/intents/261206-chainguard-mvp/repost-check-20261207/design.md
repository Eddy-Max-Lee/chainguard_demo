# 搬運／冒用帳號偵測設計

日期：2026-12-07。狀態：設計待使用者確認，尚未實作。

## 使用者需求

使用者回報 Threads 貼文 `https://www.threads.com/share/Et8S8OHET`（`@andregodoy251/post/DgmsQmNmrCB`）搬運熱門帳號 `@megstock2023` 的內容，原作者已公開闢謠。需求：系統要能看出這類貼文，並在 Threads 關鍵字搜尋可用時，找到原作者的闢謠或原文作為佐證。

## 已驗證的事實

- 現有流程只判讀詐騙話術、連結、地址、網域與事實查核；`sentinel/` 沒有任何搬運或重複內容比對。此貼文內容本身正確、沒有詐騙話術，現況會判為低風險或無法確認。
- 以現有 `threads_description()` 取得搬運文的 `og:description`，開頭三行為 `megstock2023`、`台股`、`1天`，接著才是正文。原作者原文 `@megstock2023/post/DgjIG05iPHn` 的 `og:description` 沒有這三行。這是複製他人貼文畫面時，連帶貼上「帳號／話題標籤／相對時間」的痕跡。
- 原作者 `@megstock2023/post/Dgo57I4GFiv`（約 8 小時前）寫明「冒用我名義的假帳號」與「❌ @andregodoy251」。
- Threads API 實測（bot 帳號 `chainguard_demo`，新 token）：
  - 權杖已含 `threads_keyword_search`、`threads_profile_discovery`。
  - `keyword_search` 回 200，搜 bot 自己的貼文可找到 1 筆；搜 `megstock2023` 或不限作者都是 0 筆，符合文件「未通過審核只搜自己的貼文」。
  - `profile_lookup` 只能查官方帳號；查 `megstock2023`、`andregodoy251` 回 400，訊息為「可能需要進行應用審核」。
  - 官方限制：每位使用者滾動 24 小時 2,200 次查詢（無結果不計）；`limit` 最多 100；可用 `author_username` 精準限定作者；敏感關鍵字回空陣列。
- App Review 已由使用者自行申請中；權限用途需貼近「協助被冒充的創作者管理曝光／找出冒用帳號」。
- Meta 規定進階存取權限須先完成商家驗證（Business Verification，於 Business Manager 提交公司登記等文件）。「僅限 App 角色使用者」可免驗證，但那只影響誰能授權，不會讓搜尋範圍擴及他人公開貼文。因此第二階段的時程取決於商家驗證與 App Review，第一階段不受影響。

## 第一階段：複製標頭偵測（現在可上線）

新增 `sentinel/repost_check.py`，純規則、無外部呼叫：

- 只看正文開頭最多 5 個非空行。符合以下結構即命中：
  1. 第一行是 Threads 帳號格式（英數、`.`、`_`，1–30 字，至少含一個英文字母，可帶 `@`）；
  2. 之後可有最多 2 行短標籤（每行 ≤ 30 字，例如話題、「已驗證」、「作者」）；
  3. 接著一行是相對或日期時間：`1天`、`3 小時`、`25分鐘`、`2週`、`1d`、`5h`、`12/05`、`2026-12-05` 等。
- 發文者帳號來源：網站版從 permalink `/@<帳號>/post/` 解析；Threads bot 使用 Graph API 的 `username`。
- 結果欄位 `repost_check`：
  - `status`：`copied_header`（標頭帳號 ≠ 發文者）、`own_header`（相同帳號，不提示）、`header_unknown_author`（取不到發文者，仍提示但較保守）、`none`。
  - `claimed_author`、`poster`、`quote`（逐字的標頭行，供核對）、`notice`。
- 呈現文字：「內文開頭含有另一個帳號 @megstock2023 的貼文標頭，疑似直接複製他人貼文；請到原作者帳號核對，不要因此私訊或轉帳。」
- 第一階段不產生「單純提到其他 @帳號」的提示：正當引用、闢謠文本身（原作者點名假帳號）都會提到他人帳號，誤報太高。

### 是否影響風險等級（請確認）

建議：**不改既有風險分數，獨立顯示「內容來源可疑」標籤**，並在摘要區直接可見。理由：搬運不等於詐騙，混進詐騙分數會讓正常轉貼被判成詐騙；但標籤要放在主結果區，不能藏在收合的詳細資料。替代方案是命中時把等級至少提升為 `medium`。

## 第二階段：Threads 關鍵字搜尋佐證（App Review 通過後生效）

新增 `ThreadsSearch`（放在同一模組），預設關閉，`THREADS_KEYWORD_SEARCH_ENABLED=true` 才啟用，使用伺服器端既有 `THREADS_ACCESS_TOKEN`。

- 只在第一階段命中（取得 `claimed_author` 與 `poster`）時查詢，每次分析最多 2 次：
  1. 闢謠：`q=<poster>`、`author_username=<claimed_author>`、`search_type=RECENT`。結果文字含 `@<poster>` 且含「冒用／假帳號／盜用／詐騙／不是本人」等詞，才視為「原作者已公開點名此帳號」。
  2. 原文：以正文第一句（去除表情符號，最多 40 字）為 `q`，`author_username=<claimed_author>`；回傳時間早於被查貼文者列為「疑似原文」。
- 只接受 API 回傳的 `permalink`、`timestamp`、`text` 片段；網址需為 `https://www.threads.com/@<claimed_author>/post/...`。不抓取任何頁面。
- 成功結果快取 15 分鐘；403、0 筆、逾時都回明確狀態（`not_authorized`、`no_results`、`unavailable`），不得宣稱「原作者未闢謠」。
- 未通過審核時，API 對他人貼文回 0 筆，因此狀態顯示「搜尋權限審核中，僅完成標頭判讀」，而不是「查無闢謠」。判斷依據：設定旗標 `THREADS_KEYWORD_SEARCH_APPROVED`，由使用者在審核通過後開啟。
- 搜尋字串只含公開帳號名稱與公開貼文第一句，不送私人聯絡資料。

## 整合點

- `sentinel/public_intelligence.py`：分析時取得發文者、呼叫偵測與搜尋，回傳 `repost_check`。
- `sentinel/threads_bot.py`：`analyze_original` 傳入 `username`；`format_reply` 命中時加一行提醒。
- `sentinel/intelligence_store.py`：保存／驗證新欄位，更新分析指紋讓舊快取失效。
- `public_site/app.js`、`index.html`、`style.css`：主結果區顯示標籤、標頭原文與佐證連結；下載報告一併包含。全部用安全 DOM API 呈現。
- `.env.example`：新增 `THREADS_KEYWORD_SEARCH_ENABLED`、`THREADS_KEYWORD_SEARCH_APPROVED`。

## 驗證

- 單元測試：本案 `og:description` 原文命中 `copied_header`；原作者原文不命中；作者自己的標頭為 `own_header`；正文中段提及帳號、時間格式誤判（如「1天後」出現在句中）不命中；英文介面 `5h`、`1d` 命中。
- 搜尋以假 client 測試：闢謠命中、無關結果過濾、403／0 筆／逾時狀態、查詢次數上限、快取。
- 真實 API：審核前以 bot 自己的貼文驗證查詢組裝與解析；審核後以本案重跑，預期找到 `Dgo57I4GFiv`。
- 回歸：完整 Python 測試、ruff、JS 語法、Chromium 主結果可見性。
