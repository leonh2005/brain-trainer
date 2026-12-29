# -*- coding: utf-8 -*-
"""讀 0050 回測資料庫（同資料夾 `0050.db`）的便利函式。

    from load_0050 import load
    df = load()                          # 全期間，date 為 index（舊→新）
    df = load(start='2020-01-01')        # 只要 2020 之後
    df = load('2020-01-01', '2024-12-31')

回傳欄位：
    open/high/low/close/volume/amount/trades/spread  原始日線
    adj_factor                                       還原係數（含除息＋2025 分割）
    adj_open/adj_high/adj_low/adj_close              還原權值（回測用這個）
    ret                                              還原日報酬（%）
"""
import os
import sqlite3

import pandas as pd

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '0050.db')

_COLS = ('date, open, high, low, close, volume, amount, trades, spread, '
         'adj_factor, adj_open, adj_high, adj_low, adj_close')


def load(start: str = None, end: str = None) -> pd.DataFrame:
    sql = f'SELECT {_COLS} FROM daily WHERE 1=1'
    args = []
    if start:
        sql += ' AND date >= ?'
        args.append(start)
    if end:
        sql += ' AND date <= ?'
        args.append(end)
    sql += ' ORDER BY date'
    con = sqlite3.connect(f'file:{DB_PATH}?mode=ro', uri=True)
    try:
        df = pd.read_sql_query(sql, con, params=args)
    finally:
        con.close()
    df['date'] = pd.to_datetime(df['date'])
    df = df.set_index('date')
    df['ret'] = df['adj_close'].pct_change() * 100
    return df


def load_dividends() -> pd.DataFrame:
    con = sqlite3.connect(f'file:{DB_PATH}?mode=ro', uri=True)
    try:
        df = pd.read_sql_query('SELECT * FROM dividends ORDER BY ex_date', con)
    finally:
        con.close()
    df['ex_date'] = pd.to_datetime(df['ex_date'])
    return df


if __name__ == '__main__':
    d = load()
    print(d.shape, d.index.min().date(), '→', d.index.max().date())
    print(d[['close', 'adj_close']].tail())
