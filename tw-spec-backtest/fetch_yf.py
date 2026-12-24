# -*- coding: utf-8 -*-
"""用 yfinance 補資料：還原日線（2015 起，≥8 年）與 60 分 K（約 2 年）。

輸出：tw-spec-backtest/yf_market.db
  daily_adj(code,date,open,high,low,close,volume)  UNIQUE(code,date)
  minute60(code,date,open,high,low,close,volume)   UNIQUE(code,date)
用法：
  python3 fetch_yf.py --daily          # 抓全部股票池的日線（先 .TW，抓不到再 .TWO）
  python3 fetch_yf.py --minute60 CODES.csv   # 抓指定代號的 60 分 K
"""
import argparse
import os
import sqlite3
import sys
import time

import yfinance as yf

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DB = os.path.join(HERE, 'yf_market.db')
LEGACY = '/Volumes/1TOWC/tw-stock-data/legacy_market.db'
START = '2015-01-01'


def conn_out():
    con = sqlite3.connect(OUT_DB, timeout=60)
    con.execute('''CREATE TABLE IF NOT EXISTS daily_adj (
        code TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL,
        UNIQUE(code,date))''')
    con.execute('''CREATE TABLE IF NOT EXISTS minute60 (
        code TEXT, date TEXT, open REAL, high REAL, low REAL, close REAL, volume REAL,
        UNIQUE(code,date))''')
    con.commit()
    return con


def universe():
    con = sqlite3.connect(f'file:{LEGACY}?mode=ro', uri=True)
    codes = [r[0] for r in con.execute(
        "SELECT code, COUNT(*) c FROM daily GROUP BY code HAVING c > 300 ORDER BY code")]
    return [c for c in codes if len(c) == 4 and c.isdigit() and not c.startswith(('00', '91'))]


def save_df(con, table, code, df, start=None):
    rows = []
    for idx, r in df.iterrows():
        try:
            o, h, l, c = float(r['Open']), float(r['High']), float(r['Low']), float(r['Close'])
        except Exception:
            continue
        if not c or c <= 0 or not o or o <= 0:
            continue
        vol = float(r.get('Volume') or 0)
        d = idx.strftime('%Y-%m-%d %H:%M') if table == 'minute60' else idx.strftime('%Y-%m-%d')
        if start and d < start:
            continue
        rows.append((code, d, round(o, 4), round(h, 4), round(l, 4), round(c, 4), vol))
    if rows:
        con.executemany(f'INSERT OR REPLACE INTO {table} VALUES (?,?,?,?,?,?,?)', rows)
        con.commit()
    return len(rows)


def fetch_daily(codes, batch=30):
    con = conn_out()
    have = {r[0] for r in con.execute('SELECT DISTINCT code FROM daily_adj')}
    todo = [c for c in codes if c not in have]
    print(f'daily: universe {len(codes)}, already {len(have)}, todo {len(todo)}', flush=True)
    missing = []
    t0 = time.time()
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        tickers = [c + '.TW' for c in chunk]
        try:
            df = yf.download(tickers, start=START, auto_adjust=True, progress=False,
                             group_by='ticker', threads=True, timeout=30)
        except Exception as e:
            print('batch err', i, str(e)[:100], flush=True); df = None
        ok = set()
        if df is not None and len(df):
            for c in chunk:
                tk = c + '.TW'
                try:
                    sub = df[tk] if isinstance(df.columns, __import__('pandas').MultiIndex) else df
                    n = save_df(con, 'daily_adj', c, sub.dropna(subset=['Close']), START)
                    if n > 0:
                        ok.add(c)
                except Exception:
                    pass
        missing.extend(c for c in chunk if c not in ok)
        if i % (batch * 10) == 0:
            print(f'  {i}/{len(todo)} elapsed {time.time()-t0:.0f}s ok={len(ok)} missing_so_far={len(missing)}', flush=True)
    # 剩下用 .TWO 重試（上櫃）
    print(f'daily .TW done, missing {len(missing)} → try .TWO', flush=True)
    got2 = 0
    for i in range(0, len(missing), batch):
        chunk = missing[i:i + batch]
        tickers = [c + '.TWO' for c in chunk]
        try:
            df = yf.download(tickers, start=START, auto_adjust=True, progress=False,
                             group_by='ticker', threads=True, timeout=30)
        except Exception:
            df = None
        if df is not None and len(df):
            for c in chunk:
                tk = c + '.TWO'
                try:
                    sub = df[tk] if isinstance(df.columns, __import__('pandas').MultiIndex) else df
                    if save_df(con, 'daily_adj', c, sub.dropna(subset=['Close']), START) > 0:
                        got2 += 1
                except Exception:
                    pass
    n_codes = con.execute('SELECT COUNT(DISTINCT code) FROM daily_adj').fetchone()[0]
    n_rows = con.execute('SELECT COUNT(*) FROM daily_adj').fetchone()[0]
    print(f'DONE daily: codes={n_codes} rows={n_rows} (.TWO rescued {got2}) elapsed {time.time()-t0:.0f}s', flush=True)
    con.close()


def fetch_minute60(codes, batch=10):
    con = conn_out()
    have = {r[0] for r in con.execute('SELECT DISTINCT code FROM minute60')}
    todo = [c for c in codes if c not in have]
    print(f'minute60: todo {len(todo)}', flush=True)
    t0 = time.time(); missing = []
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        df = None
        try:
            df = yf.download([c + '.TW' for c in chunk], period='730d', interval='60m',
                             auto_adjust=True, progress=False, group_by='ticker',
                             threads=True, timeout=30)
        except Exception:
            df = None
        ok = set()
        if df is not None and len(df):
            for c in chunk:
                try:
                    sub = df[c + '.TW'] if hasattr(df.columns, 'levels') else df
                    if save_df(con, 'minute60', c, sub.dropna(subset=['Close'])) > 0:
                        ok.add(c)
                except Exception:
                    pass
        missing.extend(c for c in chunk if c not in ok)
        if i % (batch * 10) == 0:
            print(f'  60m {i}/{len(todo)} elapsed {time.time()-t0:.0f}s missing={len(missing)}', flush=True)
    for i in range(0, len(missing), batch):
        chunk = missing[i:i + batch]
        try:
            df = yf.download([c + '.TWO' for c in chunk], period='730d', interval='60m',
                             auto_adjust=True, progress=False, group_by='ticker',
                             threads=True, timeout=30)
        except Exception:
            continue
        if df is not None and len(df):
            for c in chunk:
                try:
                    sub = df[c + '.TWO'] if hasattr(df.columns, 'levels') else df
                    save_df(con, 'minute60', c, sub.dropna(subset=['Close']))
                except Exception:
                    pass
    print('DONE minute60 codes=', con.execute('SELECT COUNT(DISTINCT code) FROM minute60').fetchone()[0],
          'rows=', con.execute('SELECT COUNT(*) FROM minute60').fetchone()[0], flush=True)
    con.close()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--daily', action='store_true')
    ap.add_argument('--minute60', default='')
    args = ap.parse_args()
    if args.daily:
        fetch_daily(universe())
    if args.minute60:
        if args.minute60.endswith('.csv'):
            codes = [l.strip().split(',')[0] for l in open(args.minute60) if l.strip()]
        else:
            codes = args.minute60.split(',')
        fetch_minute60(codes)
