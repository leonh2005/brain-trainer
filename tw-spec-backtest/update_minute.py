#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日補 minute5（富果 5 分 K）與 minute60（yfinance 60 分 K），給 VWAP Reclaim／SNR-B 用。

minute_strategies.build() 只讀 minute5 表上的 500 個代號，因此只更新這批代號。
富果免費層 60 次／分鐘 → 每次呼叫間隔 1.05 秒。

用法：
  python3 update_minute.py             # 兩張表都補到最新
  python3 update_minute.py --fugle     # 只補 minute5
  python3 update_minute.py --yf60      # 只補 minute60
  python3 update_minute.py --limit 3   # 只做前 3 檔（測試用）
  python3 update_minute.py --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import time
import urllib.parse
import urllib.request
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'yf_market.db')
FUGLE_KEY = os.path.expanduser('~/CCProject/.secrets/fugle_api_key.txt')
FUGLE_BASE = 'https://api.fugle.tw/marketdata/v1.0/stock/historical/candles/'
SLEEP_S = 1.05


def codes_500(con: sqlite3.Connection) -> list[str]:
    """與 minute_strategies.build() 相同的代號集合（minute5 表的 500 個 distinct code）。"""
    return [r[0] for r in con.execute('SELECT DISTINCT code FROM minute5')]


def last5_day(con: sqlite3.Connection, code: str) -> str:
    r = con.execute("SELECT MAX(substr(date,1,10)) FROM minute5 WHERE code=?", (code,)).fetchone()[0]
    return r or ''


def fugle_call(key: str, symbol: str, frm: str, to: str) -> list[dict]:
    url = FUGLE_BASE + urllib.parse.quote(symbol) + '?' + urllib.parse.urlencode(
        {'timeframe': '5', 'from': frm, 'to': to, 'sort': 'asc'})
    req = urllib.request.Request(url, headers={'X-API-KEY': key})
    for _ in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read()).get('data', [])
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            if e.code == 429:
                time.sleep(10)
                continue
            if e.code == 401:
                raise RuntimeError('401 Unauthorized - Fugle API key invalid')
            time.sleep(2)
        except Exception:
            time.sleep(2)
    return []


def update_fugle(con: sqlite3.Connection, codes: list[str], today: str, dry: bool = False) -> None:
    if dry:
        todo = sum(1 for c in codes if last5_day(con, c) < today)
        print(f'[dry] fugle: {todo}/{len(codes)} codes behind {today}', flush=True)
        return
    key = open(FUGLE_KEY, encoding='utf-8').read().strip()
    t0 = time.time()
    last_call = 0.0
    done = 0
    rows_tot = 0
    pending_commit = 0
    for code in codes:
        last = last5_day(con, code)
        if last >= today:
            continue
        wait = SLEEP_S - (time.time() - last_call)
        if wait > 0:
            time.sleep(wait)
        last_call = time.time()
        data = fugle_call(key, code, last or '2023-05-23', today)
        rows = []
        for r in data:
            try:
                rows.append((code, str(r['date'])[:16].replace('T', ' '), float(r['open']), float(r['high']),
                             float(r['low']), float(r['close']), float(r.get('volume') or 0)))
            except Exception:
                pass
        if rows:
            con.executemany('INSERT OR REPLACE INTO minute5 VALUES (?,?,?,?,?,?,?)', rows)
            rows_tot += len(rows)
            pending_commit += 1
            if pending_commit >= 20:
                con.commit()
                pending_commit = 0
        done += 1
        if done % 25 == 0 or done == len(codes):
            print(f'  fugle {done}/{len(codes)} rows={rows_tot} elapsed={time.time()-t0:.0f}s', flush=True)
    con.commit()
    mx = con.execute('SELECT MAX(date) FROM minute5').fetchone()[0]
    print(f'DONE fugle: updated {done} codes, rows {rows_tot}, minute5 max={mx}', flush=True)


def _save60(con: sqlite3.Connection, code: str, sub) -> int:
    rows = []
    for idx, r in sub.iterrows():
        try:
            o, h, l, c = float(r['Open']), float(r['High']), float(r['Low']), float(r['Close'])
        except Exception:
            continue
        if not c or c <= 0:
            continue
        try:
            vol = float(r.get('Volume') or 0)
        except Exception:
            vol = 0.0
        rows.append((code, idx.strftime('%Y-%m-%d %H:%M'), round(o, 4), round(h, 4), round(l, 4),
                     round(c, 4), vol))
    if rows:
        con.executemany('INSERT OR REPLACE INTO minute60 VALUES (?,?,?,?,?,?,?)', rows)
    return len(rows)


def update_yf60(con: sqlite3.Connection, codes: list[str], dry: bool = False) -> None:
    if dry:
        print(f'[dry] yf60: {len(codes)} codes (period=1mo, 60m)', flush=True)
        return
    import yfinance as yf

    batch = 10
    t0 = time.time()
    missing = []
    rows_tot = 0
    for i in range(0, len(codes), batch):
        chunk = codes[i:i + batch]
        df = None
        try:
            df = yf.download([c + '.TW' for c in chunk], period='1mo', interval='60m',
                             auto_adjust=True, progress=False, group_by='ticker',
                             threads=True, timeout=30)
        except Exception as e:
            print('yf60 batch err', i, str(e)[:80], flush=True)
        ok = set()
        if df is not None and len(df):
            for c in chunk:
                tk = c + '.TW'
                try:
                    sub = df[tk] if hasattr(df.columns, 'levels') else df
                    n = _save60(con, c, sub.dropna(subset=['Close']))
                    if n > 0:
                        ok.add(c)
                        rows_tot += n
                except Exception:
                    pass
        missing += [c for c in chunk if c not in ok]
        if i % (batch * 10) == 0:
            print(f'  yf60 {i}/{len(codes)} elapsed={time.time()-t0:.0f}s ok={len(ok)} missing={len(missing)}',
                  flush=True)
        con.commit()
    # 上櫃（.TWO）重試
    for i in range(0, len(missing), batch):
        chunk = missing[i:i + batch]
        try:
            df = yf.download([c + '.TWO' for c in chunk], period='1mo', interval='60m',
                             auto_adjust=True, progress=False, group_by='ticker',
                             threads=True, timeout=30)
        except Exception:
            continue
        if df is not None and len(df):
            for c in chunk:
                try:
                    sub = df[c + '.TWO'] if hasattr(df.columns, 'levels') else df
                    rows_tot += _save60(con, c, sub.dropna(subset=['Close']))
                except Exception:
                    pass
        con.commit()
    mx = con.execute('SELECT MAX(date) FROM minute60').fetchone()[0]
    print(f'DONE yf60: rows {rows_tot}, minute60 max={mx}, elapsed={time.time()-t0:.0f}s', flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--fugle', action='store_true')
    ap.add_argument('--yf60', action='store_true')
    ap.add_argument('--limit', type=int, default=0)
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    do_fugle = a.fugle or not (a.fugle or a.yf60)
    do_yf60 = a.yf60 or not (a.fugle or a.yf60)
    con = sqlite3.connect(DB, timeout=60)
    try:
        codes = codes_500(con)
        if a.limit:
            codes = codes[:a.limit]
        today = date.today().isoformat()
        print(f'minute update: {len(codes)} codes, today={today}', flush=True)
        if do_fugle:
            update_fugle(con, codes, today, a.dry_run)
        if do_yf60:
            update_yf60(con, codes, a.dry_run)
    finally:
        con.close()


if __name__ == '__main__':
    main()
