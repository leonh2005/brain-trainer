# 0050 回測資料庫

`0050.db`（SQLite）— 元大台灣50 **2003-06-30（上市首日）→ 最新交易日** 的日線，含還原權值。

| 檔案 | 用途 |
|---|---|
| `0050.db` | SQLite 資料庫（約 0.9 MB） |
| `build_0050_db.py` | 重新抓 FinMind（TaiwanStockPrice＋TaiwanStockDividend）建庫；要更新就跑 `python3 build_0050_db.py`（約 5 秒） |
| `load_0050.py` | Python 讀取範例：`from load_0050 import load; df = load()` |

## 內容
- 5,781 個交易日、股利 32 筆、分割 1 筆（2025-06-18 1 拆 4；6/11–6/17 停止交易，無資料列是正常）
- 還原價：以最新交易日為基準往舊還原
  - 現金股利（除息日 D）：D 之前 × `(D 前收盤 − 股利) / D 前收盤`
  - 分割（2025-06-18）：之前 × 1/4
  - `adj_close = close × adj_factor`（adj_open/high/low 同理）；回測用 `adj_*`，看實際成交價用原始 `close`

## 資料表

### daily
| 欄位 | 說明 |
|---|---|
| date | 交易日 `YYYY-MM-DD`（主鍵） |
| open, high, low, close | 原始價（元） |
| volume | 成交量（股） |
| amount | 成交金額（元） |
| trades | 成交筆數 |
| spread | 漲跌價差（元） |
| adj_factor | 還原係數 |
| adj_open, adj_high, adj_low, adj_close | 還原價 |

### dividends：`ex_date`（除息日）、`cash`、`payment_date`、`year`
### splits：`date`、`ratio`（1 股拆成幾股）、`note`
### meta：來源、擷取時間、日期範圍、筆數、單位

## 範例

```sql
-- 每年最後一個收盤（原始價）
SELECT substr(date,1,4) y, max(date) d FROM daily GROUP BY y;
-- 年化報酬（用還原價）
SELECT substr(date,1,4) y, first_value(adj_close) OVER (PARTITION BY substr(date,1,4) ORDER BY date) a FROM daily;
```

```python
from load_0050 import load, load_dividends

df = load()                          # 全期間；欄位含 adj_close / ret
df = load(start='2020-01-01')        # 只取 2020 之後
div = load_dividends()
```

全期（2003-06-30 → 2026-12-29）還原報酬 +1951%、年化 13.7%。
