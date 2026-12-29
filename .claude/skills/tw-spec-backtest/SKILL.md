---
name: tw-spec-backtest
description: Use when 改 tw-spec-backtest 引擎／比較規則變體／spec-live 日報或查規則歸屬。
category: backtesting
---

# tw-spec-backtest：六策略回測與 live 日報

六個策略（SNR、JINHYUNG、TURTLE、RESONANCE_W3、VWAP、SNR-B）共用同一份 `engine.run_experiment`；**規則歸屬以引擎程式碼為準，不以規格書為準**。

## 回答「這規則是哪來的、影響哪個策略」
1. 先讀 `engine.py`、`config.py`：跨策略規則多半寫在共用引擎，不是某策略專屬。
2. 再查規格書（`/Volumes/1TOWC/Donwload/台股 SNR＋新高法＋VWAP 統一回測規格.md`、`Malaysian SNR 台股量化策略規格書（完善版）.md`）；規格沒明寫的就直說「引擎實作規則」。
3. 要講「主要影響哪個策略」就用量測，不要靠語意猜：做法與已測數字見 `references/rule-attribution.md`，回答時註明是近似估算。

## 已知共用引擎規則
- `MAX_POSITIONS = 10`（同時持倉上限）
- `if code in positions: continue`：同代號不重複進場，六策略共用
- 同日訊號超額依 `priority_key` 排序取用（共振數→分數→20日均額→技術→代號），不得事後挑選
- 七本帳＝六策略＋`TURTLE_ORIG` 對照組（`engine.run_experiment(..., turtle_mode='orig' if name == 'TURTLE_ORIG' else 'user')`）。`TURTLE` 主策略＝使用者版（`turtle_mode='user'`）；`TURTLE_ORIG`＝原始海龜規則（`orig`）：成交價 +½N 加一單位（`next_add = round(add_px + add_step, 2)`）、最多 4 單位、加碼後整部位停損上移到最新成交價 − 2N（`_round_tick(add_px - config.TT_STOP_N * n)`）、同一天含進場日可連續加碼。`TURTLE_ORIG` 只做對照，不算利多利空分。

## 改引擎規則時：忠實實作 + 變體對照 + 誠實報影響
- 使用者要求「照原始規則」就照一手原文（規則書／PDF）實作，不挑結果好看的版本；原文沒定義的細節（如四捨五入）自己定並寫進 commit。
- 改完一定跟改前並排跑同一份訊號／日期（`git show HEAD:engine.py` 匯出舊版、以 importlib 另載成不同 module）；做法與本次實測數字見 `references/rule-variant-validation.md`。
- 所有價位關卡 `round(..., 2)`；這份回測路徑相依、對精度極敏感，單一總報酬只能看方向，不能當「真的比較好」的證明。
- 報「新版比較好／比較差」要附：獲利集中度（扣掉前 N 大獲利）、單筆風險占權益比、逐年報酬、exit_reason／units 分布，不只報 total_return。
- 結果大幅變差時不自己默默回滾或保留：列改前→改後、原因、其他策略連帶變動，再問使用者要維持原版或回滾。

## live 日報頁（spec-live）
- 產生器：`tw-spec-backtest/live_daily.py`（總覽）＋`live_detail.py`（六個明細頁；`signal_statuses(book)` 產生 可進場／已持倉／滿倉擋下）
- 輸出 `tw-spec-backtest/reports/live_state.json` 與 `~/CCProject/reports/spec-live*.html`，由 5950 的靜態服務提供
- 今日訊號表要加進場狀態欄時直接用 `live_detail.signal_statuses(out['books'][name])`，不要另寫判斷
- 今日訊號表有「利多/利空」＋「總分」欄：`signal_score.evaluate(bars, s, res_count)` 回 `items`（因子＋權重）與 `total`（總分＝利多權重和−利空權重和），`live_daily.py` 以 `score_items`／`total_score` 寫進 `live_state.json`；`TURTLE_ORIG` 對照組不算分（`None`）。
- `signal_score.icons_html(sig_score, esc)` 要同時接受 `items` 與 `score_items` 兩種 key（key 名不一致時整欄靜默渲染成「—」，表頭照常出現）；tooltip 權重依 `kind` 決定 `+`／`−`，`{weight:+d}` 會把利空印成 `+10`。
- 驗證要數實際輸出的 🟢／🔴 次數（圖例本身各佔 1，正常表格計數要遠大於 1），再用 Playwright `inner_text` 看 /paper；只 grep 表頭或欄位名，整欄「—」時也會通過。
- 排程：LaunchAgent `com.steven.spec-live-daily` 每交易日 16:40 跑 `python3 live_daily.py --update --notify`（另有 `com.steven.spec-live-minute` 盤中更新 minute5）；手動跑 `python3 live_daily.py` 不帶 `--update` 只讀現有 DB，一次約 90 秒。
- 同一晚兩次重跑的數字／今日訊號數會變：先查是不是 16:40 排程在中間用 `--update` 把 `yf_market.db` 推進了一天（看 `date`、`ls -la yf_market.db`、`SELECT MAX(date) FROM daily_adj`），等排程跑完再重跑才是最新收盤資料，不要當成程式有 bug。
- 改完流程：`python3 -m py_compile live_daily.py live_detail.py` → 重跑 `live_daily.py` → `curl -s http://127.0.0.1:5950/reports/spec-live.html` 與 `spec-live-SNR.html` 等明細頁確認欄位和值真的出現 → commit
