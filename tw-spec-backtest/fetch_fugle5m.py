# -*- coding: utf-8 -*-
"""用富果免費 API 抓 5 分 K（2023-05-23 起），寫入 yf_market.db minute5 表。

免費限制 60 次/分鐘：每呼叫 sleep 1.1 秒（約 54 次/分鐘）。單次查詢 < 1 年，分 4 段。
用法：python3 fetch_fugle5m.py [codes.csv] [--limit N]
"""
import json
import os
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, 'yf_market.db')
KEY = open(os.path.expanduser('~/CCProject/.secrets/fugle_api_key.txt')).read().strip()
BASE = 'https://api.fugle.tw/marketdata/v1.0/stock/historical/candles/'
RANGES = [('2023-05-23', '2024-05-22'), ('2024-05-23', '2025-05-22'),
          ('2025-05-23', '2026-05-22'), ('2026-05-23', '2026-12-18')]


def call(symbol, frm, to):
    url = BASE + urllib.parse.quote(symbol) + '?' + urllib.parse.urlencode(
        {'timeframe': '5', 'from': frm, 'to': to, 'sort': 'asc'})
    req = urllib.request.Request(url, headers={'X-API-KEY': KEY})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                j = json.loads(r.read())
            return j.get('data', [])
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            if e.code == 429:
                time.sleep(10); continue
            if e.code == 401:
                raise RuntimeError('401 Unauthorized - API key invalid')
            time.sleep(2)
        except Exception:
            time.sleep(2)
    return []


def main():
    args = sys.argv[1:]
    limit = None
    if '--limit' in args:
        i = args.index('--limit'); limit = int(args[i + 1]); args = args[:i] + args[i + 2:]
    con = sqlite3.connect(DB, timeout=60)
    con.execute('''CREATE TABLE IF NOT EXISTS minute5 (
        code TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL,
        UNIQUE(code,date))''')
    con.commit()
    if args and args[0].endswith('.csv'):
        codes = [l.strip() for l in open(args[0]) if l.strip()]
    else:
        codes = [r[0] for r in con.execute(
            'SELECT code FROM daily_adj GROUP BY code ORDER BY AVG(volume*close) DESC')]
    if limit:
        codes = codes[:limit]
    have = {r[0] for r in con.execute('SELECT DISTINCT code FROM minute5')}
    todo = [c for c in codes if c not in have]
    print(f'minute5 todo {len(todo)} (universe {len(codes)}, have {len(have)})', flush=True)
    t0 = time.time(); done = 0; rows_tot = 0
    last_call = [0.0]
    for code in todo:
        n_for_code = 0
        for frm, to in RANGES:
            wait = 1.05 - (time.time() - last_call[0])
            if wait > 0:
                time.sleep(wait)
            last_call[0] = time.time()
            data = call(code, frm, to)
            rows = []
            for r in data:
                try:
                    rows.append((code, r['date'][:16].replace('T', ' '), float(r['open']), float(r['high']),
                                 float(r['low']), float(r['close']), float(r.get('volume') or 0)))
                except Exception:
                    pass
            if rows:
                con.executemany('INSERT OR REPLACE INTO minute5 VALUES (?,?,?,?,?,?,?)', rows)
                n_for_code += len(rows)
        con.commit()
        done += 1; rows_tot += n_for_code
        if done % 20 == 0 or done == 1:
            el = time.time() - t0
            print(f'  {done}/{len(todo)} code={code} rows={rows_tot} elapsed={el:.0f}s avg={el/done:.2f}s/code', flush=True)
    print(f'DONE minute5 codes={con.execute("SELECT COUNT(DISTINCT code) FROM minute5").fetchone()[0]} '
          f'rows={con.execute("SELECT COUNT(*) FROM minute5").fetchone()[0]}', flush=True)
    con.close()


if __name__ == '__main__':
    main()
