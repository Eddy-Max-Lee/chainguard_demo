# Threads 圖片與 Agicto 模型實測（2026-12-08）

## 測試來源與取得範圍

- 使用者提供：https://www.threads.com/share/K6vn-_6py
- 解析後公開貼文：https://www.threads.com/@koala.5440302/post/Deez2bgks_S
- 分享連結成功轉址；公開 HTML 提供 og:description 與 og:image。
- og:image 下載成功：HTTP 200、JPEG、94,393 bytes、1200 × 800。
- 人工檢視確認是 Threads 預覽合成圖，包含貼文摘要與客服對話截圖；不是完整原始附件清單，可能裁切文字，不保證包含所有輪播圖片。
- 圖中可見 Aegisfixpro、帳戶 42140 USDT、每枚補 0.2、42140 × 0.2 = 8428 USDT。

## Threads API 實測

- 使用既有服務憑證，僅執行讀取，未發布留言或改動服務設定。
- 由 HTML 取得的網頁 post_id 4007868759167651794，直接 GET /v1.0/{id}（含完整媒體欄位與簡化欄位各一次）皆回傳 api_100；不能假設網頁 ID 可當作 Graph API media ID。
- GET /v1.0/profile_posts?username=koala.5440302 回傳 HTTP 400、code 10：Application does not have permission for this action。
- Token 雖包含 threads_profile_discovery，仍未取得該作者貼文查詢權限；未據此斷言所有公開貼文均無法讀取。
- keyword_search 搜尋 Deez2bgks_S 回傳空結果。
- 因此本次模型測試圖片來自公開頁面 og:image，並非 Threads API media_url。

## Agicto 真實圖片輸入測試

透過既有 Agicto API key 與 /v1/chat/completions，傳送圖片 base64；兩個模型皆出現在已認證的 /models 回應，且實際回應 HTTP 200。未保存金鑰、簽名圖片網址或完整 API 回應。

| 模型 | 輸入 tokens | 輸出 tokens | 結果 | 牌價推估人民幣 |
| --- | ---: | ---: | --- | ---: |
| doubao-seed-2-0-mini-260428，預設思考 | 1348 | 814（含思考 567） | 讀到平台與金額 | 0.0018976 |
| gpt-4.1-nano | 2169 | 291 | 讀到平台與金額 | 0.00209907 |
| doubao-seed-2-0-mini-260428，關閉思考、限制 JSON 欄位 | 1368 | 148（思考 0） | 回傳有效 JSON；讀到 Aegisfixpro、42140、8428 | 0.0005696 |

牌價來源：https://agicto.com/model 。查詢當日每百萬 tokens 的輸入／輸出價格為豆包 mini ￥0.2／￥2，gpt-4.1-nano ￥0.63／￥2.52。估算依回應 usage 計算，並非帳單扣款證明；實際價格依帳戶與供應商計費為準。

## 建議與限制

- 在本次實測的兩個候選中，優先使用 doubao-seed-2-0-mini-260428，thinking 設為 {"type":"disabled"}，max_tokens 設為 300，僅提取所需欄位。
- 圖片輸入成功不代表文字完全正確：圖中開頭已裁切，模型仍抄錄不完整語句；第一個自由敘述測試亦補述了畫面未明確顯示的互動數量。不得將敘述當作已查證事實，應保留原圖核對。
- 本次是選型與診斷，尚未把視覺模型接入正式服務。網站連結分析目前僅讀文字摘要；Threads bot 已有 media_url → 本機 OCR 流程。
- 若後續接入，應區分 API 原始圖片與網頁預覽圖來源；預覽圖無法代表整篇貼文的所有附件。未取得圖片時應明確呈現未分析狀態。

## 實作後更新

已接入 `sentinel/vision.py`，網站上傳、Threads bot 與公開連結預覽均使用豆包圖片辨識；純文字沿用原模型。排除 Meta `-19` 頭像路徑，避免把純文字貼文的作者頭像當成附件。原有分析快取版本更新，避免舊的文字摘要結果遮蔽新圖片流程。

使用正式讀取類別，從使用者提供的分享連結解析圖片、通過既有 Meta CDN 下載限制、送至豆包，實際回應 completed，462 字，包含 42140 與 8428，未截短。原圖與簽名網址不寫入此紀錄。尚未重啟線上服務。

驗證：後端 `pytest -q --ignore=tests/test_execution_trace.py` 232 通過（工作途中出現的未完成 execution_trace 測試與計畫未納入提交）；Ruff 通過；前端 Vite build 成功；管理介面瀏覽器 2 通過。UX 全套初跑 91 通過、1 跳過、2 個手機點擊範圍案例失敗；頁尾法律連結補足 44px 後，相關 4 個桌面／手機、Chromium／WebKit 案例重跑全通過。近期修改檔案掃描未含現有服務金鑰值。
