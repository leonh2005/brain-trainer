# 規則歸屬量測：以「同代號不重複進場」為例（2026-12-29）

## 歸屬
- 規則在 `engine.run_experiment` 的 `if code in positions: continue`，六策略（SNR／JINHYUNG／TURTLE／RESONANCE_W3／VWAP／SNR-B）共用；兩份規格書都未明寫。
- 語意上最相關的是海龜：加碼走同一部位的 units（`config.TT_MAX_UNITS = 4`、`TT_ADD_STEP_N = 0.5`、`engine.py` 的 `next_add`），不是另開新倉。

## 近似量測法（可重跑）
1. `signals.generate_all(conn, 'daily_adj')` 取日線策略訊號、`minute_strategies.build(conn)` 取分鐘策略訊號、`run_backtest.build_resonance(all_sigs, dates, None, 3, 2)` 取共振訊號。
2. 每個策略跑 `engine.run_experiment(sigs, dates, conn)`，用回傳 trades 的 `entry_time`／`exit_time`（未平倉用 opens 的 `entry_date`→最後交易日）建每檔持倉區間。
3. 訊號日 d 的執行日是 `dates[idx(d)+1]`；若該日落在同代號持倉區間內（且不是進場當日）就算被擋。
4. 此法是近似（只看區間重疊，不是引擎內精確計數），回答時要註明。

## 實測數字（近似）
| 策略 | 訊號總數 | 同代號已持倉被擋 | 佔訊號 | 相對實際交易 |
|---|---:|---:|---:|---:|
| JINHYUNG 金亨俊新高法 | 43,872 | 4,717 | 11% | ~1.7× |
| RESONANCE_W3 共振 W3 | 17,924 | 1,807 | 10% | ~1.8× |
| TURTLE 完整海龜 | 48,105 | 2,691 | 6% | ~3.1×（881 筆交易） |
| VWAP | 62,288 | 2,543 | 4% | ~1.3× |
| SNR | 1,571 | 21 | 1% | ~0.02× |
| SNR_B | 1,033 | 7 | 1% | ~0.01× |
