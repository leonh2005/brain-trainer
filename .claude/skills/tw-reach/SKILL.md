---
name: tw-reach
description: 搜尋台灣常用來源（PTT、X/Twitter、巴哈姆特、Threads）。當使用者要查台灣論壇/社群討論、PTT 看板文章、X 推文、巴哈文章、Threads 貼文時使用。Mobile01 與 Dcard 目前被反爬擋住，不支援。
---

# tw-reach

台灣來源統一搜尋，輸出 JSON。

執行：
```bash
python3 ~/CCProject/tw-reach/tw_reach.py <source> search "<關鍵字>" --limit N
python3 ~/CCProject/tw-reach/tw_reach.py ptt search "<關鍵字>" --board Stock
python3 ~/CCProject/tw-reach/tw_reach.py ptt read "<文章URL>"
```

來源：`ptt`（預設 Gossiping，用 `--board` 指定看板）、`x`、`bahamut`、`threads`。

- X 與 Threads 需要 Firefox 已登入；cookie 過期時請使用者在 Firefox 重新登入。
- 第一次跑 Playwright 相關來源會慢 5~10 秒。
- Mobile01 與 Dcard 不支援（反爬），需要時改用 browser-kit 驅動真 Firefox。
