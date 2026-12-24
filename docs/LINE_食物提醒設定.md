# LINE 食物效期提醒 — 設定與維護

2026-12-09 建立。家人用 LINE，Steven 用 Telegram，兩邊同時收提醒。

---

## 一、基本資料

| 項目 | 值 |
|---|---|
| LINE OA 名稱 | **CC agent** |
| Basic ID | `@390ggzwy` |
| 服務 | Oracle VM `161.33.6.190` 上的 `tele-bot.service`（port 5000，nginx 反向代理） |
| 程式位置 | `~/telebot/`（VM）、`~/CCProject/telebot/`（Mac repo，已同步） |
| 憑證 | `~/telebot/.env` 的 `LINE_CHANNEL_ACCESS_TOKEN` / `LINE_CHANNEL_SECRET` |

---

## 二、架構

```
LINE 使用者 → LINE 平台 → Cloudflare quick tunnel
          → nginx → Flask :5000 /line_webhook
          → app.py（驗簽章、解析指令）
          → 回覆用 reply token，失敗退回 push
```

Telegram 走同一支 Flask（`/telegram_webhook`），兩邊共用 `food_tracker` 的**同一份資料庫**。

---

## 三、指令

| 按鈕／指令 | 行為 |
|---|---|
| **食物清單**（清單／列表／食物清單／食物列表／`/食物列表`） | 列出未過期食物 |
| **知道了**（好／好的／了解／收到／OK） | 刪除所有已提醒的項目 |
| **加入食物** | 回覆輸入格式說明 |
| **七天內** | 只列 7 天內到期 |
| `食物名稱 YYYY-MM-DD` | 直接加入（例如 `牛奶 2026-12-20`） |
| `/刪除 編號` | 刪除指定項目 |
| **BD 新片** / **選股** | 其他既有功能 |

Rich Menu（六宮格）：`richmenu-5926ba3d2765af30cdea324535f4b752`，圖片 2500×1686，
產生腳本邏輯在 `scripts/make_richmenu.py`（Mac，Pillow + PingFang）。

---

## 四、提醒邏輯（2026-12-09 修正）

| 階段 | 規則 |
|---|---|
| 30 天內 | 進入視窗就提醒一次（`last_notified IS NULL`） |
| 最後 7 天 | **每 3 天**再提醒 |
| 已過期 | **每 3 天**提醒一次，直到回覆「知道了」才刪除 |

**提醒對象（2026-12-10 新增）**：每筆食物記錄 `owner`（`line:<userId>` / `tg:<chatId>`），提醒只推給**當初上傳的人**。
- 沒有 owner 的舊資料 → 退回廣播（Telegram + LINE 全部收件人）
- 群組裡上傳 → 記的是發話者本人；單獨推失敗（例如對方沒加好友）才退回廣播

- 舊版問題：過期超過 3 天就永久靜音、30/7 天只在那一天觸發
- 資料表新增 `last_notified DATE`（自動遷移）
- 排程：每天 12:00（`scheduler.push_food_expiry_check`）

---

## 五、維護注意事項

| 事項 | 說明 |
|---|---|
| **網址會變** | Cloudflare **quick tunnel**，VM 重啟就換網址。`~/update_tunnel_url.sh` 會自動更新 `.env` 的 `BASE_URL` 與 LINE webhook（呼叫 `PUT /v2/bot/channel/webhook/endpoint`） |
| **webhook 必須回 200** | LINE 會驗證端點；回 404 就會拒絕更新（`Invalid webhook endpoint URL`）。曾因缺少 `/line_webhook` 路由而壞掉 |
| **reply token 只能用一次** | `line_utils.reply(token, text)` 的第一個參數是 **token 不是 user id**；失敗要退回 `push_to_user` |
| **LINE 免費額度** | 免費 OA 每月推播有上限，push 會計費，reply 不計 |
| **新好友** | 家人加 `@390ggzwy` 後隨便傳一句，`save_admin_id()` 會記錄 userId，之後才收得到推播 |

---

## 六、已知未修

| 問題 | 影響 |
|---|---|
| `GROQ_API_KEY` 無效（401） | 「用自然語言描述食物」（如「牛奶下週到期」）無法解析；固定格式與指令不受影響 |
| nginx 沒有 TLS 憑證 | 靠 Cloudflare tunnel 提供 HTTPS，本機 5000 是 HTTP |
