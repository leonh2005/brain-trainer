# tw-reach

台灣常用來源的統一搜尋 CLI。輸出 JSON，適合直接餵給 agent 或丟進其他流程。

## 已支援

| 來源 | 指令 | 方式 | 登入 |
|---|---|---|---|
| PTT | `ptt` | 網頁 HTML（免登入） | 不需要 |
| X / Twitter | `x` | twscrape + Firefox cookies | 需要（Firefox 已登入 X） |
| 巴哈姆特 | `bahamut` | Playwright（搜尋頁是 JS 渲染） | 不需要 |
| Threads | `threads` | Playwright + Firefox cookies | 需要（Firefox 已登入 Threads） |

## 用法

```bash
python3 tw_reach.py ptt search "台積電" --board Stock --limit 10
python3 tw_reach.py x search "台積電" --limit 10
python3 tw_reach.py bahamut search "原神" --limit 10
python3 tw_reach.py threads search "台積電" --limit 10

# 讀 PTT 單篇文章
python3 tw_reach.py ptt read "https://www.ptt.cc/bbs/Stock/M.xxx.html"
```

## 不支援（技術原因）

| 來源 | 原因 |
|---|---|
| **Mobile01** | 搜尋結果由 JS 動態載入；Playwright 被 Akamai 以 403 擋（TLS 指紋），curl_cffi 能拿到頁面但拿不到搜尋結果 |
| **Dcard** | Cloudflare 擋住所有非真 Firefox 的請求（Playwright/curl_cffi 均 403）。只能透過 browser-kit 驅動本機真 Firefox |
| 104、小紅書 | 依需求排除 |

## 依賴

`pip install --user --break-system-packages twscrape curl_cffi playwright bs4`
Playwright 需 `playwright install chromium`。

## 注意

- X 與 Threads 都用複製的 Firefox cookie 庫（避開執行中鎖定），不會動原 profile。
- X 的 twscrape 會把帳號資料存在 `twscrape.db`，cookie 過期要刪掉該筆重新加入（API 會報 auth 失敗）。
