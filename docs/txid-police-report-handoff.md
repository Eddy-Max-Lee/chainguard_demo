# PR 交接：TxID 查證與報案資料 PDF

基準：`Eddy-Max-Lee/chainguard_demo` 的 `main`，commit `5e9556838deee13379f6c1364aa0ad11435096d8`。
分支：`haha0905/chainguard_demo` 的 `fix/txid-police-report`。

## 上一版與這一版

| 項目 | 上一版（基準 main） | 這一版 |
| --- | --- | --- |
| TxID 入口 | 放在「已經付錢」的建議第 2 點內 | 「開始查核」顯示結果後，在「回報這些帳號」後方的「整理報案資料」中，TxID 是第一個欄位；第 4 點連到表單 |
| 範例 | 需自行貼 TxID | 「使用範例 TxID（0.1 BNB）」一鍵填入；再按「查證並帶入」查詢既有 API |
| 報告 | 原本的查核報告偏向 AI 風險摘要、查核原文與純文字 | 瀏覽器產生 PDF，保留本人資料、BNB Chain 查證資料、報案準備清單與附件圖片 |
| 原始證據 | 文字欄位 | 可上傳 JPEG／PNG／WebP；圖片直接附在 PDF 後方，其他證據文字可選填 |
| 版面 | TxID 與報告分散 | 表單直接顯示，無額外展開操作；鏈上結果只顯示一次，報案欄位自動帶入 |

在本機試作期間也調整過方向：先前曾把 TxID 做成獨立區塊、顯示第二個「已從 BNB Chain 自動帶入」白框，並把 AI 摘要與檔名清單放進 PDF。這些都已移除；審查時請以本分支目前的整合表單與精簡 PDF 為準。

## 資料流程與界線

1. 網站使用既有 `POST /api/tx/lookup` 查詢 BNB Chain 交易；本 PR 沒有修改後端 API。
2. 查到的 TxID、接收地址、原生 BNB `value` 與鏈上確認時間會帶入對應表單欄位，PDF 將自動帶入值標為「待本人核對」。更換 TxID 會清除尚未被使用者改寫的舊帶入值。
3. 鏈上 `value` 只代表原生 BNB，不解析 BEP-20 代幣；成功執行不代表收款方安全、本人確實付款或款項可追回。
4. PDF 由 `public_site/report_pdf.js` 在瀏覽器內產生。表單文字與附件圖片不因下載而傳到本站伺服器。附件最多 6 張、每張 4 MiB、單張 1,200 萬像素、合計 3,600 萬像素；長圖會分段，相鄰段略有重疊，直式圖片每頁最多兩張。
5. PDF 是使用者自行整理的報案資料，不是警方正式筆錄。請保留未修改的原始檔並依承辦人員指示提供。

## 審查入口

- `public_site/index.html`：報案表單的位置、TxID 範例按鈕、附件輸入。
- `public_site/app.js`：鏈上資料帶入與清除、附件驗證、報告文字、PDF 下載。
- `public_site/report_pdf.js`：繁體中文 PDF、圖片尺寸與分頁。
- `public_site/style.css`：報案表單與交易結果排版。
- `frontend/public-e2e/tx-lookup.spec.js`：TxID、附件、PDF、清除與手機寬度驗收；其他異動測試調整了舊報告的預期內容。

## 驗證與示範

- Edge 的 Chromium 專案在本機執行相關 Playwright 測試：**43 passed**（`tx-lookup`、`registry-integration`、`ux-handoff`、`handbook-port`）。
- 真實公開範例 TxID：`0x0cdafbade31be8d0ad1532fed6cfcf72533f68d462969881f9788ef74c3ace35`，鏈上 `value` 為 `0.1 BNB`，可至 BscScan 核對。
- 使用者提供的聊天截圖僅用於本機排版測試，**沒有加入 Git 或 PR**。該聊天與範例 TxID 未核實有關聯，不可當成同一案件。

部署時確認 `public_site/report_pdf.js` 與更新後的 `index.html`、`app.js` 一起發布；少了這個新檔，下載 PDF 會失敗。
