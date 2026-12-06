# 公開網站驗證

日期：2026-12-06（UTC）。正式網址：<https://panoviz.xyz/chainguard/>。

## 實作

- 可貼上文字或連結，分析文字風險並列出原文引用。
- GoPlus 公開釣魚網址 API 已真實驗證；BNB 地址情報沿用原憑證。
- Threads 只讀取 exact host allowlist 上的公開 HTML 描述，限制 HTTPS、重新導向與下載大小；跨域重新導向不跟隨。一般可疑網址不由本服務直接造訪。
- Agicto 真實模型回覆已由正式瀏覽器流程驗證。模式標示區分 AI、規則備援與固定官方法律資訊。
- 情緒支持及一般法律求助聊天，來源可查證、所在地可選擇、可下載及清除會話。
- 法律資訊使用固定內容，不允許模型自由生成程序期限、法條、電話或保證。立即安全危險支持不受 AI 額度與對話上限影響。

## 自動化與真實操作

- 後端完整測試：**39 passed，整體覆蓋率 92.18%**。
- 新增範圍涵蓋會話隔離、過期自動清理、刪除、CSRF／Host／請求大小、額度、私有 URL、供應商錯誤、網址不等於原文、Threads 重新導向與公開描述、法律幻覺與緊急支持。
- Python Ruff 檢查與格式檢查、前端 JS 語法檢查均通過。
- 正式站瀏覽器測試：**4 passed**，涵蓋真實 AI 查核、GoPlus 回應、真實 AI 情緒支持、固定官方法律資訊、同服務第二會話隔離、清除內容、手機排版、代理限流中文提示，以及新會話受限時仍清除舊畫面。
- Cookie 確認：Secure、HttpOnly、SameSite=Strict、Path=/chainguard/。
- 原站 `https://panoviz.xyz/`：HTTP 200；原私人出金服務 localhost 8765 health：HTTP 200。
- `/chainguard/`、`/chainguard/api/health`：HTTP 200。
- `/chainguard/api/cases`、`/chainguard/.env`：HTTP 404。
- nginx 語法檢查通過，`nginx` 及 `chainguard-public` 服務 active。
- 服務以 DynamicUser 執行、ProtectHome=yes、ProtectSystem=strict、NoNewPrivileges=yes，MemoryMax=512 MB。
- 公開原始碼沒有出現 `.env` 的實際 Key、Secret 或 Token 值。

初次手機測試發現 hero 裝飾超出 2px，修正後重測通過。獨立檢查指出危機支持、法律幻覺與記憶體過期機制缺口，已補重現測試後修正。連續瀏覽器測試也發現原代理限流範圍影響會話建立，已將代理限流集中在分析／聊天，並將會話建立與工作次數分開計算；清除成功後立即移除畫面內容，不等待新會話建立。

既有 Starlette TestClient 有 httpx 棄用提示；Playwright 環境有 NO_COLOR／FORCE_COLOR 提示，未隱藏警告，不影響上述結果。

## 部署與限制

新增 `/etc/nginx/snippets/chainguard-locations.conf` 與 rate-limit 設定，只在原站加入一個 include；先備份原設定並通過 nginx -t 後 reload。公開服務由 `/etc/systemd/system/chainguard-public.service` 管理，自動開機啟動及故障重啟。

公開服務憑證由 root-only `/etc/chainguard-public.env` 注入，只含必要供應商設定；不授予 Threads 權限、不允許公開服務讀取原出金資料目錄。Python runtime 複製到 `/opt/chainguard-python`，避免服務需要進入 `/root`。

會話保留於單一程序的記憶體，一小時失效後每分鐘清理，服務重啟會清除。公開額度是展示用途且重啟歸零；不是正式帳務／醫療／法律案件系統。AI 與第三方供應商依自身政策處理送出的資料。查核不包含圖片、私人貼文或完整留言串。

## 畫面

- [正式站桌面畫面](public-desktop.png)
- [正式站手機畫面](public-mobile.png)
