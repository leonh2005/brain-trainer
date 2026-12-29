#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓各持有人最新持股的現價，寫入 price_cache，供「季末以來報酬」用。

來源：Yahoo Finance chart API（range=5d / interval=1d 最後一筆非空 Close，原始收盤）。
不用 yfinance.download 批次：一次 200 檔會被 Yahoo 429（實測 6770 檔只成功 1675）。
直接打 chart API + 8 執行緒：實測 200 檔約 3 秒（137 檔成功，其餘多為無效 ticker）。
範圍：各持有人最新一期 snapshot 的 ticker 聯集
      （13F 最新申報季；ARK / Steven周 最新一日）。
抓不到的維持舊值不覆蓋。

用法：
  python3 fetch_prices.py                # 全抓
  python3 fetch_prices.py --limit 50     # 只抓前 50 檔（測試）
"""
import argparse
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import quote

import db
import requests

log = logging.getLogger("fetch_prices")

CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?range=5d&interval=1d"
HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}


def latest_tickers(conn) -> list:
    """各持有人最新一期 snapshot 的 tickers 聯集。"""
    tickers = set()
    for h in db.list_holders(conn):
        periods = db.latest_periods(conn, h["id"], limit=1)
        if not periods:
            continue
        for r in db.get_snapshot(conn, h["id"], periods[0]):
            if r["ticker"]:
                tickers.add(r["ticker"])
    return sorted(tickers)


def _chart_symbol(ticker: str) -> str:
    """13F ticker 可能含 '/'（如 BRK/B）→ Yahoo 用 '-'（BRK-B）。"""
    return ticker.replace("/", "-")


def _parse_chart(j: dict):
    """回傳 (price, date) 或 None。"""
    try:
        res = (j.get("chart") or {}).get("result")
        if not res:
            return None
        r = res[0]
        q = r["indicators"]["quote"][0]
        closes = q.get("close") or []
        ts = r.get("timestamp") or []
        for i in range(len(closes) - 1, -1, -1):
            c = closes[i]
            if c is not None:
                d = datetime.fromtimestamp(ts[i], tz=timezone.utc).strftime("%Y-%m-%d")
                return float(c), d
    except Exception:
        return None
    return None


def _fetch_chart(sym: str, retries: int = 2):
    """單檔抓 Yahoo chart；回傳 (price, date) 或 None。429 時退避重試。"""
    url = CHART_URL.format(sym=quote(sym, safe=""))
    for attempt in range(retries + 1):
        try:
            r = requests.get(url, headers=HEADERS, timeout=10)
            if r.status_code == 429:
                time.sleep(1.0 + attempt)
                continue
            if r.status_code != 200:
                return None
            return _parse_chart(r.json())
        except Exception:
            time.sleep(0.5)
    return None


def update_prices(conn, workers: int = 8, limit: int = 0) -> dict:
    """抓現價寫入 price_cache；回傳 {total, got}。"""
    tickers = latest_tickers(conn)
    if limit:
        tickers = tickers[:limit]
    now = datetime.now().isoformat(timespec="seconds")
    got = 0
    t0 = time.time()
    step = 500
    for i in range(0, len(tickers), step):
        chunk = tickers[i:i + step]
        with ThreadPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(lambda t: (t, _fetch_chart(_chart_symbol(t))), chunk))
        for t, res in results:
            if res:
                db.upsert_price(conn, t, round(res[0], 4), res[1], now)
                got += 1
        conn.commit()
        log.info("價格 %d/%d（已取得 %d 檔，耗時 %.0fs）",
                 min(i + step, len(tickers)), len(tickers), got, time.time() - t0)
    log.info("價格更新完成：%d/%d 檔，耗時 %.0fs", got, len(tickers), time.time() - t0)
    return {"total": len(tickers), "got": got}


def main() -> int:
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()
    conn = db.get_conn()
    try:
        update_prices(conn, args.workers, args.limit)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
