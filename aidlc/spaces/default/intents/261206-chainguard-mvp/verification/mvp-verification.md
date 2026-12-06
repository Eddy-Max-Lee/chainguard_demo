# MVP 驗證紀錄

日期：2026-12-06（UTC）。範圍：使用者指定 HackMD 產品藍圖的六項 P0。使用者要求「強制推進」，本次直接實作與驗證；本紀錄不代表 AI-DLC 19 個階段已全部核准。

## 實作與結果

| 項目 | 驗證 |
| --- | --- |
| 正常／可疑出金 | 同為 5,000 USDT；正常低風險，可疑行為累積 85 分／高風險 |
| 行為規則 | 首次出金、帳戶未滿 7 天、陌生地址、短時入金後出金、超過歷史平均 3 倍；Decimal 金額與輸入驗證 |
| 地址情報 | 真實 GoPlus 取 Token code=1，BNB address_security code=1；正規化 Token 自帶 Bearer 前綴 |
| 單鏈查詢 | 真實 BNB RPC chain ID=56，查詢區塊、餘額與送出交易數成功；即時案件 `086fb85c-4215-474c-8204-2194711dcc68` 的兩個來源均為 ok |
| AI 關懷 | 真實 Agicto `Doubao-lite-32k` 呼叫成功，mode=llm，擷取 advance_fee、guaranteed_returns、stranger；不公開憑證 |
| 人工處置 | 放行、暫緩、轉交與理由留存；終態拒絕後續寫入；人工轉交不被關懷降級 |
| 可驗證報告 | 事件鏈、Ed25519 簽章及案件快照核驗通過；修改內容、刪尾、更換公鑰、快照不一致均拒絕 |

## 自動化驗證

- `uv run pytest --cov=sentinel --cov-report=term-missing --cov-fail-under=80 -q`：**26 passed，覆蓋率 95.70%**。
- `uv run ruff check sentinel tests`：通過。
- `uv run ruff format --check sentinel tests`：14 個檔案格式符合。
- `npm run build`：成功，Vite production bundle 已產生。
- `npm run test:e2e`：**2 passed**。完整流程涵蓋正常／可疑情境、關懷、暫緩、稽核通過、竄改驗證失敗及 JSON 下載；手機 390px 畫面可操作且無水平溢出。
- `/` 與 `/api/health`：HTTP 200。
- 憑證掃描：Python 原始碼、前端原始碼／建置 JS、README、環境範例中未發現 `.env` 的實際 Key、Secret 或 Token 值。
- `.env` 及簽章私鑰檔權限：0600。

後端執行環境有一則 Starlette TestClient 的 httpx 棄用提示；瀏覽器測試環境有 NO_COLOR／FORCE_COLOR 衝突提示。兩者均不影響測試結果，未隱藏警告。

## 獨立檢查與修正

獨立檢查發現：有效模型結果無法排除當次 regex 否定語境誤判、人工轉交可被後續關懷降級、GoPlus 格式錯誤可能造成未處理例外。三項皆先以回歸測試重現失敗，再修正並通過完整測試。

目前有效模型結果採用受限訊號名稱與使用者原文引用，排除當次 regex 猜測；先前已記錄的訊號仍保留供人工判斷。規則式備援只能提供有限的否定語境處理，畫面會明確標示未由 AI 生成。

## 畫面證據

- [桌面風險總覽](dashboard.png)
- [稽核與竄改驗證](audit.png)
- [手機畫面](mobile.png)

## 操作與限制

服務：`http://127.0.0.1:8765`。遠端 IDE 請轉送 8765 埠。操作與重啟方式見專案根目錄 README。

這是單一本機審核者 Sandbox，人工名稱不是經登入驗證的身分；所有出金都不移轉真實資產。示範情境使用標記的模擬快照；自訂出金採真實情報。P1／P2、Threads 常駐 Bot、公開部署未實作。

稽核使用本機簽章與時間，未使用可信時間、鏈上承諾或 ZKP。驗證不代表情報真實、全域紀錄完整、報告一定是最新版，或使用者確實受騙。
