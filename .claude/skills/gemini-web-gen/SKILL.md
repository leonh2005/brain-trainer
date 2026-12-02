---
name: gemini-web-gen
description: 用 cmux-cua 驅動已登入的 Firefox 分頁在 Gemini 網頁版生圖並下載原圖。當要用 Gemini（Nano Banana）出定妝圖、hero shot、或測試網頁工具一致性時使用。
---

# Gemini 網頁版生圖（cmux-cua 驅動 Firefox）

## 前置
- Firefox（或 Nightly）已登入 Google，`gemini.google.com/app` 分頁存在。
- 桌面自動化一律用 cmux-cua（CLI 路徑見下），不要另裝 agent-desktop。
- 額度：免費版約 20 張/天；提示詞會被用於改進產品，勿放敏感內容。

## 一鍵流程（scripts/gemini_web_gen.py）
```bash
/usr/bin/python3 ~/CCProject/manga-ep1/scripts/gemini_web_gen.py \
  --text "請生成角色設定圖：1980 年代日本電視動畫風格，全身立繪，白色背景…" \
  --out ~/CCProject/manga-ep1/out/chars/洪成益.png
```
腳本做的事（與手動步驟相同）：
1. `list_windows` 找 Firefox 主視窗（寬>500、on screen）。
2. `open -a Firefox https://gemini.google.com/app` 確保在 Gemini。
3. 文字以 `pbcopy` 進剪貼簿 → 點輸入框 → `cmd+a` → `cmd+v`（**不要用 type_text，會重複插入**）。
4. `press_key return` 送出（點藍色 ↑ 按鈕無效，實測）。
5. 輪詢 AX 到出現 `下載原尺寸圖片` 按鈕（最多 180 秒）；依「frame 換算成視窗截圖像素」點它。
6. 等 `~/Downloads` 出現新圖 → 移到 `--out`；檔案 <100KB 視為失敗。

## 座標換算（重要）
AX frame 是**螢幕點**；cmux-cua 點擊吃**視窗截圖像素**：
`px = (frame.x - win.x) * (shot_w / win.w)`，y 同理，最後取按鈕中心。
換視窗大小或解析度時腳本會自動重算，不要寫死。

## 已知坑
- `type_text`（AXSetSelectedText）在 Gemini 編輯器會插入兩次 → 一律走剪貼簿。
- 右上角工具列圖示只在 hover 出現，但盲點擊會失效；用 AX 找到 `下載原尺寸圖片` 再點。
- 點 `↑` 送出不動；**Enter 才送**。
- Gemini 會把生成的圖放在對話裡、續用同一對話有助一致性；換角色新開一輪對話更乾淨。

## Headless（已驗證 2026-12-02）
真 headless 走 Playwright + Firefox cookie 注入，21 秒/張、1408×768 PNG：

```bash
# 1) 匯出登入 cookie（含憑證，只放 /tmp，勿進版控）
python3 ~/CCProject/manga-ep1/scripts/firefox_google_cookies.py   # → /tmp/gm_cookies.json

# 2) headless 生圖
~/.venvs/pw/bin/python ~/CCProject/manga-ep1/scripts/gemini_headless.py \
  --text "提示詞" --out out/chars/名字.png
```

- 環境：`~/.venvs/pw`（playwright＋chromium 已裝）。
- cookie 過期時會回 `NEED_LOGIN`，重跑第 1 步即可；出現驗證碼會回 `CAPTCHA_BLOCK`。
- 生成圖是 `blob:` URL：腳本在頁面內用 canvas 轉 PNG 取回。
- **附圖編修（`--ref`，可重複）**：先 `上傳與工具` 開 file input → `set_input_files`；多張時第一張=待編修圖、第二張=參考臉。上傳前先把圖縮到 ≤1024px JPEG（1MB 大圖會卡在「正在上傳 50%」）。
- cookie 會輪替：出現 `NEED_LOGIN` 就重跑 cookie 匯出；每次長跑前先重匯最保險。
- 風險：Google 對自動化敏感（免費額度約 20 張/天）；帳號風險自負。
- 可見視窗模式（cmux-cua）保留為備援；兩者共用同一組提示詞。
