# ChainGuard Sentinel

在出金前理解使用者情境、辨識疑似受騙訊號，並留下可驗證紀錄的 Hackathon MVP。依使用者提供的 [產品藍圖](https://hackmd.io/@bGiLObk4R3SjMoT0EAUAyA/SydIgofeQg) 六項 P0 實作。

## 公開貼文查核與支持網站

已部署：**https://panoviz.xyz/chainguard/**。

使用者可以貼上貼文文字或公開連結，檢視 AI 話術分析與逐字引用、GoPlus 網址／BNB 地址風險標籤、原文取得狀態與資料缺口。Threads 僅嘗試讀取公開描述；未取得時請貼上原文。不抓取任意可疑網站、不分析圖片，不把「未命中」當作安全保證。

聊天分成一起釐清、AI 情緒支持與法律求助。法律步驟採已核對的一般資訊，不讓模型自由生成法條、期限、電話或個案法律結論；附警政署、法律扶助基金會與衛福部官方來源。未知或其他司法管轄區先詢問所在地。網站不冒稱律師／心理師、不代為報案、不保證追回。明確立即危險的固定安全支持優先於 AI 額度與一般對話上限。

公開服務與下方出金 Sandbox 完全分開：`sentinel.public_app:app` 在 localhost 8766 埠，由 nginx 僅代理 `/chainguard/`；不暴露出金案件、報告、人工審核或簽章私鑰。原出金介面仍在 localhost 8765。

會話使用 Secure／HttpOnly／SameSite Strict Cookie，以記憶體隔離，一小時後失效、過期內容每分鐘自動清理。可清除或下載本次私人會話；不登入、不寫入出金案件 SQLite。公開 Threads 案件快照另外保存七天，不含網站私人聊天；持有案件連結者可讀取原文與查核結果。輸入文字送交 Agicto，URL／地址送交 GoPlus；供應商依其資料政策處理，請使用已去識別化的內容。

部署檔在 `deploy/`：

- `chainguard-public.service`：systemd 自動啟動與故障重啟，DynamicUser、唯讀檔案系統、禁止讀取 `.env`／`.data`，記憶體上限 512 MB。
- `/etc/chainguard-public.env`：root-only 的公開服務憑證副本，只含 Agicto 與 GoPlus 設定，不含 Threads 憑證。修改 `.env` 後，管理者需同步此檔再重啟公開服務；勿把此檔放進版本控制。
- `chainguard-locations.conf` 與 `chainguard-limits.conf`：nginx 路由及用量限制。原站設定備份位於 gitignored `deploy/backups/`。
- 公開服務預設最多 200 次互動／UTC 日、每 IP 每小時 40 次分析／聊天、3 筆同時執行。這是單一程序展示額度，重啟會歸零；正式營運應改用持久化配額與監控。

```bash
systemctl status chainguard-public
systemctl restart chainguard-public
nginx -t
```

公開網站測試：

```bash
cd frontend
npx playwright test --config playwright.public.config.js
```

此測試直接使用正式 HTTPS 網址、真實 Agicto／GoPlus，會消耗少量展示額度。部署與驗證詳見工作紀錄的 `public-site-plan.md` 及 `verification/public-site-verification.md`。

## Threads 自動回覆（已啟動）

帳號為 `@chainguard_demo`；2026-12-06 使用者更新 Token 後，帳號、五項必要 scope 及 Mentions 實際端點檢查均通過。`chainguard-threads.service` 已啟動並設為開機啟動，首次處理起點為 2026-12-06 14:50 UTC 之後的新提及。當時 Token 剩餘有效期約 60 天。已於 2026-12-06 完成真實「提及 → 原文取得 → 風險分析 → 自動回覆」驗證。

```bash
uv run python -m sentinel.threads_bot --check
```

部署使用 root-only `/etc/chainguard-threads.env` 注入 Threads Token、機器人名稱、Agicto 與 GoPlus 設定，systemd 定義見 `deploy/chainguard-threads.service`。該憑證檔與公開網站服務的憑證分開，不公開 Threads Token。過期時須重新整理／授權並同步憑證副本；預檢失敗會停止啟動。狀態資料位於 `/var/lib/chainguard-threads/`，不可隨意刪除，否則會遺失去重紀錄。

啟用後每 60 秒輪詢標記，使用首次啟動後的提及，避免回覆舊測試貼文。從標記留言的 `root_post` 取得原文，分析後回覆該留言；讀不到原文或只有圖片時會說明限制。回覆會顯示 GoPlus 地址查詢狀態，底部為「繼續這次查核」及依地址／話術選擇的下一步，連至 `https://panoviz.xyz/chainguard/#case=<隨機案件識別碼>`。網址不含原文、地址或完整對話。網站載入既有查核快照、原文、地址、已知風險、查詢時間與待查項目，直接用對應的開場接續聊天；不會在點擊時重新消耗分析額度。重新開啟同一案件會保留該訪客的私人對話，其他訪客只會取得公開快照。

SQLite 保存提及 ID、處理狀態、待發回覆及發布 ID，跨重啟去重，每 UTC 日預設最多 30 次新任務；對建立／發布結果不確定的請求保留人工檢查狀態，不自動重送。部署採單一工作程序及檔案鎖。標準存取仍只讀得到 App 測試人員發出的公開提及，一般使用者需要 Meta 進階權限。

## Threads 串文追問

同一位使用者在同一原始串文再次 `@chainguard_demo`，會沿用七天內已發布的公開對話與有效查核快照，直接回答最新問題。例如「我可以告他嗎？」會進入一般法律求助資訊；所在地未確認時先詢問，不直接套用台灣制度。情緒相關追問會使用支持模式。不同使用者或不同原始串文的歷史分開處理，網站的私人聊天不會回流到 Threads。

一般追問不重跑原始分析；提供新地址／連結或要求重查時才重新查詢。新線索優先於原文線索，即使原文只有圖片或無法取得，也可檢查公開追問提供的地址／網址。每次最多兩個地址、三個連結，超出的範圍列為資料缺口。這項更新不新增即時聊天查鏈工具，也不保證錢包安全。

提及依來源時間排序，同一對話的前一則回覆仍待發布時，下一則會等待。已發布或結果不確定的回覆仍遵守去重策略，不重發。新回覆的案件連結包含有界的公開對話快照；網站標示「Threads 上的提問／公開回覆」，接著的新訊息只留在訪客自己的私人會話。機器人仍使用 Mentions API 輪詢；追問時請明確標記機器人。

## 公開案件接續與部署

`sentinel/handoffs.py` 將公開貼文的不可變查核快照保留七天，SQLite 只儲存隨機 256-bit 案件識別碼的雜湊；機器人的私有去重紀錄保存原始識別碼以便維運。案件識別碼放在 URL fragment，不進入網頁／反向代理的請求網址。網站透過有來源檢查與頻率限制的 `POST /api/continue` 載入，不提供案件列表。失效或不存在的連結不會覆蓋現有會話。

快照只包含公開原文、查核結果與待查事項；不包含網站的私人聊天。清除會話只刪除當前私人會話，不刪除公開快照；快照七天後不可讀取，每分鐘清理過期資料。網站不把快照當成即時結果；GoPlus 的 chain ID 是供應商查詢範圍，實際轉帳鏈仍需確認。聊天模型會收到原文、地址情報與待查項目，但不能聲稱自行完成新的即時鏈上查詢。

兩個服務透過專用群組共用 `/var/lib/chainguard-handoffs/cases.sqlite3`，與出金資料庫、簽章私鑰完全分離。首次部署先建立群組與目錄，再安裝更新後的 systemd units：

```bash
groupadd --system chainguard-handoffs
install -d -o root -g chainguard-handoffs -m 2770 /var/lib/chainguard-handoffs
install -m 0644 deploy/chainguard-public.service /etc/systemd/system/
install -m 0644 deploy/chainguard-threads.service /etc/systemd/system/
systemctl daemon-reload
systemctl restart chainguard-public chainguard-threads
```

若群組已存在，略過 `groupadd`。服務設定 `HANDOFF_DB_PATH`、`SupplementaryGroups`、`ReadWritePaths`；目錄為 2770、資料庫為 0660，其他使用者無法讀取。既有去重資料庫會自動新增 `handoff_id` 欄位，不會重發先前已發布的回覆。更新前的 Threads 回覆仍維持原網址；新回覆使用案件連結。

## 啟動

需要 Python 3.12、uv、Node.js 22。此工作環境已建立 `.venv`，也在 `.tools` 安裝專案專用 uv；未安裝全域 uv 時，可用 `PYTHONPATH=.tools python3 -m uv` 代替下列 `uv`。

```bash
uv sync --locked
cd frontend
npm ci
npm run build
cd ..
uv run uvicorn sentinel.main:app --host 127.0.0.1 --port 8765 --no-access-log
```

開啟 <http://127.0.0.1:8765>；API 文件在 <http://127.0.0.1:8765/docs>。若透過遠端 VS Code 開發，請轉送伺服器的 8765 埠，再開啟轉送後的本機網址。

`.env` 是伺服器私密設定，範例見 `.env.example`。目前已在使用者授權下沿用貪吃狗的 Agicto 有效設定，未修改貪吃狗專案。設定變更後需重啟本服務。

## 五分鐘展示

1. 點「情境 A：正常出金」：5,000 USDT、熟悉地址、一般行為，顯示低風險與一般審核。
2. 點「情境 B：可疑出金」：同樣 5,000 USDT，新帳戶、首次出金、陌生地址與短時入金觸發高風險。
3. 在「動態關懷」點「測試假投資情境」並送出。Agicto 分析使用者語境，回覆關懷問題及具有原文依據的訊號。有效模型結果可排除當次規則的否定語境誤判；先前已記錄訊號保留，由人員判斷是否適用。
4. 在「人工複核」填寫人員與理由，選擇模擬放行、暫緩或轉交。關懷不能取消人工轉交；完成放行／暫緩後不能再修改。
5. 在「證據與驗證」點「驗證報告」、「竄改測試」，再下載 JSON。可透過「驗證匯入報告」重新核驗下載檔。

兩種快捷情境的地址與鏈上情報都是明確標記的 **模擬快照**，不呼叫 GoPlus 或 RPC；關懷仍會使用已設定的真實模型服務。若模型不可用，回覆顯示「規則式備援／非 AI」，不冒稱模型生成。

「新增模擬出金」使用實際 GoPlus／BNB JSON-RPC 查詢。只提供公開地址即可，不需要錢包連線、私鑰或助記詞。供應商 timeout、HTTP／業務錯誤、無效 JSON、缺少風險欄位或鏈 ID 錯誤都會保留資料缺口並要求人工複核，不會降成安全。

## 實作範圍

| P0 | 實作 |
| --- | --- |
| 模擬出金及兩種情境 | React 介面、案件佇列、5,000 USDT 對照情境與自訂地址 |
| 帳戶行為風險 | 可重現規則、原因、分數、policy version；金額以 Decimal 處理 |
| 單鏈地址查詢 | BNB Chain ID 56；GoPlus 標籤與原始回應，RPC 區塊／餘額／送出交易數 |
| AI 動態關懷 | Agicto OpenAI-compatible API；結構化訊號、原文引用、模型標示、失敗備援 |
| 政策與人工複核 | 一般審核／待關懷／人工複核；審核者、理由與時間紀錄 |
| 可驗證稽核 | SHA-256 hash chain、Ed25519 head＋事件數簽章、快照一致性、報告匯出及竄改測試 |

本版不執行真實出金。P1 的 ZKP／金流圖、P2 的正式交易所、LINE 整合及 Threads 常駐自動回覆均未納入。本次不是在 Threads 上部署完整防詐 Bot；先前 Threads 帳號的驗證設定仍保留於 `.env`。

## 稽核信任邊界

每次狀態更新保存工具結果、關懷輸入、模型與政策版本、人工處置及案件快照。Ed25519 簽署案件 ID、事件數和最後雜湊；伺服器使用自身固定公鑰驗證，不接受報告自帶的其他信任公鑰。能偵測內容變造、刪尾、替換簽章公鑰及案件投影不一致。

私鑰位於 `.data/audit-key.pem`（0600）；SQLite 位於 `.data/cases.sqlite3`，資料目錄權限為 0700。請一併備份，私鑰遺失後不能驗證舊資料。不要刪除 `.data` 當成一般快取。

驗證不能證明原始情報真實、帳號確實受騙、未記錄事件不存在，或匯入的舊報告就是最新版本；本版也沒有外部可信時間／公鏈承諾。本機簽章者若遭入侵可產生新簽章。風險門檻僅供展示，未經正式校準。

## 設定與本機存取

- GoPlus：`GO_PLUS_LAB_API_KEY`、`GO_PLUS_LAB_APP_SECRET`。取 Token 使用 GoPlus 規定的 SHA-1 協定簽名，不是本系統的稽核簽章。處理回傳 Token 自帶 `Bearer` 的情況。
- Agicto：`AGICTO_API_KEY`、`AGICTO_BASE_URL`、`AGICTO_CHAT_MODEL`、`AGICTO_REASONING_EFFORT`。亦支援 `LLM_API_KEY`／`LLM_BASE_URL`／`LLM_MODEL` 作為未提供 Agicto 設定時的替代。
- RPC：`BNB_RPC_URL`。僅讀取 chain ID、區塊、餘額與 nonce，不簽署或廣播交易。
- 目前是本機單一審核者 Sandbox，沒有正式使用者登入／角色授權。審核者名稱由操作人填寫，不是已認證的身分。
- API 預設限制 localhost Host，阻擋跨來源寫入，請求上限 512 KB。不要直接公開此服務；若要公開，需要先補登入、角色權限、反向代理與用量限制。`DEMO_ALLOWED_HOSTS` 只增加 Host，不提供登入保護。
- 模型只接收關懷對話，不傳送 App Secret、GoPlus Key 或 Threads Token；對話仍會送至你設定的模型服務。請使用模擬內容。

## 測試

```bash
uv run pytest --cov=sentinel --cov-report=term-missing --cov-fail-under=80 -q
uv run ruff check sentinel tests
uv run ruff format --check sentinel tests
cd frontend
npm run build
npx playwright install chromium
npm run test:e2e
```

後端測試使用 MockTransport／規則式備援，不依賴即時服務。瀏覽器 E2E 需先啟動 8765 服務；若 `.env` 已設定模型，E2E 會進行一次真實模型請求並在 `.data` 新增展示案件。

GoPlus、Agicto 與 BNB RPC 的實際連線測試結果與截圖保存在 `aidlc/spaces/default/intents/261206-chainguard-mvp/verification/`。使用者已要求「強制推進」，此版直接實作；AI-DLC 的 19 個階段未假記為已完成／已核准。
