#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""補抓 daily_adj 落後（max date < 今天）的代碼。

背景：live_daily.update_recent_daily() 的批次下載常被 Yahoo 429（YFRateLimitError）
或 .TW/.TWO 後綴判斷錯誤（上櫃股要用 .TWO），造成部分代碼資料停在好幾天前，
spec-live 頁的「現價」就會是舊價。這支程式逐檔重試、遇 429 退避，補齊落後代碼。

用法：python3 catchup_stale_daily.py [--sleep 2.0] [--limit N]
"""
import argparse
import sqlite3
import time
from datetime import date

DB = '/Users/steven/CCProject/tw-spec-backtest/yf_market.db'
TODAY = date.today().isoformat()


def stale_codes(con):
    rows = con.execute('SELECT code, MAX(date) m FROM daily_adj GROUP BY code').fetchall()
    return [c for c, m in rows if (m or '') < TODAY]


def _ingest(con, df, code, suffix):
    """把 df 寫入 daily_adj；回傳是否有寫入。"""
    if df is None or not len(df):
        return False
    try:
        cols = df.columns
        if getattr(cols, 'nlevels', 1) > 1:
            sym = code + suffix
            lvl0 = list(cols.get_level_values(0))
            lvl1 = list(cols.get_level_values(1))
            if sym in lvl0:
                sub = df[sym]
            elif sym in lvl1:
                sub = df.xs(sym, axis=1, level=1)
            else:
                return False
        else:
            sub = df
    except Exception:
        return False
    rows = []
    for idx, r in sub.dropna(subset=['Close']).iterrows():
        try:
            c = float(r['Close'])
        except Exception:
            continue
        if c and c > 0:
            rows.append((code, idx.strftime('%Y-%m-%d'), round(float(r['Open']), 4),
                         round(float(r['High']), 4), round(float(r['Low']), 4),
                         round(c, 4), float(r.get('Volume') or 0)))
    if not rows:
        return False
    con.executemany('INSERT OR REPLACE INTO daily_adj VALUES (?,?,?,?,?,?,?)', rows)
    return True


def fetch_one(yf, con, code, sleep_s=2.0):
    """先 .TW，失敗/無今日資料再 .TWO；回傳 (ok, note)。"""
    for suffix in ('.TW', '.TWO'):
        for attempt in range(3):
            try:
                df = yf.download(code + suffix, period='10d', auto_adjust=True,
                                 progress=False, threads=False, timeout=30)
            except Exception as e:
                msg = str(e)[:80]
                if 'RateLimit' in type(e).__name__ or '429' in msg or 'Too Many' in msg:
                    time.sleep(15 * (attempt + 1))
                    continue
                df = None
            if df is not None and len(df):
                ok = _ingest(con, df, code, suffix)
                if ok:
                    last = df.index[-1].strftime('%Y-%m-%d')
                    # 已寫入更新資料即算成功（部分標的當日無成交，最後日期可能是前一交易日）
                    return True, f'{code}{suffix} {last}'
            break
        time.sleep(sleep_s)
    return False, f'{code} 失敗'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--sleep', type=float, default=2.0)
    ap.add_argument('--limit', type=int, default=0)
    args = ap.parse_args()

    import yfinance as yf

    con = sqlite3.connect(DB, timeout=60)
    todo = stale_codes(con)
    if args.limit:
        todo = todo[:args.limit]
    print(f'stale codes: {len(todo)}', flush=True)
    done = 0
    for i, code in enumerate(todo, 1):
        ok, note = fetch_one(yf, con, code, args.sleep)
        if ok:
            done += 1
        if i % 10 == 0 or i == len(todo):
            con.commit()
            print(f'[{i}/{len(todo)}] fixed {done} | last {note}', flush=True)
        time.sleep(args.sleep)
    con.commit()
    left = stale_codes(con)
    print(f'DONE fixed={done}/{len(todo)}; still stale={len(left)}', flush=True)
    con.close()


if __name__ == '__main__':
    main()
