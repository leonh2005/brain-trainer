---
name: tw-spec-backtest
description: Use when 改 tw-spec-backtest 引擎／spec-live 日報或問規則是哪個策略的。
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

## live 日報頁（spec-live）
- 產生器：`tw-spec-backtest/live_daily.py`（總覽）＋`live_detail.py`（六個明細頁；`signal_statuses(book)` 產生 可進場／已持倉／滿倉擋下）
- 輸出 `tw-spec-backtest/reports/live_state.json` 與 `~/CCProject/reports/spec-live*.html`，由 5950 的靜態服務提供
- 今日訊號表要加進場狀態欄時直接用 `live_detail.signal_statuses(out['books'][name])`，不要另寫判斷
- 改完流程：`python3 -m py_compile live_daily.py live_detail.py` → 重跑 `live_daily.py` → `curl -s http://127.0.0.1:5950/reports/spec-live.html` 與 `spec-live-SNR.html` 等明細頁確認欄位和值真的出現 → commit
