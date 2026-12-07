<p align="center">
  <img src="docs/assets/chainguard-banner.svg" alt="ChainGuard — Pause. Verify. Continue." width="100%" />
</p>

<p align="center">
  <a href="https://panoviz.xyz/chainguard/"><img src="https://img.shields.io/badge/Live_Demo-panoviz.xyz-26544A?style=flat-square" alt="Live Demo" /></a>
  <a href="https://www.threads.com/@chainguard_demo"><img src="https://img.shields.io/badge/Threads-%40chainguard__demo-111111?style=flat-square&amp;logo=threads" alt="Threads @chainguard_demo" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&amp;logo=python&amp;logoColor=white" alt="Python 3.11+" /></a>
  <a href="aidlc/spaces/default/intents/261206-chainguard-mvp/verification/threads-conversation-verification.md"><img src="https://img.shields.io/badge/Python_tests-76_passed-3C7956?style=flat-square" alt="76 Python tests passed in recorded verification" /></a>
  <a href="aidlc/spaces/default/intents/261206-chainguard-mvp/verification/threads-conversation-verification.md"><img src="https://img.shields.io/badge/Browser_tests-7_passed-3C7956?style=flat-square" alt="7 browser tests passed in recorded verification" /></a>
  <a href="docs/evidence/demo-receipt.json"><img src="https://img.shields.io/badge/Audit-Ed25519_%2B_SHA--256-B39759?style=flat-square" alt="Ed25519 and SHA-256 verifiable audit receipt" /></a>
</p>

<h1 align="center">ChainGuard Sentinel</h1>
<p align="center"><strong>從一則可疑貼文，接續到有依據的查核與支持。</strong></p>
<p align="center">Threads 公開查核 · 地址風險情報 · 多輪對話 · 私人支持 · 可驗證稽核</p>
<p align="center">
  <a href="https://panoviz.xyz/chainguard/">體驗網站</a> ·
  <a href="https://www.threads.com/@chainguard_demo">查看機器人</a> ·
  <a href="#threads-使用方式">Threads 用法</a> ·
  <a href="#驗證證據與稽核收據">驗證證據</a> ·
  <a href="#快速開始">快速開始</a>
</p>

## 專案簡介

ChainGuard 是金融與 Web3 詐騙風險初篩 MVP。使用者在 Threads 標記機器人，或在網站貼上內容，即可取得文字風險訊號、GoPlus 網址與地址情報，再接續討論證據保存、一般法律求助與情緒支持。

查核結果會保留來源、狀態與資料缺口。公開串文的追問會沿用先前背景；點選「繼續這次查核」後，網站帶入原文、地址、已知風險與公開對話，使用者不必重新描述。

專案另包含交易所出金前介入的 **B2B Sandbox**，展示行為風險、AI 關懷、人工複核與可驗證稽核；不執行真實出金。

