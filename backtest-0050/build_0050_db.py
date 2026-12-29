#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""建立／更新 0050 回測資料庫（SQLite）：同資料夾的 0050.db

資料來源：FinMind TaiwanStockPrice + TaiwanStockDividend
（token 讀 ~/CCProject/.secrets/finmind_token.txt）
涵蓋：2003-06-30（上市首日）→ 最新交易日。

Tables
  daily(date PK, open, high, low, close, volume, amount, trades, spread,
        adj_factor, adj_open, adj_high, adj_low, adj_close)
  dividends(ex_date PK, cash, payment_date, year)
  splits(date PK, ratio, note)
  meta(key PK, value)

還原權值 adj_*：以最新交易日為基準往舊還原（adj = raw × adj_factor）
  * 現金股利（除息日 D）：D 之前所有價格 × (D 前收盤 − 股利) / D 前收盤
  * 股票分割（2025-06-18 1 拆 4）：D 之前 × 1/4（6/11~6/17 停止交易）

用法：python3 build_0050_db.py
"""
import json
import os
import sqlite3
import sys
import urllib.parse
import urllib.request
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, '0050.db')
TOKEN_FILE = os.path.expanduser('~/CCProject/.secrets/finmind_token.txt')
API = 'https://api.finmindtrade.com/api/v4/data'

# FinMind 的 TaiwanStockPrice 沒列分割事件，這筆手動補（來源：2025-06-18 恢復交易，
# 前收 188.65 → 開盤 47.5，成交量 ×4；6/11~6/17 停止交易）
SPLITS = {'2025-06-18': (4.0, '1 拆 4（2025-06-11~17 停止交易）')}


def _get(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=60) as r:
        out = json.loads(r.read())
    if out.get('status') != 200:
        raise RuntimeError(f'FinMind API 失敗: {out.get("msg") or out}')
    return out


def fetch_all() -> tuple:
    with open(TOKEN_FILE, encoding='utf-8') as f:
        token = f.read().strip()
    q = urllib.parse.urlencode
    price = _get(API + '?' + q({'dataset': 'TaiwanStockPrice', 'data_id': '0050',
                                'start_date': '2003-06-01', 'end_date': datetime.now().strftime('%Y-%m-%d'),
                                'token': token}))['data']
    div = _get(API + '?' + q({'dataset': 'TaiwanStockDividend', 'data_id': '0050',
                              'start_date': '2003-01-01', 'token': token}))['data']
    return price, div


def build(price: list, div: list, db_path: str = DB_PATH) -> dict:
    price = sorted(price, key=lambda x: x['date'])
    dates = [p['date'] for p in price]
    if len(dates) != len(set(dates)):
        raise ValueError('FinMind 日資料有重複日期')

    # ── 事件表（還原用）──
    by_date = {p['date']: p for p in price}
    events = {}          # date -> ratio（該日之前的所有價格乘上這個）
    dividends = []
    prev_by_date = {dates[i]: dates[i - 1] for i in range(1, len(dates))}
    for d in div:
        ex = d.get('CashExDividendTradingDate')
        cash = float(d.get('CashEarningsDistribution') or 0) + float(d.get('CashStatutorySurplus') or 0)
        if not ex or cash <= 0:
            continue
        if ex not in by_date or ex not in prev_by_date:
            continue
        prev_close = float(by_date[prev_by_date[ex]]['close'])
        ratio = (prev_close - cash) / prev_close
        events[ex] = events.get(ex, 1.0) * ratio
        dividends.append({'ex_date': ex, 'cash': cash,
                          'payment_date': d.get('CashDividendPaymentDate') or '',
                          'year': str(d.get('year') or '')})
    for dt, (ratio, _note) in SPLITS.items():
        if dt in by_date:
            events[dt] = events.get(dt, 1.0) * (1.0 / ratio)

    # 由新到舊套還原係數：adj_factor[D]=1（含當日），D 之前的日期才乘事件 ratio
    adj_factor = {}
    cur = 1.0
    for d in reversed(dates):
        adj_factor[d] = cur
        if d in events:
            cur *= events[d]

    conn = sqlite3.connect(db_path)
    try:
        cur_db = conn.cursor()
        cur_db.executescript('''
            DROP TABLE IF EXISTS daily;
            DROP TABLE IF EXISTS dividends;
            DROP TABLE IF EXISTS splits;
            DROP TABLE IF EXISTS meta;
            CREATE TABLE daily (
                date TEXT PRIMARY KEY,
                open REAL, high REAL, low REAL, close REAL,
                volume INTEGER, amount REAL, trades INTEGER, spread REAL,
                adj_factor REAL, adj_open REAL, adj_high REAL, adj_low REAL, adj_close REAL
            );
            CREATE TABLE dividends (ex_date TEXT PRIMARY KEY, cash REAL, payment_date TEXT, year TEXT);
            CREATE TABLE splits (date TEXT PRIMARY KEY, ratio REAL, note TEXT);
            CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
        ''')
        rows = []
        for p in price:
            d = p['date']
            f = adj_factor[d]
            rows.append((d, p['open'], p['max'], p['min'], p['close'],
                         int(p['Trading_Volume']), float(p['Trading_money']),
                         int(p['Trading_turnover']), float(p['spread']),
                         round(f, 10), round(p['open'] * f, 4), round(p['max'] * f, 4),
                         round(p['min'] * f, 4), round(p['close'] * f, 4)))
        cur_db.executemany('INSERT INTO daily VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)', rows)
        cur_db.executemany('INSERT INTO dividends VALUES (:ex_date,:cash,:payment_date,:year)', dividends)
        cur_db.executemany('INSERT INTO splits VALUES (?,?,?)',
                           [(d, r, n) for d, (r, n) in SPLITS.items() if d in by_date])
        meta = {
            'source': 'FinMind TaiwanStockPrice + TaiwanStockDividend',
            'fetched_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
            'first_date': dates[0], 'last_date': dates[-1], 'rows': str(len(dates)),
            'dividends': str(len(dividends)), 'splits': str(len(SPLITS)),
            'volume_unit': '股（Trading_Volume）', 'amount_unit': '元（Trading_money）',
            'trades_unit': '成交筆數（Trading_turnover）',
            'adj_method': '以最新交易日為基準往舊還原：現金股利 ratio=(前收-息)/前收；分割 ×1/4',
        }
        cur_db.executemany('INSERT INTO meta VALUES (?,?)', list(meta.items()))
        conn.commit()
    finally:
        conn.close()
    return {'rows': len(dates), 'first': dates[0], 'last': dates[-1],
            'dividends': len(dividends), 'splits': len(SPLITS)}


def main():
    price, div = fetch_all()
    res = build(price, div)
    print(f"0050.db 完成：{res['rows']} 個交易日 {res['first']} → {res['last']}，"
          f"股利 {res['dividends']} 筆、分割 {res['splits']} 筆 -> {DB_PATH}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
