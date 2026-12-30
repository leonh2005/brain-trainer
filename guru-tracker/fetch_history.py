#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抓「每日型」持有人（Steven周、木頭姐 ARK）標的的日收盤價歷史 → price_history 表。

用途：年度損益／各季損益計算（Steven周沒有股數只有權重，需要外部收盤價）。
來源：Yahoo Finance chart API（period1/period2, interval=1d）。
Stev周 的標的約 42 檔、每日一點，一次抓 3 個多月，數秒完成。
抓不到的維持舊資料不覆蓋。用法：python3 fetch_history.py
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

import requests

import db

log = logging.getLogger("fetch_history")

CHART_URL = (
    "https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
    "?period1={p1}&period2={p2}&interval=1d"
)
HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}

# 需要外部日收盤價的每日型持有人
DAILY_HOLDERS = ("steven_zhou",)


def _chart_symbol(ticker: str) -> str:
    return ticker.replace("/", "-")


def _daily_tickers(conn) -> list:
    tickers = set()
    for hid in DAILY_HOLDERS:
        for r in conn.execute(
            "SELECT DISTINCT ticker FROM holdings_snapshot WHERE holder_id = ?", (hid,)
        ).fetchall():
            if r["ticker"]:
                tickers.add(r["ticker"])
    return sorted(tickers)


def _date_range(conn) -> tuple[int, int]:
    row = conn.execute(
        "SELECT MIN(period), MAX(period) FROM holdings_snapshot WHERE holder_id = ?",
        ("steven_zhou",),
    ).fetchone()
    first = row[0] if row and row[0] else date.today().isoformat()
    try:
        d0 = datetime.strptime(first[:10], "%Y-%m-%d").date() - timedelta(days=7)
    except ValueError:
        d0 = date.today() - timedelta(days=180)
    p1 = int(datetime(d0.year, d0.month, d0.day, tzinfo=timezone.utc).timestamp())
    p2 = int((datetime.now(timezone.utc) + timedelta(days=1)).timestamp())
    return p1, p2


def _fetch_history(sym: str, p1: int, p2: int, retries: int = 2):
    """回傳 {date: close} 或 None。"""
    url = CHART_URL.format(sym=quote(sym, safe=""), p1=p1, p2=p2)
    for attempt in range(retries + 1):
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            if r.status_code == 429:
                time.sleep(1.0 + attempt)
                continue
            if r.status_code != 200:
                return None
            j = r.json()
            res = (j.get("chart") or {}).get("result")
            if not res:
                return None
            ts = res[0].get("timestamp") or []
            closes = (res[0].get("indicators") or {}).get("quote", [{}])[0].get("close") or []
            out = {}
            for t, c in zip(ts, closes):
                if c is None:
                    continue
                d = datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d")
                out[d] = float(c)
            return out or None
        except Exception:
            time.sleep(0.4)
    return None


def update_history(conn, workers: int = 8) -> dict:
    tickers = _daily_tickers(conn)
    if not tickers:
        return {"total": 0, "got": 0}
    p1, p2 = _date_range(conn)
    got = 0

    def work(t):
        return t, _fetch_history(_chart_symbol(t), p1, p2)

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for t, hist in ex.map(work, tickers):
            if hist:
                for d, c in hist.items():
                    db.upsert_price_history(conn, t, d, round(c, 4))
                got += 1
    conn.commit()
    log.info("歷史價格更新：%d/%d 檔", got, len(tickers))
    return {"total": len(tickers), "got": got}


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    conn = db.get_conn()
    try:
        print(update_history(conn))
    finally:
        conn.close()
