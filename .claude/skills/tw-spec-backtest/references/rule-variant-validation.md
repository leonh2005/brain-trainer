# 規則變體對照與判讀（2026-12-29：TURTLE 原始海龜加碼規則）

## 並排比對做法（可重跑）
1. 在 `tw-spec-backtest/` 匯出舊版：`git show HEAD:engine.py > /tmp/engine_head.py`（改動 commit 前，HEAD 就是舊版）。
2. 同一個 Python 程序用 `importlib.util.spec_from_file_location` 分別載成 `eng_head`、`eng_cur` 兩個 module（`sys.modules[name]=m` 再 `exec_module`）。
3. 餵同一份 signals pickle（`/tmp/turtle_sigs.pkl`）與 dates、`config.DB_PATH='yf_market.db'; config.TABLE='daily_adj'`。
4. 對照輸出：`total_return_pct`、`trades`、`win_rate`、`avg_r`、`profit_factor`、`max_drawdown_pct`、`avg_win`／`avg_loss`、`exit_reason` 分布、`units` 分布、逐年報酬（由 `eq` 曲線取每年首尾）、扣掉前 1/3/5/10/20 大獲利的累計損益（`sorted(net_pnl, reverse=True)`）。

## 原始海龜加碼規則（Curtis Faith《The Original Turtle Trading Rules》，https://www.tradingblox.com/originalturtles/originalturtlerules.pdf）
- 每 +½N 加一單位，基準是上一筆實際成交價（不是關卡價）：`pos.next_add = round(add_px + pos.add_step, 2)`
- 最多 4 單位（`config.TT_MAX_UNITS`）
- 加碼後先前單位停損上移 ½N ⇒ 整部位停損 = 最新成交價 − 2N：`pos.stop = _round_tick(add_px - config.TT_STOP_N * n)`
- 同一天可連續加滿（含進場當天），用 `while` 迴圈實作；原文沒有停損後再進場規則（只有 Whipsaw 替代方案提到）。

## 改前改後（live 重算，2015→2026-12-28）
| 版本 | 總報酬 | 交易 | 勝率 | avgR | PF | MDD |
|---|---:|---:|---:|---:|---:|---:|
| 舊版（停損不上移） | +531.48% | 881 | 27.8% | 0.515 | 1.46 | 60.71% |
| 原版規則（next_add round 2 位） | −2.17% | 1056 | 22.7% | 0.127 | 0.98 | 69.32% |
| 原版規則（next_add 不 round） | −50.07% | 1087 | 21.7% | −0.058 | 0.86 | 73.8% |

- 連帶 RESONANCE_W3：+651.43% → +320.45%；其餘四策略不變。
- 原因：停損上移後正常回檔就掃出場（stop 491→729 筆、avg_win 110k→29k、avg_loss −29k→−9.5k）。
- commit：`3dbd7c15`（已套用原版規則；使用者尚未決定維持或回滾）。

## 「是真的比較好嗎」的判讀（舊版 vs 原版）
- 獲利集中度（舊版）：總損益 8,522,780，扣掉前 1 大 6,960,402、前 3 大 4,918,198、前 5 大 3,174,458、前 10 大 330,743、前 20 大 −3,807,265 → 整份報酬靠少數大波段。
- 單筆風險：舊版平均虧損 −28,924 ≈ 初始資金 2M 的 1.45%；原版 −9,458 ≈ 0.47% → 報酬約 3 倍、風險也約 3 倍。
- 逐年（舊版）：2017 +38%、2018 −14%、2019 +62%、2022 −42%、2023 +79%、2026 +90%；原版：2018 −49%、2022 −51%。
- 精度敏感：只因 `next_add` 有無 round 到 2 位（小於 0.01 的價位差），11 年總報酬 −2.17% vs −50.07% → 路徑相依，單一數字只能看方向。
- 誠實結論：「就這份 in-sample 回測是舊版較好（avgR、MDD 也支持），但不等於證明；要把握需再做分段／樣本外／參數敏感度」。
