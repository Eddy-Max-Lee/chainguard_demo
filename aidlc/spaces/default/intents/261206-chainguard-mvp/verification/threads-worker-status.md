# Threads 常駐回覆準備狀態

日期：2026-12-06。

## 最新狀態（使用者更新 Token 後）

- `@chainguard_demo` 帳號符合；五項必要 scope 全部通過。
- `/me/mentions` 真實請求成功，目前回傳空清單。
- Token 剩餘有效期約 60 天，無須再用空白 callback 欄位交換。
- 已同步機器人名稱、移除重複空白 callback 欄位、廢除未使用的舊 OAuth state。
- 已將必要憑證寫入獨立 root-only `/etc/chainguard-threads.env`；公開網站服務沒有取得 Threads Token。
- `chainguard-threads.service` 於 14:50 UTC 啟動、設為開機啟動，資料庫已建立並綁定正確帳號，尚無待處理工作。
- 程式每 60 秒輪詢，僅處理首次啟動後的新標記。尚待另一公開測試帳號發出新提及，驗證原文分析、回覆位置與網站連結。
- 目前完整測試 **48 passed**，整體覆蓋率 **89.87%**；Ruff 與格式檢查通過。

## 先前真實 API 檢查（更新前）

- `/me`：HTTP 200，帳號為 `chainguard_demo`（與先前 `selfmachtw` 的設定不同，已同步 `THREADS_BOT_USERNAME`）。
- `/me/mentions`：HTTP 403，code 10，無操作權限。
- Token metadata：有效、所屬 App 為 ThreadsTest；實際 scopes 包含 basic、content_publish、manage_replies、manage_insights、read_replies，但缺少 **threads_manage_mentions**。
- 此次沒有發布新 Threads 回覆，也沒有啟動常駐服務。需要該帳號重新授予 Mentions 權限。

## 已實作

- `sentinel/threads_bot.py`：帳號／scope／實際端點預檢、每 60 秒輪詢、取得原文、呼叫既有查核引擎、回覆原標記留言並固定附上網站網址。
- 跨重啟 SQLite 去重、單一程序鎖、每日新任務上限，以及 API 結果不確定時不重複發文。
- 原文不可讀、純圖片、規則式備援會標示限制。不把標記留言「幫我分析」本身當原文分析。
- `deploy/chainguard-threads.service`：與公開網站分離的低權限工作程序。憑證須另外注入，尚未啟用。

## 測試涵蓋

網站連結與文字長度、正確 root 與回覆目標、跨輪詢／重啟去重、讀不到原文、建立及發布結果不確定、不同帳號狀態不可共用、每日上限、scope 與端點存取檢查。

離線測試可驗證程式行為，但不能代替該新帳號重新授權後的端到端發文驗證。

預檢 CLI 曾因 HTTPX INFO 記錄而輸出 debug_token 查詢中的舊 Token；已關閉 HTTPX／HTTPCore 請求記錄，並新增使用假 Token 的回歸測試。修正後實際預檢僅回傳缺少權限代碼，不含 Token。舊 Token 應撤銷，再重新授權新 Token。

## 官方依據

- [Mentions 權限與測試帳號限制](https://developers.facebook.com/documentation/threads/threads-mentions)
- [建立與發布回覆](https://developers.facebook.com/documentation/threads/retrieve-and-manage-replies/create-replies)
- [媒體容器狀態](https://developers.facebook.com/documentation/threads/troubleshooting)
