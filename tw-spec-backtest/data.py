# -*- coding: utf-8 -*-
"""資料層：日線 OHLCV 讀取與股票池過濾。

資料來源優先序（規格 §2；目前只有日線）：
  1) 永豐 Shioaji（shioaji-gateway，本機 5455）：legacy_market.db 的每日增量由 Shioaji snapshot 寫入
  2) FinMind（market.db 的歷史日線）
  3) 本機既有 DB（legacy_market.db / market.db）
"""
import os
import sqlite3

import config


def connect(db_path=None):
    path = db_path or config.DB_PATH
    return sqlite3.connect(f'file:{path}?mode=ro', uri=True)


def code_universe(conn, table=None):
    """普通股代號：4 位數字、排除 ETF/ETN（00 開頭）與 DR（91 開頭）。"""
    table = table or config.TABLE
    codes = [r[0] for r in conn.execute(
        f'SELECT code, COUNT(*) c FROM {table} GROUP BY code HAVING c > 300 ORDER BY code')]
    return [c for c in codes if len(c) == 4 and c.isdigit() and not c.startswith(('00', '91'))]


def load_bars(conn, code, table=None):
    table = table or config.TABLE
    return conn.execute(
        f'SELECT date, open, high, low, close, volume FROM {table} WHERE code=? ORDER BY date',
        (code,)).fetchall()


def trading_dates(conn, table=None):
    table = table or config.TABLE
    return [r[0] for r in conn.execute(f'SELECT DISTINCT date FROM {table} ORDER BY date')]


def bars_slice(bars, end_idx):
    return bars[:end_idx + 1]