| 入口 | 適合用途 | 狀態 |
| --- | --- | --- |
| [Threads：@chainguard_demo](https://www.threads.com/@chainguard_demo) | 公開貼文查核、同串追問、導向深入協助 | 已完成真實標記至發布回覆驗證；可服務範圍受 Meta 授權限制 |
| [公開網站](https://panoviz.xyz/chainguard/) | 貼文／連結初篩、案件接續、私人聊天 | 已部署，與出金 Sandbox 隔離 |
| 本機 B2B Sandbox | 模擬出金、風險介入、人工複核、簽章報告 | 僅供本機展示，未提供正式身分與角色授權 |

> 這是風險初篩與支持工具，不是犯罪認定或安全保證。圖片僅支援OCR文字辨識；LINE整合、圖片真偽判斷、真實資金轉移及跨鏈完整追蹤尚未實作。

## 圖片文字辨識（OCR）

網站可上傳或在內容欄貼上單張 PNG、JPEG、WebP 靜態圖片（4 MiB、六百萬像素內），勾同意後按「辨識圖片文字」。辨識文字會加入可編輯內容欄，**請逐字核對錢包、帳號、數字，再按「開始查核」**；不會自動送出分析。文字放不下時提供可複製的辨識內容，截短會標明。

OCR 使用本機 Tesseract 的繁中／簡中／英文模型，不需新增 API key，原圖不寫入案件或知識庫。僅辨識文字快取24小時，真正送出的查核文字仍依七天保存政策。Nginx 圖片端點關閉 request buffering，避免原圖請求寫入代理暫存檔；其他 API 保留32KB限制。

Threads 機器人會嘗試取得原文的 `media_url`／輪播 `children`，最多辨識三張可存取圖片，將文字與原文一起查核。只從官方API提供的 Meta CDN HTTPS 圖片讀取，不繞過私人帳號或權限。拿不到圖片、未支援格式或圖片過長會明示缺口；輪播文字按圖片分配分析額度，不把未涵蓋部分說成完整查核。公開案件可接續 OCR 摘要與原文。

這是文字辨識，不是圖片真偽鑑定、QR碼解碼、網站截圖服務或影片分析。只貼 Threads 網址到網站，仍不保證可讀取原貼文圖片；可直接上傳或貼上截圖。模糊文字與 `0/O`、`1/l` 等字元可能辨識錯誤。

本機／部署依賴：

```sh
sudo apt-get install tesseract-ocr tesseract-ocr-chi-tra tesseract-ocr-chi-sim
python -m pip install -e .
tesseract --list-langs
```

需包含 `chi_tra`、`chi_sim`、`eng`；`GET /chainguard/api/health` 的 `ocr_available` 表示本機辨識可用。`POST /chainguard/api/ocr` 接受 `{ "image": "data:image/png;base64,...", "consent": true }`，需要同源會話；單次辨識限流且只允許一個並行工作。更新 Nginx 時使用本專案的 [locations](deploy/chainguard-locations.conf) 與 [limits](deploy/chainguard-limits.conf)，圖片端點限制6MB，勿直接套用文字端點32KB。

圖片OCR的 [驗收與真實辨識紀錄](aidlc/spaces/default/intents/261206-chainguard-mvp/image-ocr-20261207/acceptance.md) 包含合成測試圖片、公開上傳與已知限制。

## 手冊版介面與社群查帳號

公開網站已移植新版米白／橄欖綠手冊介面、Open Peeps 插圖與 Google Fonts 的 Noto Serif TC。風險摘要、手法階段與行動建議直接呈現；原有事實查核、綜合總結、快取及供應商查詢時間，保留在預設收合的「詳細查核與資料來源」。Threads 案件與公私對話來源照常延續。

| 功能 | 行為與邊界 |
| --- | --- |
| 查帳號 | 一次查詢一個 LINE ID、社群帳號、電話、銀行帳號、錢包或網址；模糊輸入可手動指定類型，不呼叫 LLM |
| 供應商情報 | 網址與支援的 EVM 地址查詢 GoPlus 並沿用既有快取；地址查詢範圍目前為 BNB Chain，不推定實際轉帳鏈。未支援鏈會明確標示，不提供無依據的 0–100 分數 |
| 官方公告 | 尚未接入官方資料匯入；明確顯示「尚未串接」，不將無資料說成官方查無紀錄 |
| 回報 | 伺服器驗證本次會話的高風險案件及原文實體；同瀏覽器對同實體去重。三則起顯示未經查證的有效回報則數，不宣稱不同人數或官方認定 |
| 申訴 | 提交說明與選填聯絡 Email，取得不透明追蹤碼查詢待審／已復核狀態。不自動寄信、不承諾回覆時間，也不因任何匿名申訴就立即下架 |
| 人工審核 | 本機後台 `http://127.0.0.1:8765` →「回報與申訴」；可保留／撤除回報、接受／駁回申訴，必填審核依據。申訴成立暫停公開該實體回報次數 |

社群回報與申訴採 AES-GCM 加密、HMAC 索引，保存三十天；與七天查核知識庫、暫時的私人聊天分開。瀏覽器簽章 Cookie 用於去重，不是真實身份驗證；清除 Cookie 或更換瀏覽器仍可能產生不同識別，因此不以「人數」呈現。公開接口有會話、同源與頻率限制，管理清單只供 loopback 後台存取。

`COMMUNITY_DB_PATH` 可覆寫社群資料庫路徑，預設位於 `ANALYSIS_DB_PATH` 的同一資料夾。部署範例使用 `/var/lib/chainguard-handoffs/community.sqlite3`；相鄰的 `.key` 是加密金鑰，備份與還原需一起保存並限制存取，遺失金鑰不能解密。Google Fonts 精確放行 `fonts.googleapis.com`（樣式）與 `fonts.gstatic.com`（字型）；其他來源邊界保留。

<details>
<summary>查看手冊版網站畫面</summary>

![手冊版公開網站](aidlc/spaces/default/intents/261206-chainguard-mvp/handbook-port-20261207/public-desktop.png)

</details>

新版移植與回報流程的 [驗收紀錄](aidlc/spaces/default/intents/261206-chainguard-mvp/handbook-port-20261207/acceptance.md) 包含來源、行為邊界與測試命令。

## 查核知識庫與 Level 4 關聯調查

本次改版依 [UX 交付說明](aidlc/spaces/default/intents/261206-chainguard-mvp/ux-registry-20261207/HANDOFF.md) 實作四段詐騙手法提示、緊急行動、未付款／已付款分流、可閱讀的 UTF-8 BOM TXT 報告、就近錯誤與清除確認。原有地址辨識、事實查核、Threads 接續與私人聊天保留。

**後台位置：** 本機 `http://127.0.0.1:8765` →「查核紀錄」／「關聯調查」。伺服器使用者可透過 VS Code／SSH 轉發 8765。管理介面、紀錄與圖譜 API 不由公開網站提供。

| 能力 | 實作方式 |
| --- | --- |
| 查核紀錄 | 貼文原文與摘要、帳號、錢包、外聯網址，保留來源、真正查核時間與命中次數；保存七天，私人聊天不入庫 |
| 節省 API | 完全相同的內容與設定可重用有效完整結果；不同貼文仍分析新內容，成功的地址／網址／公開文字模型情報可分項重用 |
| 單一線索查詢 | 已知錢包、網址或帳號單獨輸入時，直接回應有效歷史情報；帳號僅顯示曾被觀測的中性紀錄 |
| 時效 | 未命中標籤的地址／網址快取 15 分鐘，命中風險標籤 24 小時，文字模型結果 1 小時；完整結果不超過其分項有效期限 |
| Level 4 | 不同來源作者共用錢包、精確網域、網址或具體頻道時形成關聯；點選節點可查看原貼文、供應商、標籤、範圍與歷史查詢時間 |
| 具體導流入口 | Telegram 頻道不同訊息可歸到同頻道；不同頻道、不同邀請碼不混同。一般平台主網域不視為同一詐騙網絡 |

帳號關係目前以有可回溯作者資料的 Threads 來源為主；僅在文章中提到某個帳號不代表該帳號是作者，也不推定錢包所有權或跨平台同人。共用線索不等於犯罪認定；紅色僅表示歷史供應商風險標籤，資料截斷與缺口會標示。

<details>
<summary>查看關聯圖譜畫面（合成驗收資料，非真實帳號或供應商回應）</summary>

![關聯調查：合成驗收資料，非真實帳號或供應商回應](aidlc/spaces/default/intents/261206-chainguard-mvp/ux-registry-20261207/screenshots/network-desktop.png)

</details>

**[逐項驗收報告](aidlc/spaces/default/intents/261206-chainguard-mvp/ux-registry-20261207/acceptance.md)** · [手機圖譜清單](aidlc/spaces/default/intents/261206-chainguard-mvp/ux-registry-20261207/screenshots/network-mobile.png) · [新版手機查核畫面](aidlc/spaces/default/intents/261206-chainguard-mvp/ux-registry-20261207/screenshots/public-mobile.png)

## Demo 畫面

[![ChainGuard 公開網站：文字查核、風險摘要與私人支持](docs/assets/product-web.png)](https://panoviz.xyz/chainguard/)

<details>
<summary><strong>展開 B2B 出金 Sandbox 與稽核驗證畫面</strong></summary>

**模擬出金與風險介入**

![B2B Sandbox](aidlc/spaces/default/intents/261206-chainguard-mvp/verification/dashboard.png)

**證據與驗證**

![稽核驗證介面](aidlc/spaces/default/intents/261206-chainguard-mvp/verification/audit.png)

</details>

## Threads 使用方式

### 1. 在公開貼文下標記機器人

```text
@chainguard_demo 幫我分析一下
```

機器人每約 60 秒輪詢提及，嘗試取得原始貼文，回覆該標記留言。初篩會顯示文字風險、GoPlus 地址查詢狀態與案件接續連結；分析及 Meta 發布處理仍需額外時間。

原文含 EVM 地址時，最多查詢兩個地址，GoPlus 查詢範圍目前為 **BNB Chain，chain ID 56**；最多查詢三個網址。超出數量、供應商失敗或原文不可讀，都會保留資料缺口。只有圖片時不會聲稱已分析圖片。

### 2. 同一串直接追問

```text
@chainguard_demo 我可以告他嗎？
@chainguard_demo 我在台灣
@chainguard_demo 我已經轉帳了，下一步怎麼辦？
```

同一位使用者、同一原始串文，會沿用七天內已發布的公開對話與有效查核快照。法律、情緒與一般查核問題走對應流程；所在地未知時先詢問。不同使用者與不同串文的對話分開處理。

一般追問不重新執行相同初篩；提供新地址／網址或要求重查時才更新情報，新線索優先查詢。即使原文無法讀取，仍可檢查追問提供的文字線索。聊天模型本身不能執行新的即時鏈上查詢。

### 3. 點選「繼續這次查核」

| Threads 回覆 | 網站接續 |
| --- | --- |
| 「接著查這個地址，確認轉帳風險 →」 | 帶入原文、地址、風險標籤、查詢狀態與待查項目 |
| 「接著整理證據與求助步驟 →」 | 帶入這段已公開的提問與回覆，接著討論下一步 |
| 網址只有 `#case=<隨機識別碼>` | 案件由伺服器載入，原文、地址與完整對話不放在網址中 |

公開案件連結有效七天，持有連結者可讀取公開快照。網站會標示哪些是 Threads 上的公開對話；網站新增的私人聊天不會回傳 Threads，也不會分享給其他訪客。

### 測試帳號與權限

開發／標準存取階段，**請先使用 App 已授權的公開 Threads 測試帳號**驗證。第三方原文是否可讀、一般使用者的提及是否可取得，仍取決於 Meta App 的實際存取權限與審核結果；不要求所有公開原文作者一律加入測試人員。

基本操作順序：在 Meta App 新增 Threads 測試人員 → 該帳號接受邀請 → 產生包含必要 scopes 的使用者 Token → 執行唯讀預檢 → 用另一個可存取的測試帳號發出新標記。

排查時先確認：標記的是 `@chainguard_demo`、帳號為公開、提及在 worker 首次啟動之後、Token 屬於正確帳號且權限有效。原文讀取失敗可改在網站貼上文字。成功回覆的舊提及不會因重新啟動而重發。

## 驗證證據與稽核收據

下列徽章對應 **2026-12-06、版本 [53e06d5](https://github.com/Eddy-Max-Lee/chainguard_demo/commit/53e06d5) 的已記錄驗證**，不是持續執行的 CI 狀態，也不是第三方認證。

| 驗證層 | 已確認項目 | 證據 |
| --- | --- | --- |
| 真實 Threads 路徑 | 偵測提及 → 取得原文 → 地址與文字查核 → 發布回覆 | [已發布的機器人回覆](https://www.threads.com/@chainguard_demo/post/DgnPfs9mfWa) |
| 後端行為 | 76 項通過；去重、重啟、追問、順序、司法管轄區與新線索優先 | [對話驗證紀錄](aidlc/spaces/default/intents/261206-chainguard-mvp/verification/threads-conversation-verification.md) |
| 瀏覽器 | 7 項通過；公開對話接續、私人會話隔離、清除、手機版 | [測試案例](frontend/public-e2e/public.spec.js) |
| 案件接續 | 真實 HTTPS 載入、帶背景聊天、重開保留、不同訪客隔離 | [接續驗證紀錄](aidlc/spaces/default/intents/261206-chainguard-mvp/verification/continuation-verification.md) |
| 稽核完整性 | SHA-256 事件鏈、Ed25519 簽章、案件快照一致性 | [驗證程式](sentinel/audit.py) · [防竄改測試](tests/test_audit.py) |

### 可下載、可驗簽的展示收據

**[收據 JSON](docs/evidence/demo-receipt.json) · [固定的展示公鑰](docs/evidence/demo-public-key.txt) · [驗證器](scripts/verify_demo_receipt.py)**

此範例使用虛構案件與專用的臨時簽章金鑰產生；只發布收據與公鑰，範例私鑰已刪除，不使用正式服務私鑰。

```bash
uv run python -m scripts.verify_demo_receipt
```

預期輸出：`PASS: SHA-256 event chain, case snapshot, and pinned Ed25519 signature verified.`

驗證器會以 repo 內的固定展示公鑰為信任錨，檢查事件順序、前一雜湊、事件數、簽章與案件投影。修改案件金額或事件內容後會驗證失敗。正式 Sandbox 使用自己的固定伺服器公鑰，不能用展示收據替代正式簽章。

簽章證明紀錄在該信任錨下的完整性，不能證明原始情報真實或地址確實涉及犯罪；本版沒有外部可信時間或公鏈承諾。正式資料位於 `.data/cases.sqlite3` 與 `.data/audit-key.pem`，請連同信任公鑰妥善備份，勿當成快取刪除。

## 系統架構

```mermaid
flowchart TB
  U["使用者標記或追問"] --> T["Threads Mentions API"]
  T --> B["Threads Worker"]
  B --> E["共用查核引擎"]
  E --> A["Agicto：文字與支持"]
  E --> G["GoPlus：網址與 BNB 地址"]
  B --> R["回覆最新問題與案件連結"]
  B --> S[("公開快照：7 天")]
  R --> W["公開網站"]
  W --> S
  W --> P["獨立私人會話：1 小時"]
  P --> E
  X["本機出金 Sandbox"] --> H["政策與人工複核"]
  H --> V["SHA-256 事件鏈與 Ed25519 收據"]
  classDef entry fill:#edf3ed,stroke:#26544a,color:#173b30
  classDef proof fill:#fbf4df,stroke:#ae8c48,color:#594623
  class U,R,W,P entry
  class S,V proof
```

圖中文字版：Threads Worker 接收公開提及與追問，查核引擎呼叫 Agicto／GoPlus，產生公開回覆與七天案件快照；網站讀取快照後建立各自隔離的私人會話。出金 Sandbox 的政策、人工審核與稽核儲存則另行隔離。

```mermaid
sequenceDiagram
  participant U as 使用者
  participant T as Threads Worker
  participant E as 查核與支持引擎
  participant S as 公開案件快照
  participant W as 網站私人會話
  U->>T: 標記機器人，請求分析
  T->>E: 原文、地址與網址
  E-->>T: 風險、來源、資料缺口
  T->>S: 保存查核結果
  T-->>U: 初篩與案件連結
  U->>T: 同串追問「我可以告他嗎？」
  T->>E: 最新問題、已發布對話與既有查核
  E-->>T: 回應當下問題
  T->>S: 保存新的公開對話快照
  T-->>U: 接續回答與案件連結
  U->>W: 開啟案件連結
  W->>S: 依識別碼載入
  S-->>W: 原文、查核與公開對話
  Note over W: 後續私人聊天只留在此訪客會話
```

時序圖文字版：先查核、再回答追問；每次新的公開回覆都建立對應快照。點入網站時載入已知內容，後續私人聊天不寫回公開串文。

## 快速開始

### 本機 B2B Sandbox

環境：Python 3.11+、uv、Node.js 22；目前部署與驗證使用 Python 3.12。請在專案根目錄執行：

```bash
git clone https://github.com/Eddy-Max-Lee/chainguard_demo.git
cd chainguard_demo
cp .env.example .env
chmod 600 .env
uv sync --locked
cd frontend
npm ci
npm run build
cd ..
uv run uvicorn sentinel.main:app --host 127.0.0.1 --port 8765 --no-access-log
```

編輯 `.env`，填入自己申請的模型／GoPlus 設定。開啟 `http://127.0.0.1:8765`，API 文件位於 `/docs`。此 Sandbox 沒有正式登入與角色授權，維持本機存取。

展示順序：正常／可疑出金對照 → 動態關懷 → 人工複核 → 驗證報告 → 修改報告再驗證。快捷情境的鏈上資料標示為模擬；自訂地址會使用已設定的 GoPlus／RPC，AI 不可用時顯示備援模式。

### Threads 唯讀預檢與輪詢

範本的值全部留空。除了供應商憑證，請在本機 `.env` 填入以下非敏感設定；`THREADS_BOT_USERNAME` 改為 Token 對應的帳號名稱：

```dotenv
THREADS_BOT_USERNAME=chainguard_demo
THREADS_DAILY_REPLY_LIMIT=30
PUBLIC_DAILY_AI_LIMIT=200
PUBLIC_COOKIE_PATH=/chainguard/
```


```bash
uv run python -m sentinel.threads_bot --check
# 預檢通過後啟動；會對符合範圍的新提及發出真實回覆。
uv run python -m sentinel.threads_bot
```

必要 scopes：`threads_basic`、`threads_manage_mentions`、`threads_content_publish`、`threads_manage_replies`、`threads_read_replies`。預檢會確認 Token、帳號、scopes 與實際 Mentions 端點；輪詢預設每 UTC 日最多 30 個新任務。

### 公開網站服務

入口為 `sentinel.public_app:app`，部署綁定 `127.0.0.1:8766`，由 nginx 透過 HTTPS 提供 `/chainguard/`。私人會話使用 Secure／HttpOnly／SameSite Strict Cookie；部署時請設定對應的 Cookie Path。

正式展示使用 [`deploy/`](deploy/) 的 systemd 與 nginx 設定，公開網站與 Threads Worker 各自使用 root-only 的 `/etc/chainguard-public.env`、`/etc/chainguard-threads.env`，不依賴服務直接讀取專案 `.env`。

首次部署先建立共用快照目錄，再安裝 units：

```bash
# 群組已存在時，略過 groupadd。
sudo groupadd --system chainguard-handoffs
sudo install -d -o root -g chainguard-handoffs -m 2770 /var/lib/chainguard-handoffs
sudo install -m 0644 deploy/chainguard-public.service /etc/systemd/system/
sudo install -m 0644 deploy/chainguard-threads.service /etc/systemd/system/
# 選用：既有 root-owned Sandbox 的本機管理服務。
sudo install -m 0644 deploy/chainguard-operator.service /etc/systemd/system/
# 由管理者另外建立上列兩個服務環境檔，權限 0600。
sudo systemctl daemon-reload
sudo systemctl enable --now chainguard-public chainguard-threads
```

`chainguard-operator.service` 讓既有本機 Sandbox 與圖譜在 8765 穩定運行；使用現有 root-owned `.env`／稽核資料，綁定 loopback、移除 capabilities、限制可寫目錄，且不信任 proxy headers。需要時先建立 `.data`（0700），再執行 `sudo systemctl enable --now chainguard-operator`。公開服務仍是獨立 DynamicUser。

三個服務以 `ANALYSIS_DB_PATH` 共用 `/var/lib/chainguard-handoffs/intelligence.sqlite3`，不要刪除此檔當成一般快取；正常開發未指定路徑時，入口預設共用 `.data/intelligence.sqlite3`。範例 unit 的工作目錄是 `/code/demo`，部署到其他路徑時須更新 `WorkingDirectory`、`ExecStart` 與 `InaccessiblePaths`。nginx 設定見 [locations](deploy/chainguard-locations.conf) 與 [limits](deploy/chainguard-limits.conf)。

## API 憑證與環境設定

`.env.example` **只有變數名稱，所有值留空**。`.env`、私鑰、服務環境檔、SQLite 與本機工具目錄均不提交。瀏覽器不會取得服務端 API Key。

| 服務 | 設定名稱 | 申請／管理入口 |
| --- | --- | --- |
| Threads 使用者 Token | `THREADS_ACCESS_TOKEN`、`THREADS_BOT_USERNAME` | [Meta Apps](https://developers.facebook.com/apps/) · [Threads API 文件](https://developers.facebook.com/docs/threads/) |
| Threads App／OAuth | `THREADS_APP_ID`、`THREADS_APP_SECRET`、`THREADS_OAUTH_CALLBACK_URL`、`THREADS_TOKEN_EXPIRES_AT` | Meta App 的 Threads 使用案例設定；已持有有效使用者 Token 的輪詢不需重新交換 callback |
| GoPlus | `GO_PLUS_LAB_API_KEY`、`GO_PLUS_LAB_APP_SECRET` | [GoPlus API Keys](https://console.gopluslabs.io/api-keys) |
| Agicto／相容模型服務 | `AGICTO_API_KEY`、`AGICTO_BASE_URL`、`AGICTO_CHAT_MODEL`、`AGICTO_REASONING_EFFORT` | 自有服務供應商控制台；Base URL 與模型名稱須自行設定 |
| 替代模型設定 | `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL` | 未提供 Agicto 設定時使用；相容 OpenAI Chat Completions |
| BNB RPC | `BNB_RPC_URL` | 自選 BNB Chain RPC，僅讀取鏈 ID、區塊、餘額與交易數 |
| 執行與額度 | `ANALYSIS_DB_PATH`、`COMMUNITY_DB_PATH`、`HANDOFF_DB_PATH`、`THREADS_DAILY_REPLY_LIMIT`、`PUBLIC_DAILY_AI_LIMIT`、`PUBLIC_COOKIE_PATH`、`DEMO_ALLOWED_HOSTS` | 依部署配置；不是使用者登入或角色權限 |

取得必要權限後若新增 scope，必須重新授權取得含該 scope 的 Token。Token 更新須同步至對應服務環境檔並重新啟動；保留 worker 狀態庫，避免遺失去重紀錄。不要把真實憑證放入 Issue、截圖或測試資料。

## 隱私與信任邊界

| 資料 | 儲存與範圍 |
| --- | --- |
| 查核輸入與結果 | 獨立查核知識庫七天；經同意的查核原文、情報與來源供重複比對，後台僅本機存取 |
| 公開 Threads 查核與對話快照 | 獨立 SQLite，七天有效；僅存識別碼雜湊，持有公開連結者可載入 |
| 網站私人會話 | 記憶體隔離，一小時後失效，每分鐘清理；重啟會清除，可自行下載／清除 |
| Worker 去重紀錄 | 私有 SQLite，保存提及、作者、提問、發布狀態與案件識別碼；重啟保留 |
| 出金 Sandbox | 獨立案件庫與簽章金鑰；不由公開網站 API 暴露 |
| 外部供應商 | 文字交給設定的模型服務，網址／地址交給 GoPlus；各供應商依自身政策處理 |

查詢失敗保留「未取得」，不推論為安全。原文包含指令時視為資料；AI 不可取代人工複核。法律回答採一般求助資訊與官方來源，不捏造法條、期限或保證追回；情緒支持不能取代心理專業與緊急服務。

目前不提供圖片內容分析、私人帳號／完整第三方留言讀取、一般使用者無限制存取或真實出金。公開服務預設每日 200 次 AI 互動、每 IP 每小時 40 次工作請求、3 筆同時處理；單程序展示額度重啟會歸零。

## 驗證指令

```bash
# 離線後端：mock 供應商，不需真實 API Key。
uv run pytest -q
uv run ruff check sentinel tests scripts
# 公鑰驗簽：不需服務端私鑰。
uv run python -m scripts.verify_demo_receipt
# UI 建置。
cd frontend
npm run build
# 公開 HTTPS E2E：會使用真實 Agicto／GoPlus 與少量展示額度。
npx playwright test --config playwright.public.config.js public.spec.js
# UX 交付驗收：Chromium 與 WebKit，含 1280／375px。
npx playwright install chromium webkit
npx playwright test --config playwright.ux.config.js
```

B2B UI 測試另使用 `npm run test:e2e`，需先啟動 8765 服務，且會新增展示案件。較早期驗證紀錄是當時狀態的快照；以本頁連結的多輪對話驗證紀錄及對應 commit 為準。

## 專案結構

```text
sentinel/
  threads_bot.py           # 發現提及、工作狀態、發布與去重
  threads_conversation.py  # 公開追問、話題、地區與回覆格式
  public_app.py            # 公開 API 與隔離的私人會話
  public_intelligence.py   # 文字、網址、地址與支持流程
  handoffs.py              # 有期限的公開案件快照
  main.py                 # 本機出金 Sandbox API
  audit.py                # SHA-256 事件鏈與 Ed25519 簽章
public_site/              # 公開網站
frontend/                 # B2B React UI 與 Playwright
scripts/                  # 可重現的展示收據驗證
deploy/                  # systemd 與 nginx 設定
docs/assets/             # README 視覺素材
docs/evidence/           # 合成收據與展示公鑰
```

產品原始規劃見 [HackMD](https://hackmd.io/@bGiLObk4R3SjMoT0EAUAyA/SydIgofeQg)；測試、部署與決策紀錄位於 [`aidlc/`](aidlc/spaces/default/intents/261206-chainguard-mvp/)。
