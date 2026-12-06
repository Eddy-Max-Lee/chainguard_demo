# ChainGuard 公開入口

使用者要求在 `panoviz.xyz/<專案名稱>` 增加貼文查核與心理／法律聊天支持，並已於本會話明確要求直接推進。本次目標為 `https://panoviz.xyz/chainguard/`。

## 使用流程

貼上文字或公開連結，檢視話術原文引用、GoPlus 網址／地址標籤及資料缺口，再以同一會話切換一般釐清、情緒支持或法律求助聊天。可選台灣或其他地區，下載本次紀錄或清除重來。Threads 僅擷取公開 HTML 描述；不承諾取得全文、圖片及留言。任意可疑網站不直接抓取，只把 URL 作為資料送給 GoPlus。

## 邊界

- 公開服務為 `sentinel.public_app`，不導入既有出金案件 API、資料庫與簽章私鑰。
- 不登入，使用 Secure／HttpOnly／SameSite=Strict 隨機會話 Cookie，會話一小時後失效、過期記憶體內容每分鐘清理；不將對話存入 SQLite。供應商可能依其政策處理送出的文字與網址。
- 限制本機代理埠、同源寫入、請求大小、單 IP 使用次數、總額度及模型並行度。單程序的總額度於服務重啟後歸零，僅供小型公開展示，不是正式計費系統。
- 情緒支持不診斷、不責備；立即安全危險時優先尋求真人與緊急協助。沒有附上未核對的自殺防治電話。
- 法律回覆是一般資訊，不是律師意見，不保證止付、賠償或追回。只使用固定官方資源，未知地區先詢問，不編造法條或期限。

## 參考資料（2026-12-06 核對）

- [GoPlus 釣魚網址 API](https://docs.gopluslabs.io/reference/phishingsiteusingget)
- [警政署：詐騙疑慮與求助](https://www.npa.gov.tw/ch/app/data/view?id=19146&module=wg036&serno=97fe77b6-c153-443d-94bc-196a8d4447b2)
- [法律扶助基金會](https://www.laf.org.tw/tel-ext)
- [衛福部心快活：詐騙之後的心理復原](https://wellbeing.mohw.gov.tw/kid/pstunt/3/3329)

## 部署與驗證

既有網域由本機 nginx 管理；僅新增 `/chainguard/` 路由與獨立 systemd 服務，不切換網域、主站根目錄或其他專案路由。套用前先備份 nginx 設定，通過語法檢查後 reload。服務使用低權限動態使用者、唯讀程式碼、禁讀 `.data` 與 `.env`；由 systemd 讀取憑證後注入環境。

驗證含會話隔離、刪除、CSRF、Host、額度、私有 URL、供應商錯誤、原文缺口、模型回覆格式、桌面／手機流程，以及正式 HTTPS URL 與原主站回歸檢查。
